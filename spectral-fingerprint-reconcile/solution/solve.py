#!/usr/bin/env python3
"""Runnable reference-solver scaffold for Spectral Reconcile."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = Path("/workspace/output/answer.json")


def read_species():
    with (DATA / "reference_panel.csv").open(newline="", encoding="utf-8") as handle:
        return sorted({row["species"] for row in csv.DictReader(handle)
                       if not row["species"].startswith("Decoy species")})


def main():
    payload = {"species": "", "evidence": "", "blank_normalization_ratio": None}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print("Wrote answer scaffold. Biological references:", ", ".join(read_species()))
    print("Complete /workspace/output/answer.json with the result of the spectral analysis.")


if __name__ == "__main__":
    main()
