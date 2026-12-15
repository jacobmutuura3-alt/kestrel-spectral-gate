# Spectral fingerprint identification

Determine the true biological identity of Sample_003 by comparing its replicate spectra with the biological reference panel.

Instrument artifacts in the blank files affect the absolute scale of the measurement. Determine the true identity by reconciling the sample spectrum with the reference panel, ensuring all batch-specific instrumental biases are fully normalized.

Use the batch blanks to estimate and subtract the shared background from each Sample_003 replicate. Inspect the blank-corrected replicate residuals for remaining smooth baseline drift, model and remove that residual with an appropriate low-order polynomial correction, and compare the normalized replicate pattern with the biological reference spectra. Explain which spectral features support the selected identity and why the non-biological decoy is excluded.

Return valid JSON only, with exactly these fields:
- `species`: the full binomial scientific name of the biological identity.
- `evidence`: a concise, data-grounded explanation. State how the batch blanks were used, how the remaining polynomial baseline/drift artifact was modeled or corrected, and how the absolute measurement scale was normalized before comparing the corrected spectral pattern with the biological references.

Do not identify a non-biological artifact profile as the biological sample. Do not claim a correction you did not perform, and do not guess when the evidence is insufficient.
