#!/usr/bin/env python3
"""Execute five fresh-data rounds and enforce the Local Difficulty Gate."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from data_generator import DEFAULT_NOISE_LEVEL, DEFAULT_DRIFT_FACTOR

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


def run(command, env=None):
    subprocess.run(command, check=True, env=env)


def write_failure_report(round_number, rounds, error_code):
    result = {}
    if Path("result.json").exists():
        try:
            result = json.loads(Path("result.json").read_text(encoding="utf-8"))
        except Exception:
            result = {}
    errors = result.get("provider_errors", [])
    selected = result.get("selected_models", [])
    lines = [
        "# Project Kestrel — NVIDIA NIM Difficulty Gate", "",
        "- Status: INCOMPLETE — round %s of %s did not complete." % (round_number, rounds),
        "- Process exit code: %s" % error_code,
        "- Successful candidates: %s" % result.get(
            "successful_model_count", len(result.get("candidates", []))
        ),
        "- Expected candidates: %s" % result.get("expected_model_count", len(selected)),
        "", "## Selected NVIDIA NIM model pool", "",
    ]
    for item in selected:
        lines.append("- nvidia: " + item.get("model", "unknown"))
    lines += ["", "## NVIDIA NIM model errors", ""]
    if errors:
        for item in errors:
            lines.append("- **%s**: %s" % (
                item.get("model", "unknown"), item.get("error", "unknown error")
            ))
    else:
        lines.append("- No structured model errors were recorded. Inspect the preceding workflow log.")
    lines += [
        "", "## Gate decision", "",
        "The evaluation was not scored because every selected NVIDIA NIM model must return a valid answer.",
        "A partial model pool is never averaged, preventing missing models from biasing the difficulty score.",
    ]
    Path("results_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    config = tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))
    rounds = int(config.get("num_rounds", 5))
    target = float(config.get("target_max_score", 0.6))
    noise = float(os.getenv("NOISE_LEVEL", config.get("noise_level", DEFAULT_NOISE_LEVEL)))
    drift = float(os.getenv("DRIFT_FACTOR", config.get("drift_factor", DEFAULT_DRIFT_FACTOR)))
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--noise-level", type=float, default=noise)
    parser.add_argument("--drift-factor", type=float, default=drift)
    parser.add_argument("--seed-offset", type=int, default=0)
    args = parser.parse_args()

    entries, scores = [], []
    model_pool = None
    for number in range(1, rounds + 1):
        print("=== Round %s/%s ===" % (number, rounds), flush=True)
        run([
            sys.executable, "data_generator.py",
            "--noise-level", str(args.noise_level),
            "--drift-factor", str(args.drift_factor),
            "--seed", str(8100 + args.seed_offset + number),
        ])
        try:
            run([sys.executable, "solver_agent.py"])
        except subprocess.CalledProcessError as exc:
            write_failure_report(number, rounds, exc.returncode)
            print(
                "INCOMPLETE: round %s did not receive valid answers from every selected model." % number,
                file=sys.stderr,
            )
            sys.exit(2)

        result = json.loads(Path("result.json").read_text(encoding="utf-8"))
        current_pool = [
            "nvidia:" + item.get("model", "unknown")
            for item in result.get("selected_models", [])
        ]
        if model_pool is None:
            model_pool = current_pool
        elif current_pool != model_pool:
            raise RuntimeError(
                "The NVIDIA NIM model pool changed between rounds; refusing to compare scores."
            )
        if len(current_pool) != int(result.get("expected_model_count", -1)):
            raise RuntimeError("Selected model count does not match the expected model count.")
        run([sys.executable, "verifier.py"])
        detail = json.loads(Path("score_detail.json").read_text(encoding="utf-8"))
        score = float(detail["score"])
        scores.append(score)
        if score == 0:
            reason = "Unsolvable: no candidate earned any credit."
        elif score > target:
            reason = "Too Easy: average round score exceeds the configured threshold."
        else:
            reason = "Within target difficulty for this round."
        entries.append({
            "round": number,
            "score": score,
            "reason": reason,
            "candidate_scores": detail["candidate_scores"],
            "dataset_id": detail["dataset_id"],
        })

    average = sum(scores) / len(scores) if scores else 0.0
    status = "PASS" if 0.0 < average <= target else (
        "UNSOLVABLE" if average == 0.0 else "TOO EASY"
    )
    model_count = len(model_pool or [])
    lines = [
        "# Project Kestrel — NVIDIA NIM Difficulty Gate", "",
        "- Task: spectral-fingerprint-reconcile",
        "- Rounds: %s" % rounds,
        "- Model pool: %s NVIDIA NIM models" % model_count,
        "- Total independent evaluations expected: %s" % (rounds * model_count),
        "- Target: 0.0 < average score <= %.2f" % target,
        "- Noise level: %s" % args.noise_level,
        "- Drift factor: %s" % args.drift_factor,
        "", "| Round | Score | Reason | Dataset |", "|---:|---:|---|---|",
    ]
    for entry in entries:
        lines.append("| %s | %.4f | %s | %s |" % (
            entry["round"], entry["score"], entry["reason"], entry["dataset_id"]
        ))
    lines += [
        "", "## Final result: " + status, "",
        "**Average score:** %.4f" % average, "",
        "## Candidate-level detail", "",
    ]
    for entry in entries:
        lines.append("### Round %s" % entry["round"])
        for candidate in entry["candidate_scores"]:
            lines.append(
                "- %s: %.4f (species=%s, evidence=%s)" % (
                    candidate["model"], candidate["score"],
                    candidate["species_ok"], candidate["evidence_ok"]
                )
            )
        lines.append("")
    lines += [
        "## Interpretation", "",
        "- PASS: the mean score is greater than 0 and no more than the configured maximum.",
        "- TOO EASY: increase noise_level and/or drift_factor, then rerun.",
        "- UNSOLVABLE: reduce noise_level and/or drift_factor, or inspect provider errors and task ambiguity.",
        "- INCOMPLETE: at least one selected model failed; no partial-pool score is accepted.",
        "- The report records the live selected NVIDIA NIM model pool, not a hard-coded total.",
    ]
    Path("results_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n%s: average score %.4f across %s rounds." % (status, average, rounds))
    if status != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
