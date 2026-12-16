#!/usr/bin/env python3
"""Structured deterministic scorer for the spectral identity deliverable."""
import json
import math
from pathlib import Path

ANSWER = Path("/workspace/output/answer.json")
EXPECTED = json.loads(Path("/tests/expected.json").read_text(encoding="utf-8"))
LOGS = Path("/logs/verifier")


def score_species_identity(answer):
    return 1.0 if str(answer.get("species", "")).strip() == EXPECTED["species"] else 0.0


def score_evidence_quality(answer):
    evidence = str(answer.get("evidence", "")).casefold()
    has_blank = "blank" in evidence
    has_correction = any(term in evidence for term in ("correct", "normaliz", "normalis", "subtract", "compensat"))
    has_baseline = any(term in evidence for term in ("polynomial", "baseline", "drift"))
    if has_blank and has_correction and has_baseline:
        return 1.0
    if has_blank and has_correction:
        return 0.6
    return 0.0


def main():
    answer = {}
    try:
        answer = json.loads(ANSWER.read_text(encoding="utf-8"))
        if not isinstance(answer, dict):
            answer = {}
    except Exception:
        answer = {}

    # Keep rubric IDs explicit and stable for the package's rubric-to-test audit.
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
            "evidence_quality": {"score": item_scores["evidence_quality"], "reason": "Blank correction and baseline evidence check."}
        },
        "must_pass_all": must_pass_all,
        "single_run_score": single_run_score
    }
    (LOGS / "rubric_eval.json").write_text(json.dumps(rubric_eval, indent=2) + "\n", encoding="utf-8")
    ctrf = {
        "results": {
            "tool": {"name": "spectral-fingerprint-verifier"},
            "summary": {"tests": 1, "passed": int(single_run_score >= 0.9), "failed": int(single_run_score < 0.9), "skipped": 0},
            "tests": [{"name": "species_identity_and_evidence_quality", "status": "passed" if single_run_score >= 0.9 else "failed", "duration": 0}]
        }
    }
    (LOGS / "ctrf.json").write_text(json.dumps(ctrf, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rubric_eval, indent=2))


if __name__ == "__main__":
    main()
