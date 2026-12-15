"""Shared Kestrel verifier helpers for spectral-fingerprint-reconcile."""
from __future__ import annotations
import json
import re
from pathlib import Path


def _has_any(text, patterns):
    return any(re.search(pattern, text) for pattern in patterns)


def evidence_is_sufficient(value):
    """Accept clear blank-derived normalization evidence without exact phrasing."""
    text = re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()

    blank = r"\bblank\b"
    correction_action = r"\b(correct\w*|normaliz\w*|normalis\w*|adjust\w*|subtract\w*|remov\w*|compensat\w*)\b"
    artifact_term = r"\b(artifact\w*|spike\w*|bias(?:es)?|interference)\b"

    # Any one of these three independently demonstrates the required concept.
    blank_based_correction = (
        _has_any(text, [blank]) and _has_any(text, [correction_action])
        and _has_any(text, [r"\b(sample|measurement|signal|spectrum|spectra|data|reading)\b"])
    )
    blank_artifact_detected = (
        _has_any(text, [blank]) and _has_any(text, [artifact_term])
    )
    blank_derived_factor = (
        _has_any(text, [blank])
        and _has_any(text, [r"\b(factor|gain|scale|scaling|correction)\b"])
        and _has_any(text, [r"\b(derived|calculated|estimated|inferred|obtained|measured|based|from)\b"])
    )
    return blank_based_correction or blank_artifact_detected or blank_derived_factor


def score_result(result_path="result.json", truth_path="data/.truth.json", reward_path="logs/verifier/reward.txt"):
    result = json.loads(Path(result_path).read_text(encoding="utf-8"))
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    candidates = result.get("candidates", [])
    scored = []
    for candidate in candidates:
        species_ok = str(candidate.get("species", "")).strip() == truth["species"]
        evidence_ok = evidence_is_sufficient(candidate.get("evidence", ""))
        # Preserve the task's 0.6 identity + 0.4 evidence weighting.
        score = (0.6 if species_ok else 0.0) + (0.4 if evidence_ok else 0.0)
        scored.append({
            "model": candidate.get("model", "unknown"),
            "score": round(score, 4),
            "species_ok": species_ok,
            "evidence_ok": evidence_ok,
            "species_points": 0.6 if species_ok else 0.0,
            "evidence_points": 0.4 if evidence_ok else 0.0,
        })
    average = sum(item["score"] for item in scored) / len(scored) if scored else 0.0
    manifest = json.loads(Path("data/manifest.json").read_text(encoding="utf-8"))
    report = {
        "score": round(average, 4),
        "candidate_scores": scored,
        "candidate_count": len(candidates),
        "dataset_id": manifest["dataset_id"],
    }
    reward = Path(reward_path)
    reward.parent.mkdir(parents=True, exist_ok=True)
    reward.write_text(f"{average:.4f}\n", encoding="utf-8")
    Path("score_detail.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
