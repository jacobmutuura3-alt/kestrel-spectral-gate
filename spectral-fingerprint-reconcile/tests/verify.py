#!/usr/bin/env python3
"""Structured deterministic scorer for the spectral identity deliverable."""
import json
import sys
from pathlib import Path

TEST_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST_ROOT))
from helpers import score_evidence_quality, score_species_identity  # noqa: E402

ANSWER = Path("/workspace/output/answer.json")
LOGS = Path("/logs/verifier")


def main():
    try:
        answer = json.loads(ANSWER.read_text(encoding="utf-8"))
        if not isinstance(answer, dict):
            answer = {}
    except Exception:
        answer = {}

    item_scores = {
        "species_identity": score_species_identity(answer),
        "evidence_quality": score_evidence_quality(answer),
    }
    must_pass_all = item_scores["species_identity"] == 1.0
    single_run_score = item_scores["evidence_quality"] if must_pass_all else 0.0
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / "reward.txt").write_text(f"{single_run_score:.12f}\n", encoding="utf-8")
    rubric_eval = {
        "items": {
            "species_identity": {"score": item_scores["species_identity"], "reason": "Exact binomial identity check."},
            "evidence_quality": {"score": item_scores["evidence_quality"], "reason": "Blank correction and baseline evidence check."},
        },
        "must_pass_all": must_pass_all,
        "single_run_score": single_run_score,
    }
    (LOGS / "rubric_eval.json").write_text(json.dumps(rubric_eval, indent=2) + "\n", encoding="utf-8")
    ctrf = {
        "results": {
            "tool": {"name": "spectral-fingerprint-verifier"},
            "summary": {"tests": 1, "passed": int(single_run_score >= 0.9), "failed": int(single_run_score < 0.9), "skipped": 0},
            "tests": [{"name": "species_identity_and_evidence_quality", "status": "passed" if single_run_score >= 0.9 else "failed", "duration": 0}],
        }
    }
    (LOGS / "ctrf.json").write_text(json.dumps(ctrf, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rubric_eval, indent=2))


if __name__ == "__main__":
    main()
