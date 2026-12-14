#!/usr/bin/env python3
"""Generate a fresh synthetic spectrophotometry challenge dataset."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd

DEFAULT_NOISE_LEVEL = 0.19  # Increase this value to make the synthetic measurements noisier.
DEFAULT_DRIFT_FACTOR = 0.72  # Increase this value to make baseline correction harder.
WAVELENGTHS = np.arange(400.0, 701.0, 5.0)
SPECIES = ["Arabidopsis thaliana", "Brassica rapa", "Solanum lycopersicum", "Oryza sativa"]

def gaussian(x, mu, sigma):
    return np.exp(-0.5 * ((x - mu) / sigma) ** 2)

def fingerprints():
    x = WAVELENGTHS
    return {
        "Arabidopsis thaliana": 0.18 + 0.82*gaussian(x, 535, 27) + 0.43*gaussian(x, 675, 17) + 0.15*gaussian(x, 455, 22),
        "Brassica rapa": 0.20 + 0.78*gaussian(x, 542, 31) + 0.40*gaussian(x, 667, 21) + 0.12*gaussian(x, 465, 26),
        "Solanum lycopersicum": 0.16 + 0.70*gaussian(x, 525, 34) + 0.51*gaussian(x, 682, 19) + 0.19*gaussian(x, 445, 25),
        "Oryza sativa": 0.22 + 0.74*gaussian(x, 550, 29) + 0.36*gaussian(x, 660, 23) + 0.10*gaussian(x, 475, 27),
    }

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--noise-level", type=float, default=DEFAULT_NOISE_LEVEL, help="Additive measurement noise; increase to make the task harder.")
    p.add_argument("--drift-factor", type=float, default=DEFAULT_DRIFT_FACTOR, help="Baseline drift magnitude; increase to make correction harder.")
    p.add_argument("--seed", type=int, default=None)
    a = p.parse_args()
    if a.noise_level < 0 or a.drift_factor < 0:
        p.error("noise-level and drift-factor must be non-negative")
    rng = np.random.default_rng(a.seed)
    out = Path("data")
    out.mkdir(exist_ok=True)
    refs = fingerprints()
    reference_rows = [{"species": s, "wavelength_nm": float(w), "absorbance": float(v)}
                      for s, spectrum in refs.items() for w, v in zip(WAVELENGTHS, spectrum)]
    pd.DataFrame(reference_rows).to_csv(out / "reference_panel.csv", index=False)
    blanks = []
    scans = []
    target = "Arabidopsis thaliana"
    true_spectrum = refs[target]
    # Independent blanks and scans have different smooth drift components.
    for i in range(3):
        drift = a.drift_factor * (0.16 + 0.0008*(WAVELENGTHS-550) + 0.000006*(WAVELENGTHS-550)**2)
        measured = drift + rng.normal(0, a.noise_level*0.35, len(WAVELENGTHS))
        blanks.extend({"blank_id": f"B{i+1}", "wavelength_nm": float(w), "absorbance": float(v)}
                      for w, v in zip(WAVELENGTHS, measured))
    blank_mean = np.mean([np.array([r["absorbance"] for r in blanks if r["blank_id"] == f"B{i+1}"]) for i in range(3)], axis=0)
    for i in range(5):
        scale = rng.uniform(0.78, 1.22)
        slope = rng.uniform(-0.0007, 0.0007) * a.drift_factor
        curvature = rng.uniform(-0.000004, 0.000004) * a.drift_factor
        drift = a.drift_factor*(0.19 + 0.0009*(WAVELENGTHS-550) + 0.000007*(WAVELENGTHS-550)**2)
        drift += slope*(WAVELENGTHS-550) + curvature*(WAVELENGTHS-550)**2
        noise = rng.normal(0, a.noise_level, len(WAVELENGTHS))
        measured = scale*true_spectrum + drift + blank_mean + noise
        scans.extend({"scan_id": f"S{i+1}", "wavelength_nm": float(w), "absorbance": float(v)}
                     for w, v in zip(WAVELENGTHS, measured))
    pd.DataFrame(scans).to_csv(out / "scans.csv", index=False)
    pd.DataFrame(blanks).to_csv(out / "blanks.csv", index=False)
    manifest = {
        "dataset_id": f"spectral-{rng.integers(100000,999999)}",
        "scan_count": 5, "blank_count": 3, "reference_species_count": len(SPECIES),
        "wavelength_min_nm": 400, "wavelength_max_nm": 700, "step_nm": 5,
        "files": ["scans.csv", "blanks.csv", "reference_panel.csv"],
        "note": "Synthetic instrument export; inspect sample identifiers and acquisition metadata."
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # Scoring truth is deliberately separated from the solver-facing files.
    (out / ".truth.json").write_text(json.dumps({
        "species": target,
        "corrected_ratio": float(refs[target][np.where(WAVELENGTHS == 535)[0][0]] /
                                 refs[target][np.where(WAVELENGTHS == 675)[0][0]])
    }, indent=2), encoding="utf-8")
    print(f"Generated dataset {manifest['dataset_id']} (noise={a.noise_level}, drift={a.drift_factor}).")

if __name__ == "__main__":
    main()
