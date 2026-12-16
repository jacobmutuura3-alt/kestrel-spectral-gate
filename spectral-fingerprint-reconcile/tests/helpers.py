#!/usr/bin/env python3
"""Verifier-only constants and scoring helpers.

This module is deliberately self-contained: the separate verifier must not
read the agent dataset, reference panel, controls, or oracle solution.
"""

EXPECTED_SPECIES = "Arabidopsis thaliana"


def score_species_identity(answer):
    return 1.0 if str(answer.get("species", "")).strip() == EXPECTED_SPECIES else 0.0


def score_evidence_quality(answer):
    evidence = str(answer.get("evidence", "")).casefold()
    has_blank = "blank" in evidence
    has_correction = any(
        term in evidence
        for term in ("correct", "normaliz", "normalis", "subtract", "compensat")
    )
    has_baseline = any(term in evidence for term in ("polynomial", "baseline", "drift"))
    if has_blank and has_correction and has_baseline:
        return 1.0
    if has_blank and has_correction:
        return 0.6
    return 0.0
