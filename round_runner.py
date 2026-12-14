#!/usr/bin/env python3
"""Execute five fresh-data rounds and enforce the Local Difficulty Gate."""
from __future__ import annotations

import argparse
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
    detail = {}
    result = {}
    if Path("result.json").exists():
        try:
            result = json.loads(Path("result.json").read_text(encoding="utf-8"))
        except Exception:
            result = {}
    errors = result.get("provider_errors", [])
    selected = result.get("selected_models", [])
    lines = [
        "# Project Kestrel — Two-Provider Difficulty Gate",
        "",
        f"- Status: INCOMPLETE — round {round_number} of {rounds} did not complete.",
        f"- Process exit code: {error_code}",
        f"- Successful candidates: {result.get('successful_model_count', len(result.get('candidates', [])))}",
        f"- Expected candidates: {result.get('expected_model_count', len(selected))}",
        "",
        "## Selected model pool",
        "",
    ]
    for item in selected:
        lines.append(f"- {item.get('provider')}: {item.get('model')}")
    lines += ["", "## Provider/model errors", ""]
    if errors:
        for item in errors:
            lines.append(f"- **{item.get('model', 'unknown')}**: {item.get('error', 'unknown error')}")
    else:
        lines.append("- No structured provider errors were recorded. Inspect the preceding workflow log.")
    lines += [
        "",
        "## Gate decision",
        "",
        "The evaluation was not scored because the complete configured model pool did not return valid answers.",
        "A partial model pool is never averaged, preventing missing models from biasing the difficulty score.",
    ]
    Path("results_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    config = tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))
    rounds = int(config.get("num_rounds", 5))
    target = float(config.get("target_max_score", 0.6))
    noise = float(os.getenv("NOISE_LEVEL", config.get("noise_level", DEFAULT_NOISE_LEVEL)))
    drift = float(os.getenv("DRIFT_FACTOR", config.get("drift_factor", DEFAULT_DRIFT_FACTOR)))
    parser = argparse.ArgumentParser()
    parser.add_argument("--noise-level", type=float, default=noise)
    parser.add_argument("--drift-factor", type=float, default=drift)
    args = parser.parse_args()

    entries, scores = [], []
    model_pool = None
    for n in range(1, rounds + 1):
        print(f"=== Round {n}/{rounds} ===", flush=True)
        run([
            sys.executable, "data_generator.py",
            "--noise-level", str(args.noise_level),
            "--drift-factor", str(args.drift_factor),
            "--seed", str(8100 + n),
        ])
        try:
            run([sys.executable, "solver_agent.py"])
        except subprocess.CalledProcessError as exc:
            write_failure_report(n, rounds, exc.returncode)
            print(
                f"INCOMPLETE: round {n} did not receive valid answers from every configured model.",
                file=sys.stderr,
            )
            sys.exit(2)

        result = json.loads(Path("result.json").read_text(encoding="utf-8"))
        current_pool = [
            f"{item.get('provider', 'unknown')}:{item.get('model', 'unknown')}"
            for item in result.get("selected_models", [])
        ]
        if model_pool is None:
            model_pool = current_pool
        elif current_pool != model_pool:
            raise RuntimeError(
                "The discovered model pool changed between rounds; refusing to compare "
                "scores from different model sets."
            )
        if len(current_pool) != int(result.get("expected_model_count", -1)):
            raise RuntimeError("Selected model count does not match the solver's expected model count.")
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
            "round": n,
            "score": score,
            "reason": reason,
            "candidate_scores": detail["candidate_scores"],
            "dataset_id": detail["dataset_id"],
        })

    average = sum(scores) / len(scores) if scores else 0.0
    status = "PASS" if 0.0 < average <= target else (
        "UNSOLVABLE" if average == 0.0 else "TOO EASY"
    )
    openrouter_count = sum(model.startswith("openrouter:") for model in (model_pool or []))
    freemodel_count = sum(model.startswith("freemodel:") for model in (model_pool or []))
    model_count = len(model_pool or [])
    lines = [
        "# Project Kestrel — Two-Provider Difficulty Gate",
        "",
        "- Task: spectral-fingerprint-reconcile",
        f"- Rounds: {rounds}",
        f"- Model pool: {openrouter_count} OpenRouter routes + {freemodel_count} FreeModel routes ({model_count} total)",
        f"- Total independent evaluations expected: {rounds * model_count}",
        f"- Target: 0.0 < average score <= {target:.2f}",
        f"- Noise level: {args.noise_level}",
        f"- Drift factor: {args.drift_factor}",
        "",
        "| Round | Score | Reason | Dataset |",
        "|---:|---:|---|---|",
    ]
    for entry in entries:
        lines.append(
            f"| {entry['round']} | {entry['score']:.4f} | {entry['reason']} | {entry['dataset_id']} |"
        )
    lines += ["", f"## Final result: {status}", "", f"**Average score:** {average:.4f}", "",
              "## Candidate-level detail", ""]
    for entry in entries:
        lines.append(f"### Round {entry['round']}")
        for candidate in entry["candidate_scores"]:
            lines.append(
                f"- {candidate['model']}: {candidate['score']:.4f} "
                f"(species={candidate['species_ok']}, ratio={candidate['ratio_ok']}, "
                f"evidence={candidate['evidence_ok']})"
            )
        lines.append("")
    lines += [
        "## Interpretation",
        "",
        "- PASS: the mean score is greater than 0 and no more than the configured maximum.",
        "- TOO EASY: increase noise_level and/or drift_factor in data_generator.py, then rerun.",
        "- UNSOLVABLE: reduce noise_level and/or drift_factor, or inspect provider errors and task ambiguity.",
        "- INCOMPLETE: at least one selected model failed; no partial-pool score is accepted.",
        "- The report counts the live selected model pool, not a hard-coded expected total.",
    ]
    Path("results_log.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{status}: average score {average:.4f} across {rounds} rounds.")
    if status != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
