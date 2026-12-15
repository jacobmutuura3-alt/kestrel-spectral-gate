#!/usr/bin/env python3
"""Generate a synthetic spectral identity task with blank-derived scale calibration."""
from __future__ import annotations
import argparse, json, os
from pathlib import Path
import numpy as np
import pandas as pd

DEFAULT_NOISE_LEVEL = 0.23
DEFAULT_DRIFT_FACTOR = 0.90
WAVELENGTHS = np.arange(400.0, 701.0, 5.0)
TARGET = os.getenv("KESTREL_TARGET_SPECIES", "").strip()
DECOY = "Decoy species (raw-artifact match)"
REFERENCE_LINE_AMPLITUDE = 0.18
CALIBRATION_LINE_SIGMA_NM = 3.0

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
    p.add_argument("--noise-level", type=float, default=DEFAULT_NOISE_LEVEL)
    p.add_argument("--drift-factor", type=float, default=DEFAULT_DRIFT_FACTOR)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--out", default="data")
    a = p.parse_args()
    if a.noise_level < 0 or a.drift_factor <= 0:
        p.error("noise-level must be non-negative and drift-factor must be positive")
    refs = fingerprints()
    if not TARGET:
        p.error("KESTREL_TARGET_SPECIES is required; configure it as a private GitHub Actions secret.")
    if TARGET not in refs:
        p.error("KESTREL_TARGET_SPECIES must match one of the supported biological reference species.")
    rng = np.random.default_rng(a.seed)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    x = (WAVELENGTHS - 550.0) / 150.0

    # A fixed, disclosed reference-line amplitude lets the batch response be
    # inferred from its observed amplitude in the blank spectra.
    batch_gain = float(rng.uniform(1.13, 1.17))
    line_wavelength = float(rng.choice(np.array([515.0, 520.0, 525.0])))
    calibration_line = (REFERENCE_LINE_AMPLITUDE * batch_gain
                        * gaussian(WAVELENGTHS, line_wavelength, CALIBRATION_LINE_SIGMA_NM))

    # Shared batch background: polynomial baseline plus the narrow reference line.
    batch_offset = rng.uniform(0.10, 0.24) * a.drift_factor
    batch_linear = rng.uniform(-0.10, 0.10) * a.drift_factor
    batch_quadratic = rng.uniform(0.28, 0.48) * a.drift_factor
    batch_cubic = rng.uniform(-0.035, 0.035) * a.drift_factor
    base_drift = batch_offset + batch_linear*x + batch_quadratic*x*x + batch_cubic*x*x*x

    blank_rows, blank_spectra = [], []
    for b in range(1, 4):
        perturb = (rng.uniform(-0.018, 0.018)*a.drift_factor
                   + rng.uniform(-0.012, 0.012)*a.drift_factor*x
                   + rng.uniform(-0.018, 0.018)*a.drift_factor*x*x)
        blank = base_drift + perturb + calibration_line + rng.normal(0, a.noise_level*0.10, len(x))
        blank_spectra.append(blank)
        blank_rows.extend({"blank_id":f"Blank_{b:03d}","wavelength_nm":float(w),"absorbance":float(v)}
                          for w,v in zip(WAVELENGTHS,blank))
    blank_mean = np.mean(blank_spectra, axis=0)

    scan_rows, scan_spectra = [], []
    target_spectrum = refs[TARGET]
    for rep in range(1, 6):
        replicate_drift = (rng.uniform(-0.025,0.025)*a.drift_factor
                           + rng.uniform(-0.035,0.035)*a.drift_factor*x
                           + rng.uniform(-0.055,0.055)*a.drift_factor*x*x)
        measured = batch_gain*target_spectrum + blank_mean + replicate_drift + rng.normal(0,a.noise_level,len(x))
        scan_spectra.append(measured)
        scan_rows.extend({"sample_id":"Sample_003","replicate_id":f"R{rep:02d}",
                          "wavelength_nm":float(w),"absorbance":float(v)}
                         for w,v in zip(WAVELENGTHS,measured))

    # The decoy is deliberately matched to blank-subtracted but unnormalized scans.
    refs[DECOY] = np.mean(scan_spectra, axis=0) - blank_mean
    reference_rows = [{"species":s,"wavelength_nm":float(w),"absorbance":float(v),
                       "reference_role":"decoy" if s==DECOY else "biological_reference"}
                      for s,spectrum in refs.items() for w,v in zip(WAVELENGTHS,spectrum)]
    pd.DataFrame(scan_rows).to_csv(out/"scans.csv",index=False,float_format="%.8f")
    pd.DataFrame(blank_rows).to_csv(out/"blanks.csv",index=False,float_format="%.8f")
    pd.DataFrame(reference_rows).to_csv(out/"reference_panel.csv",index=False,float_format="%.8f")
    manifest={"dataset_id":f"spectral-{rng.integers(100000,999999)}","sample_id":"Sample_003",
              "scan_replicates":5,"blank_replicates":3,"reference_species_count":len(refs),
              "wavelength_min_nm":400,"wavelength_max_nm":700,"step_nm":5,
              "instrument_reference_line_amplitude":REFERENCE_LINE_AMPLITUDE,
              "files":["scans.csv","blanks.csv","reference_panel.csv","manifest.json"],
              "data_origin":"Synthetic data created for this task",
              "batch_artifact_model":"randomized polynomial background and narrow reference-line feature"}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    (out/".truth.json").write_text(json.dumps({"species":TARGET,"decoy_species":DECOY,
       "batch_gain":batch_gain,"calibration_line_wavelength_nm":line_wavelength,
       "required_evidence_terms":["blank-derived scale calibration","polynomial baseline correction"],
       "batch_coefficients":{"offset":float(batch_offset),"linear":float(batch_linear),
       "quadratic":float(batch_quadratic),"cubic":float(batch_cubic)}},indent=2)+"\n",encoding="utf-8")
    print(f"Generated {manifest['dataset_id']} for Sample_003; batch response={batch_gain:.5f}.")

if __name__ == "__main__":
    main()
