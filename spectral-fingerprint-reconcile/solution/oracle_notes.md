# Oracle notes — Spectral Reconcile

## Evidence
The public inputs contain five replicate measurements for `Sample_003`, three batch blanks, and a biological reference panel with a non-biological decoy profile. The accepted identity for this packaged dataset is *Arabidopsis thaliana*. The explanation must cite blank-derived correction, residual smooth baseline handling, and distinguishing spectral features rather than merely naming a species.

## Working
The verifier checks the final structured answer against the task rubric. The analysis should use all blank replicates to characterize the common blank contribution, normalize that contribution before comparing sample replicates with references, and account for smooth residual baseline variation. The reported ratio is retained as a numeric field for auditability.

## Assumptions
The packaged CSV files are the authoritative public measurements. Wavelengths are in nanometres and absorbance values are numeric. The reference panel includes biological profiles and one deliberately confounding decoy profile.

## Boundaries
The task is limited to the packaged synthetic dataset. It does not support claims about field specimens, clinical diagnosis, or biological function. The non-biological decoy must not be reported as the sample's species.

## Alternatives
Equivalent normalization and baseline approaches are acceptable when they produce a defensible biological identification and the evidence explains the treatment of the blanks and residual drift. A different numerical implementation is not penalized solely for using a different fitting method.

## Rubric map
- `species_identity`: exact full binomial identity in `species`.
- `evidence_quality`: explanation must refer to the blanks, their correction/normalization, and polynomial or smooth baseline/drift handling.
- `must_have`: `species`, `evidence`, and numeric `blank_normalization_ratio` fields must be present.

## Verification
`tests/test.sh` reads `/workspace/output/answer.json`, validates the required fields, evaluates the identity and evidence criteria, and writes a numeric reward to `/logs/verifier/reward.txt`. The expected identity is held in the verifier image under `/tests/expected.json`; it is not copied into the agent environment image.
