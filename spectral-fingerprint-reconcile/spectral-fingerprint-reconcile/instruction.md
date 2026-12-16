# Spectral fingerprint identification

As-of date: 2026-12-16

Determine the true biological identity of Sample_003 by comparing its replicate spectra with the biological reference panel. The requested answer is the full species binomial name supported by the spectra.

The blank measurements contain batch-specific residual artifacts that spectrally resemble known contaminants. Determine the true identity by rigorously normalizing the blank contribution before comparing to the reference panel. Approximate corrections may lead to misidentification.

Use all blank replicates to characterize the shared contaminant-shaped contribution and the smooth batch background. Correct each Sample_003 replicate for the blank contribution, inspect the remaining replicate residuals for smooth baseline drift, model and remove that residual with an appropriate low-order polynomial correction, and compare the corrected replicate pattern with the biological reference spectra. Explain which spectral features support the selected identity and why the non-biological decoy is excluded.

Return valid JSON only, with exactly these fields:
- `species`: the full binomial scientific name of the biological identity.
- `evidence`: a concise, data-grounded explanation. State how the batch blanks were used, how the remaining polynomial baseline/drift artifact was modeled or corrected, and how the blank contribution was normalized.
- `blank_normalization_ratio`: the numeric blank-normalization ratio you applied, as a JSON number (not a quoted string).

Do not identify a non-biological artifact profile as the biological sample. Do not claim a correction you did not perform, and do not guess when the evidence is insufficient.
