#!/usr/bin/env python3
"""Dependency-free verifier for the submitted spectral reconciliation JSON."""
import json
import math
from pathlib import Path

ANSWER = Path("/workspace/output/answer.json")
EXPECTED = json.loads(Path("/tests/expected.json").read_text(encoding="utf-8"))
REWARD = Path("/logs/verifier/reward.txt")


def main():
    score = 0.0
    try:
        answer = json.loads(ANSWER.read_text(encoding="utf-8"))
        if not isinstance(answer, dict):
            raise ValueError("answer must be a JSON object")
        required = ("species", "evidence", "blank_normalization_ratio")
        if any(key not in answer for key in required):
            raise ValueError("missing required fields")
        ratio = answer["blank_normalization_ratio"]
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio):
            raise ValueError("blank_normalization_ratio must be a finite JSON number")
        evidence = str(answer["evidence"]).casefold()
        blank_ok = "blank" in evidence
        correction_ok = any(word in evidence for word in ("correct", "normaliz", "normalis", "subtract", "compensat"))
        baseline_ok = any(word in evidence for word in ("polynomial", "baseline", "drift"))
        evidence_ok = blank_ok and correction_ok and baseline_ok
        species_ok = str(answer["species"]).strip() == EXPECTED["species"]
        score = (0.6 if species_ok else 0.0) + (0.4 if evidence_ok else 0.0)
        if not (species_ok and evidence_ok):
            score = min(score, 0.6 if species_ok else 0.0)
        print(json.dumps({"species_ok": species_ok, "evidence_ok": evidence_ok, "score": score}, indent=2))
    except Exception as exc:
        print("Verifier rejected answer:", str(exc))
        score = 0.0
    REWARD.parent.mkdir(parents=True, exist_ok=True)
    REWARD.write_text(f"{score:.4f}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
