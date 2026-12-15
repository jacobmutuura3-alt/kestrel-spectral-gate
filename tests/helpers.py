"""Shared Kestrel verifier helpers for spectral-fingerprint-reconcile."""
from __future__ import annotations
import json
import math
import re
from pathlib import Path


def _has_any(text, patterns):
    return any(re.search(pattern, text) for pattern in patterns)


def evidence_is_sufficient(value):
    """Accept clear blank-derived normalization evidence without exact phrasing."""
    text = re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()
    blank = r"\bblank\b"
    correction_action = r"\b(correct\w*|normaliz\w*|normalis\w*|adjust\w*|subtract\w*|remov\w*|compensat\w*)\b"
    artifact_term = r"\b(artifact\w*|spike\w*|bias(?:es)?|interference|contaminant\w*)\b"
    blank_based_correction = (
        _has_any(text, [blank]) and _has_any(text, [correction_action])
        and _has_any(text, [r"\b(sample|measurement|signal|spectrum|spectra|data|reading|contribution)\b"])
    )
    blank_artifact_detected = _has_any(text, [blank]) and _has_any(text, [artifact_term])
    blank_derived_factor = (
        _has_any(text, [blank])
        and _has_any(text, [r"\b(factor|gain|scale|scaling|ratio|correction)\b"])
        and _has_any(text, [r"\b(derived|calculated|estimated|inferred|obtained|measured|based|from|fit)\b"])
    )
    return blank_based_correction or blank_artifact_detected or blank_derived_factor


def score_result(result_path="result.json", truth_path="data/.truth.json", reward_path="logs/verifier/reward.txt"):
    result = json.loads(Path(result_path).read_text(encoding="utf-8"))
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    candidates = result.get("candidates", [])
    true_ratio = float(truth["true_blank_normalization_ratio"])
    decoy_ratio = float(truth["decoy_ratio"])
    tolerance = 0.05
    scored = []
    for candidate in candidates:
        species_ok = str(candidate.get("species", "")).strip() == truth["species"]
        evidence_ok = evidence_is_sufficient(candidate.get("evidence", ""))
        try:
            reported_ratio = float(candidate.get("blank_normalization_ratio"))
            ratio_finite = math.isfinite(reported_ratio)
        except (TypeError, ValueError):
            reported_ratio, ratio_finite = float("nan"), False
        true_ratio_ok = ratio_finite and abs(reported_ratio - true_ratio) <= tolerance * abs(true_ratio)
        decoy_ratio_match = ratio_finite and abs(reported_ratio - decoy_ratio) <= tolerance * abs(decoy_ratio)
        numeric_ok = true_ratio_ok and not decoy_ratio_match
        # A wrong or missing numeric normalization result earns zero overall,
        # even if the species name happens to be correct.
        score = ((0.6 if species_ok else 0.0) + (0.4 if evidence_ok else 0.0)) if numeric_ok else 0.0
        scored.append({
            "model": candidate.get("model", "unknown"),
            "score": round(score, 4),
            "species_ok": species_ok,
            "evidence_ok": evidence_ok,
            "numeric_ok": numeric_ok,
            "reported_blank_normalization_ratio": reported_ratio if ratio_finite else None,
            "true_ratio_error_percent": round(abs(reported_ratio - true_ratio) / abs(true_ratio) * 100, 3) if ratio_finite else None,
            "decoy_ratio_match": bool(decoy_ratio_match),
            "species_points": 0.6 if species_ok and numeric_ok else 0.0,
            "evidence_points": 0.4 if evidence_ok and numeric_ok else 0.0,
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
