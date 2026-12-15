#!/usr/bin/env python3
"""Bounded adaptive evaluation; package the task only after a genuine PASS."""
from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

MAX_ATTEMPTS = 8
NOISE_STEP = 0.04
DRIFT_STEP = 0.08
MIN_NOISE, MAX_NOISE = 0.12, 0.55
MIN_DRIFT, MAX_DRIFT = 0.55, 1.65
TASK_ID = "spectral-fingerprint-reconcile"


def read_config():
    return tomllib.loads(Path("config.toml").read_text(encoding="utf-8"))


def run_attempt(number: int, noise: float, drift: float):
    command = [
        sys.executable, "round_runner.py",
        "--noise-level", f"{noise:.4f}",
        "--drift-factor", f"{drift:.4f}",
        "--seed-offset", str(number * 10000),
    ]
    print(
        f"\n===== AUTOMATIC ATTEMPT {number}/{MAX_ATTEMPTS} "
        f"(noise={noise:.3f}, drift={drift:.3f}) =====",
        flush=True,
    )
    completed = subprocess.run(command, check=False)
    report_path = Path("results_log.md")
    report = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    status_match = re.search(r"^## Final result: (PASS|TOO EASY|UNSOLVABLE)\s*$", report, re.M)
    score_match = re.search(r"Average score:\*\*\s*([0-9.]+)", report)
    if status_match:
        status = status_match.group(1)
        average = float(score_match.group(1)) if score_match else None
    else:
        status, average = "INCOMPLETE", None
    return {
        "attempt": number,
        "noise_level": round(noise, 4),
        "drift_factor": round(drift, 4),
        "status": status,
        "average_score": average,
        "exit_code": completed.returncode,
    }


def make_submission_zip():
    output = Path("submission")
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{TASK_ID}.zip"
    required = [
        Path("instruction.md"),
        Path("author_meta.json"),
        Path("data/scans.csv"),
        Path("data/blanks.csv"),
        Path("data/reference_panel.csv"),
        Path("data/manifest.json"),
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("Cannot package submission; required files are missing: " + ", ".join(missing))
    readme = (
        "# Spectral fingerprint identification task\n\n"
        "Task ID: " + TASK_ID + "\n\n"
        "Read instruction.md and use the four public files under data/. "
        "This archive contains task instructions, the public synthetic dataset, "
        "and author metadata. Private verifier truth and credentials are excluded.\n"
    )
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(f"{TASK_ID}/README.md", readme)
        for path in required:
            bundle.write(path, arcname=f"{TASK_ID}/{path.as_posix()}")
    return archive


def write_report(history, outcome, target, archive=None):
    lines = [
        "# Project Kestrel automatic difficulty tuning",
        "",
        f"- Outcome: {outcome}",
        f"- Task: {TASK_ID}",
        f"- Attempts used: {len(history)}",
        f"- Required score range: 0.0 < average <= {target:.2f}",
    ]
    if archive:
        lines.append(f"- Submission archive: {archive.as_posix()}")
        lines.append(f"- Passing average: {history[-1]['average_score']:.4f}")
    else:
        lines.append("- No submission ZIP was created because a valid PASS was not attained.")
    lines += [
        "",
        "| Attempt | Noise | Drift | Status | Average |",
        "|---:|---:|---:|---|---:|",
    ]
    for item in history:
        avg = "—" if item["average_score"] is None else f"{item['average_score']:.4f}"
        lines.append(
            f"| {item['attempt']} | {item['noise_level']:.3f} | "
            f"{item['drift_factor']:.3f} | {item['status']} | {avg} |"
        )
    Path("auto_tuning_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    config = read_config()
    target = float(config.get("target_max_score", 0.6))
    if target != 0.6:
        raise RuntimeError("The automatic gate expects the approved 0.60 threshold; refusing to alter it.")
    noise = float(config.get("noise_level", 0.30))
    drift = float(config.get("drift_factor", 1.10))
    history = []

    for attempt in range(1, MAX_ATTEMPTS + 1):
        result = run_attempt(attempt, noise, drift)
        history.append(result)
        print(
            f"Attempt {attempt}: {result['status']}; "
            f"average={result['average_score']}; exit={result['exit_code']}",
            flush=True,
        )
        if result["status"] == "PASS" and result["exit_code"] == 0:
            archive = make_submission_zip()
            write_report(history, "PASS", target, archive)
            print(f"PASS attained. Submission ZIP created: {archive}", flush=True)
            return

        if result["status"] == "INCOMPLETE":
            print(
                "Stopping: provider/model failure is not a difficulty score. "
                "No submission ZIP will be produced.",
                file=sys.stderr,
            )
            break
        if result["status"] == "TOO EASY":
            noise += NOISE_STEP
            drift += DRIFT_STEP
        elif result["status"] == "UNSOLVABLE":
            noise -= NOISE_STEP
            drift -= DRIFT_STEP
        if not (MIN_NOISE <= noise <= MAX_NOISE and MIN_DRIFT <= drift <= MAX_DRIFT):
            print("Stopping: safe tuning bounds reached; no ZIP will be produced.", file=sys.stderr)
            break

    write_report(history, "NO PASS", target)
    sys.exit(1)


if __name__ == "__main__":
    main()
