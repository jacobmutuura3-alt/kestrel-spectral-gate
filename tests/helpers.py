"""Shared Kestrel verifier helpers for spectral-fingerprint-reconcile."""
from __future__ import annotations
import json
from pathlib import Path

def score_result(result_path="result.json", truth_path="data/.truth.json", reward_path="logs/verifier/reward.txt"):
    result=json.loads(Path(result_path).read_text(encoding="utf-8"))
    truth=json.loads(Path(truth_path).read_text(encoding="utf-8"))
    candidates=result.get("candidates",[])
    scored=[]
    for candidate in candidates:
        species_ok=str(candidate.get("species","")).strip()==truth["species"]
        evidence=str(candidate.get("evidence","")).casefold()
        evidence_ok="drift correction" in evidence and "polynomial" in evidence
        score=(0.70 if species_ok else 0.0)+(0.30 if evidence_ok else 0.0)
        scored.append({"model":candidate.get("model","unknown"),"score":round(score,4),
                       "species_ok":species_ok,"evidence_ok":evidence_ok})
    average=sum(x["score"] for x in scored)/len(scored) if scored else 0.0
    manifest=json.loads(Path("data/manifest.json").read_text(encoding="utf-8"))
    report={"score":round(average,4),"candidate_scores":scored,"expected_species":truth["species"],
            "candidate_count":len(candidates),"dataset_id":manifest["dataset_id"]}
    reward=Path(reward_path); reward.parent.mkdir(parents=True,exist_ok=True)
    reward.write_text(f"{average:.4f}\n",encoding="utf-8")
    Path("score_detail.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report
