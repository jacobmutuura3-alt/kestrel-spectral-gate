#!/usr/bin/env python3
"""Score solver candidates against hidden generated truth."""
from __future__ import annotations
import json
from pathlib import Path

def main():
    result = json.loads(Path("result.json").read_text(encoding="utf-8"))
    truth = json.loads(Path("data/.truth.json").read_text(encoding="utf-8"))
    manifest = json.loads(Path("data/manifest.json").read_text(encoding="utf-8"))
    candidates = result.get("candidates", [])
    scored = []
    for candidate in candidates:
        species_ok = candidate.get("species") == truth["species"]
        try:
            ratio = float(candidate.get("corrected_ratio"))
            ratio_ok = abs(ratio - truth["corrected_ratio"]) <= 0.30
        except (TypeError, ValueError):
            ratio_ok = False
        evidence = str(candidate.get("evidence", "")).lower()
        evidence_ok = "corrected ratio" in evidence and "manifest" in evidence
        score = (0.65 if species_ok else 0.0) + (0.20 if ratio_ok else 0.0) + (0.15 if evidence_ok else 0.0)
        scored.append({"model":candidate.get("model","unknown"),"score":round(score,4),
                       "species_ok":species_ok,"ratio_ok":ratio_ok,"evidence_ok":evidence_ok})
    overall = sum(x["score"] for x in scored)/len(scored) if scored else 0.0
    report = {"score":round(overall,4),"candidate_scores":scored,
              "expected_species":truth["species"],"dataset_id":manifest["dataset_id"]}
    Path("score.txt").write_text(f"{overall:.4f}\n", encoding="utf-8")
    Path("score_detail.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
