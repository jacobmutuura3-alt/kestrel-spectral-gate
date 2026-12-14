# Spectral fingerprint reconciliation

You are given a synthetic spectrophotometry export for one unidentified plant sample, together with instrument blanks, a reference panel, and a manifest.

Determine which reference species best matches the unknown sample. Return a JSON object with exactly these fields:

- species: the full scientific name of the best-supported species.
- corrected_ratio: a numeric diagnostic ratio derived from the corrected sample spectrum. State the ratio as the corrected absorbance near 535 nm divided by the corrected absorbance near 675 nm.
- evidence: a concise explanation citing the data files and the checks you performed.

Use the replicate scans and blank measurements rather than relying on a single observation. Account for instrument baseline effects and compare the unknown against the complete reference panel. Do not guess when the evidence is weak. The evidence must explicitly mention the phrase "corrected ratio" and the word "manifest".

Output valid JSON only. Do not include Markdown fences or additional commentary.
