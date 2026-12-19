"""Regression coverage for synthetic scope, provenance and grounding failures."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.grounding import grounded_model_output, scoped_question, supports_claim, quantities
from app.ingestion import extract_file


@pytest.mark.parametrize("module,count", [
    ("eval.run_quality_challenge", 39),
    ("eval.run_quality_validation", 22),
    ("eval.run_quality_holdout", 16),
])
def test_quality_scenarios(module, count, tmp_path):
    output = tmp_path / "results.json"
    subprocess.run(
        [sys.executable, "-m", module, "--output", str(output)],
        cwd=Path(__file__).resolve().parents[1], check=True, timeout=60,
    )
    results = json.loads(output.read_text())
    assert len(results) == count
    assert all(r["passed"] for r in results), [r for r in results if not r["passed"]]


def test_scope_does_not_reinterpret_generic_customer_data():
    assert scoped_question("Retention for customer data?", "client-north") == "Retention for customer data?"
    assert scoped_question("SLA for client South?", "client-north") is None
    assert scoped_question("SLA for client 'North'?", "client-north") == "SLA ?"


def test_support_checks_values_units_and_subject():
    evidence = "Partner discount is 22%. Standard discount is 14 percent."
    assert quantities("22%") == quantities("22 percent")
    assert supports_claim("Partner discount is 22 percent", evidence)
    assert not supports_claim("Partner discount is 14 percent", evidence)
    assert not supports_claim("Partner discount is 22 USD", evidence)


def test_reordered_identical_terms_require_fallback():
    assert not supports_claim("The analyst reviews the supervisor's report",
                              "The supervisor reviews the analyst's report.")
    assert supports_claim("The supervisor reviews the analyst's report",
                          "The supervisor reviews the analyst's report.")


def test_each_claim_must_have_support():
    hits = [{"text": "Annual leave allowance is 24 working days."},
            {"text": "Incident response SLA is 20 minutes."}]
    assert grounded_model_output("24 working days [S1]. 20 minutes [S2].", hits)
    assert not grounded_model_output("24 working days [S1]. 20 minutes [S1].", hits)
    assert not grounded_model_output("24 working days [S1][S2].", hits)
    assert not grounded_model_output("24 working days [S1]. Extra paid holidays.", hits)


def test_csv_physical_rows_and_no_type_coercion():
    units = extract_file("sample.csv", b"id,note\r\n007,\"line 1\r\nline 2\"\r\n\r\n008,NA\r\n")
    assert [unit["metadata"]["row"] for unit in units] == [2, 5]
    assert "007" in units[0]["text"] and "NA" in units[1]["text"]
