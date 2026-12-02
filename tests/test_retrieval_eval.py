"""Enforce the pre-registered thresholds of the synthetic retrieval eval."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_section_retrieval_meets_fixed_thresholds():
    spec = importlib.util.spec_from_file_location(
        "eval_retrieval", ROOT / "scripts/eval_retrieval.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    judgments = json.loads((ROOT / "tests/fixtures/retrieval_eval.json").read_text("utf-8"))
    report = module.evaluate(ROOT / "tests/fixtures/eval_vault", judgments)
    assert module.violations(report, judgments) == []
    assert set(report["splits"]) == {"dev", "holdout", "negative", "paraphrase"}
