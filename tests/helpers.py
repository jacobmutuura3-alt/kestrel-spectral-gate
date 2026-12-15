"""Shared Kestrel verifier helpers for spectral-fingerprint-reconcile."""
from __future__ import annotations
import json
import re
from pathlib import Path

def _has_any(text, phrases):
    return any(re.search(pattern, text) for pattern in phrases)

def evidence_is_sufficient(value):
    text = re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()
    blank_handling = _has_any(text, [
        r"blank.{0,35}(subtract|correct|correction|remove|compensat|account|adjust)",
        r"(subtract|correct|correction|remove|compensat|account|adjust).{0,35}blank",
        r"background correction", r"blank corrected",
    ])
    baseline_handling = (
        _has_any(text, [r"polynomial", r"quadratic", r"cubic"])
        and _has_any(text, [r"baseline", r"drift", r"artifact", r"background"])
        and _has_any(text, [r"fit|fitted|model|modeled|modelled|remove|removed|correct|corrected|subtract|subtracted|compensat|account"])
    )
    scale_calibration = (
        _has_any(text, [
            r"calibrat.{0,80}(blank|peak|amplitude|line)",
            r"(blank|peak|amplitude|line).{0,80}calibrat",
            r"scal(e|ing).{0,35}factor.{0,80}(blank|peak|amplitude|line)",
            r"(blank|peak|amplitude|line).{0,80}scal(e|ing).{0,35}factor",
        ])
    )
    return blank_handling and baseline_handling and scale_calibration

def score_result(result_path="result.json", truth_path="data/.truth.json", reward_path="logs/verifier/reward.txt"):
    result=json.loads(Path(result_path).read_text(encoding="utf-8"))
    truth=json.loads(Path(truth_path).read_text(encoding="utf-8"))
    candidates=result.get("candidates",[])
    scored=[]
    for candidate in candidates:
        species_ok=str(candidate.get("species","")).strip()==truth["species"]
        evidence_ok=evidence_is_sufficient(candidate.get("evidence",""))
        score=1.0 if (species_ok and evidence_ok) else 0.0
        scored.append({"model":candidate.get("model","unknown"),"score":round(score,4),
                       "species_ok":species_ok,"evidence_ok":evidence_ok})
    average=sum(x["score"] for x in scored)/len(scored) if scored else 0.0
    manifest=json.loads(Path("data/manifest.json").read_text(encoding="utf-8"))
    report={"score":round(average,4),"candidate_scores":scored,
            "candidate_count":len(candidates),"dataset_id":manifest["dataset_id"]}
    reward=Path(reward_path); reward.parent.mkdir(parents=True,exist_ok=True)
    reward.write_text(f"{average:.4f}\n",encoding="utf-8")
    Path("score_detail.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report
