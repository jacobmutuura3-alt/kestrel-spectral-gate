# Spectral fingerprint identification

Determine the true biological identity of Sample_003 based on spectral consistency with the reference panel, accounting for instrument artifacts found in the batch blanks.

Return valid JSON only, with exactly these fields:
- `species`: the full binomial scientific name of the biological identity.
- `evidence`: a concise, data-grounded explanation of the spectral comparisons and instrument-artifact handling used to reach the conclusion.

Do not identify a non-biological artifact profile as the biological sample. Do not guess when the evidence is insufficient.
