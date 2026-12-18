"""Streamlit AppTest smoke against the running governed demo after run_pilot."""
import argparse
import json
import os
from pathlib import Path
from streamlit.testing.v1 import AppTest


def run(api_url, tokens):
    os.environ["ASSISTANT_API_URL"] = api_url
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app/ui.py"), default_timeout=30).run()
    assert not app.exception
    app.text_input[0].set_value(tokens["beta-reader"])
    next(b for b in app.button if b.label == "Connect").click().run()
    assert not app.exception
    assert [t.label for t in app.tabs] == ["Ask knowledge", "Knowledge library"]
    assert not any(b.label == "Publish documents" for b in app.button)
    app.chat_input[0].set_value("What is the incident response SLA?").run()
    assert not app.exception
    assert any("90 minutes" in x.value for x in app.text)
    next(b for b in app.button if b.label == "Disconnect").click().run()
    assert not app.exception
    assert not any("90 minutes" in x.value for x in app.text)
    app.text_input[0].set_value(tokens["alpha-admin"])
    next(b for b in app.button if b.label == "Connect").click().run()
    assert not app.exception
    assert [t.label for t in app.tabs] == ["Ask knowledge", "Knowledge library", "Operations"]
    assert any(b.label == "Publish documents" for b in app.button)
    return ("Streamlit AppTest against a running governed FastAPI service: initial connection, beta reader access, "
            "beta cited answer (90 minutes), reader controls, disconnect and clearing conversation, alpha admin "
            "operations and publish controls: PASS.\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api-url", default="http://127.0.0.1:8000")
    p.add_argument("--tokens", default=".local/pilot/workspace-tokens.json")
    p.add_argument("--output", default="eval/results/ui_pilot_summary.txt")
    args = p.parse_args()
    result = run(args.api_url, json.loads(Path(args.tokens).read_text()))
    Path(args.output).write_text(result)
    print(result)
