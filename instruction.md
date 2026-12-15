# Spectral fingerprint identification

Determine the true biological identity of Sample_003 by comparing its replicate spectra with the biological reference panel. The measurements contain two distinct instrument effects, and both must be handled before assigning a species:

1. Use the batch blanks to estimate and subtract the shared batch background from each Sample_003 replicate.
2. Inspect the blank-corrected replicate residuals for remaining smooth baseline drift. Model and remove that residual with an appropriate low-order polynomial baseline correction; do not mistake the drift or the raw-artifact decoy for a biological fingerprint.
3. Compare the corrected replicate pattern with the biological reference spectra. Explain which spectral features support the selected identity and why the non-biological decoy is excluded.

Return valid JSON only, with exactly these fields:
- `species`: the full binomial scientific name of the biological identity.
- `evidence`: a concise, data-grounded explanation. Explicitly state how the batch blanks were subtracted and how the remaining polynomial baseline/drift artifact was modeled or corrected, then summarize the corrected spectral comparison.

Do not identify a non-biological artifact profile as the biological sample. Do not claim a correction you did not perform, and do not guess when the evidence is insufficient.
