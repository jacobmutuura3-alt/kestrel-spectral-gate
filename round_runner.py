#!/usr/bin/env python3
"""Execute five fresh-data rounds and enforce the Local Difficulty Gate."""
from __future__ import annotations
import argparse, json, os, subprocess, sys
from pathlib import Path
from data_generator import DEFAULT_NOISE_LEVEL, DEFAULT_DRIFT_FACTOR
try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

def run(command, env=None):
    subprocess.run(command, check=True, env=env)

def main():
    config = tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))
    rounds = int(config.get("num_rounds",5))
    target = float(config.get("target_max_score",0.6))
    noise = float(os.getenv("NOISE_LEVEL",config.get("noise_level",DEFAULT_NOISE_LEVEL)))
    drift = float(os.getenv("DRIFT_FACTOR",config.get("drift_factor",DEFAULT_DRIFT_FACTOR)))
    parser = argparse.ArgumentParser()
    parser.add_argument("--noise-level",type=float,default=noise)
    parser.add_argument("--drift-factor",type=float,default=drift)
    args = parser.parse_args()
    entries, scores = [], []
    for n in range(1, rounds+1):
        print(f"=== Round {n}/{rounds} ===", flush=True)
        run([sys.executable,"data_generator.py","--noise-level",str(args.noise_level),
             "--drift-factor",str(args.drift_factor),"--seed",str(8100+n)])
        run([sys.executable,"solver_agent.py"])
        run([sys.executable,"verifier.py"])
        detail = json.loads(Path("score_detail.json").read_text(encoding="utf-8"))
        score = float(detail["score"])
        scores.append(score)
        if score == 0:
            reason = "Unsolvable: no candidate earned any credit."
        elif score > target:
            reason = "Too Easy: average round score exceeds the configured threshold."
        else:
            reason = "Within target difficulty for this round."
        entries.append({"round":n,"score":score,"reason":reason,"candidate_scores":detail["candidate_scores"],
                        "dataset_id":detail["dataset_id"]})
    average = sum(scores)/len(scores) if scores else 0.0
    status = "PASS" if 0.0 < average <= target else ("UNSOLVABLE" if average == 0.0 else "TOO EASY")
    lines = ["# Project Kestrel — Local Difficulty Gate","",
             f"- Task: spectral-fingerprint-reconcile",f"- Rounds: {rounds}",
             f"- Target: 0.0 < average score <= {target:.2f}",
             f"- Noise level: {args.noise_level}",f"- Drift factor: {args.drift_factor}","",
             "| Round | Score | Reason | Dataset |","|---:|---:|---|---|"]
    for e in entries:
        lines.append(f"| {e['round']} | {e['score']:.4f} | {e['reason']} | {e['dataset_id']} |")
    lines += ["",f"## Final result: {status}","",f"**Average score:** {average:.4f}","",
              "## Candidate-level detail",""]
    for e in entries:
        lines.append(f"### Round {e['round']}")
        for c in e["candidate_scores"]:
            lines.append(f"- {c['model']}: {c['score']:.4f} (species={c['species_ok']}, ratio={c['ratio_ok']}, evidence={c['evidence_ok']})")
        lines.append("")
    lines += ["## Interpretation","",
              "- PASS: the mean score is greater than 0 and no more than the configured maximum.",
              "- TOO EASY: increase noise_level and/or drift_factor in data_generator.py, then rerun.",
              "- UNSOLVABLE: reduce noise_level and/or drift_factor, or inspect provider errors and task ambiguity."]
    Path("results_log.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(f"\n{status}: average score {average:.4f} across {rounds} rounds.")
    if status != "PASS":
        sys.exit(1)

if __name__ == "__main__":
    main()
