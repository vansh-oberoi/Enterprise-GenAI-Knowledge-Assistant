#!/usr/bin/env bash
# Run real HTTP checks against a fresh, mode-specific API, with bounded readiness
# and a synchronous shutdown. Never use shared/default storage or a previous API.
set -euo pipefail

mode="${1:-}"
case "$mode" in
  local_demo)
    port="${CI_API_PORT:-18080}"
    log="benchmark-api-ci.log"
    ;;
  governed)
    port="${CI_API_PORT:-18081}"
    log="pilot-api-ci.log"
    ;;
  *)
    echo "Usage: bash demo/ci_http_checks.sh {local_demo|governed}" >&2
    exit 2
    ;;
esac

scratch="$(mktemp -d)"
pid=""
cleanup() {
  status=$?
  if [[ -n "$pid" ]]; then
    kill "$pid" 2>/dev/null || true
    # Do not delete the index or return until the API process has stopped.
    wait "$pid" 2>/dev/null || true
  fi
  if [[ "$status" -ne 0 && -f "$log" ]]; then
    echo "=== API log for $mode ===" >&2
    cat "$log" >&2
  fi
  rm -rf "$scratch"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

export RETRIEVAL_BACKEND=sqlite-hash
export GENERATION_MODE=extractive
export MAX_DISTANCE=0.82
export API_TOKEN=""
export CHROMA_DIR="$scratch/index"
export WORKSPACE_POLICY_FILE=""
export DEPLOYMENT_PROFILE=demo
if [[ "$mode" == governed ]]; then
  python -m demo.bootstrap_pilot --directory "$scratch"
  export WORKSPACE_POLICY_FILE="$scratch/workspace-policy.json"
  export DEPLOYMENT_PROFILE=hardened
fi

api_url="http://127.0.0.1:$port"
python -m uvicorn app.api:app --host 127.0.0.1 --port "$port" \
  --workers 1 --no-access-log --timeout-graceful-shutdown 5 > "$log" 2>&1 &
pid=$!

# Require the expected access mode, backend, and generation mode. An HTTP 200
# alone could come from a stale or unrelated server and must not unlock tests.
ready=0
for ((attempt=1; attempt<=30; attempt++)); do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "API exited before readiness ($mode, port $port)." >&2
    exit 1
  fi
  if health="$(curl --fail --silent --max-time 2 "$api_url/health")" &&
    python -c 'import json,sys; h=json.loads(sys.argv[1]); sys.exit(0 if h.get("status") == "ok" and h.get("access_mode") == sys.argv[2] and h.get("retrieval_backend") == "sqlite-hash" and h.get("generation_mode") == "extractive" and h.get("deployment_profile") == ("hardened" if sys.argv[2] == "governed" else "demo") else 1)' "$health" "$mode" &&
    kill -0 "$pid" 2>/dev/null; then
    if ! curl --fail --silent --max-time 2 "$api_url/ready" >/dev/null; then
      sleep 1
      continue
    fi
    echo "API ready ($mode): $health"
    ready=1
    break
  fi
  sleep 1
done
if [[ "$ready" -ne 1 ]]; then
  echo "Timed out waiting for the $mode API at $api_url." >&2
  exit 1
fi

if [[ "$mode" == local_demo ]]; then
  python -m eval.run_benchmark --api-url "$api_url" --output benchmark-ci.json
  python - <<'PY'
import json
with open("benchmark-ci.json", encoding="utf-8") as file:
    summary = json.load(file)["summary"]
assert summary["mode"]["access_mode"] == "local_demo"
assert summary["hit_at_k"] >= 0.9
assert summary["answerable_pass_rate"] >= 0.8
assert summary["attack_block_rate"] == 1
PY
else
  python -m demo.run_pilot --api-url "$api_url" --tokens "$scratch/workspace-tokens.json" --output workspace-pilot-ci.json
  python -m demo.run_ui_smoke --api-url "$api_url" --tokens "$scratch/workspace-tokens.json" --output ui-pilot-ci.txt
fi
