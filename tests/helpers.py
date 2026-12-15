"""Shared Kestrel verifier helpers for spectral-fingerprint-reconcile."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd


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


def _load_spectral_vectors():
    scans = pd.read_csv("data/scans.csv")
    blanks = pd.read_csv("data/blanks.csv")
    refs = pd.read_csv("data/reference_panel.csv")
    wavelengths = np.asarray(sorted(scans["wavelength_nm"].unique()), dtype=float)

    def matrix(frame, group_columns):
        rows = []
        for _, group in frame.groupby(group_columns, sort=True):
            ordered = group.sort_values("wavelength_nm")
            rows.append(ordered["absorbance"].to_numpy(dtype=float))
        return np.vstack(rows)

    scan_matrix = matrix(scans, ["sample_id", "replicate_id"])
    blank_matrix = matrix(blanks, ["blank_id"])
    reference_profiles = {}
    for species, group in refs.groupby("species", sort=True):
        reference_profiles[str(species)] = (
            group.sort_values("wavelength_nm")["absorbance"].to_numpy(dtype=float)
        )
    return wavelengths, scan_matrix, blank_matrix, reference_profiles


def _reference_fit_error(observed, reference, x):
    """Fit reference amplitude plus smooth baseline nuisance terms, then score residual."""
    design = np.column_stack((reference, np.ones_like(x), x, x*x))
    coefficients, _, _, _ = np.linalg.lstsq(design, observed, rcond=None)
    residual = observed - design @ coefficients
    denominator = max(float(np.linalg.norm(observed - np.mean(observed))), 1e-12)
    return float(np.linalg.norm(residual) / denominator)


def compare_corrected_spectrum(candidate, spectra):
    """Reconstruct the candidate's stated blank correction and compare true vs decoy."""
    wavelengths, scans, blanks, references = spectra
    try:
        ratio = float(candidate.get("blank_normalization_ratio"))
    except (TypeError, ValueError):
        return {
            "outcome_ok": False, "reported_ratio": None,
            "true_fit_error": None, "decoy_fit_error": None,
            "outcome_reason": "missing or non-numeric blank_normalization_ratio",
        }
    if not math.isfinite(ratio) or abs(ratio) > 10:
        return {
            "outcome_ok": False, "reported_ratio": ratio,
            "true_fit_error": None, "decoy_fit_error": None,
            "outcome_reason": "invalid blank normalization ratio",
        }

    corrected = scans - ratio * np.mean(blanks, axis=0)[None, :]
    # The remaining batch/replicate baseline is a smooth nuisance component.
    # Compare each corrected replicate against the panel after fitting that
    # nuisance baseline and a free reference amplitude.
    x = (wavelengths - float(np.mean(wavelengths))) / max(float(np.ptp(wavelengths)), 1.0)
    decoy_names = [name for name in references if name.startswith("Decoy species")]
    biological_names = [name for name in references if not name.startswith("Decoy species")]
    if not decoy_names or not biological_names:
        return {
            "outcome_ok": False, "reported_ratio": ratio,
            "true_fit_error": None, "decoy_fit_error": None,
            "outcome_reason": "reference panel is missing biological or decoy profiles",
        }

    # The protected target is read only for choosing the true biological
    # comparator; no hidden ratio or tolerance is consulted.
    truth = json.loads(Path("data/.truth.json").read_text(encoding="utf-8"))
    true_name = str(truth["species"])
    if true_name not in references:
        raise ValueError("Hidden target is absent from the reference panel.")

    true_error = float(np.mean([
        _reference_fit_error(row, references[true_name], x) for row in corrected
    ]))
    decoy_error = min(float(np.mean([
        _reference_fit_error(row, references[name], x) for row in corrected
    ])) for name in decoy_names)
    return {
        "outcome_ok": true_error < decoy_error,
        "reported_ratio": ratio,
        "true_fit_error": round(true_error, 8),
        "decoy_fit_error": round(decoy_error, 8),
        "outcome_margin": round(decoy_error - true_error, 8),
        "outcome_reason": (
            "corrected spectra fit the true biological reference better"
            if true_error < decoy_error
            else "corrected spectra remain at least as close to the decoy"
        ),
    }


def score_result(result_path="result.json", truth_path="data/.truth.json", reward_path="logs/verifier/reward.txt"):
    result = json.loads(Path(result_path).read_text(encoding="utf-8"))
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    spectra = _load_spectral_vectors()
    scored = []
    for candidate in result.get("candidates", []):
        species_ok = str(candidate.get("species", "")).strip() == truth["species"]
        evidence_ok = evidence_is_sufficient(candidate.get("evidence", ""))
        outcome = compare_corrected_spectrum(candidate, spectra)
        outcome_ok = bool(outcome["outcome_ok"])
        # A correct species guess is not enough: the submitted correction must
        # actually move the measured spectra closer to the biological target
        # than to the decoy. No hidden numeric target or percentage tolerance
        # is used.
        score = (0.6 if species_ok else 0.0) + (0.4 if evidence_ok else 0.0)
        if not outcome_ok:
            score = 0.0
        scored.append({
            "model": candidate.get("model", "unknown"),
            "score": round(score, 4),
            "species_ok": species_ok,
            "evidence_ok": evidence_ok,
            "outcome_ok": outcome_ok,
            "reported_blank_normalization_ratio": outcome["reported_ratio"],
            "true_fit_error": outcome["true_fit_error"],
            "decoy_fit_error": outcome["decoy_fit_error"],
            "outcome_margin": outcome.get("outcome_margin"),
            "outcome_reason": outcome["outcome_reason"],
            "species_points": 0.6 if species_ok and outcome_ok else 0.0,
            "evidence_points": 0.4 if evidence_ok and outcome_ok else 0.0,
        })
    candidates = result.get("candidates", [])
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
