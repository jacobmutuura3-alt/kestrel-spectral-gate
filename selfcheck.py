#!/usr/bin/env python3
"""Local author pre-upload check for Kestrel tasks.

Runs package checks, public text overlap, and local offline grader controls.
The intake service also checks similarity against its private corpus.

Usage:
    python3 selfcheck.py <task_zip_or_dir> [--g1-only] [--sync-query]  [--json <verdict.json>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Import kestrel_kit from the same folder as selfcheck.py (works both in kit repo and starter ZIP)
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from kestrel_kit.cli import run_pipeline  # noqa: E402
from kestrel_kit.g1 import run_g1  # noqa: E402
from kestrel_kit.g2 import InfraError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="selfcheck.py",
        description="Run Kestrel pre-upload checks locally (G1 static + offline Docker oracle/empty/controls).",
    )
    parser.add_argument("input", type=Path, help="Path to your task ZIP file or <task_slug>/ directory.")
    parser.add_argument(
        "--lane",
        choices=("kestrel",),
        default="kestrel",
        help="Validation lane profile ('science' default, or optional 'kestrel' biology profile).",
    )
    parser.add_argument(
        "--g1-only",
        action="store_true",
        help="Run G1 static checks only (skip Docker offline build and control runs).",
    )
    parser.add_argument(
        "--sync-query",
        action="store_true",
        help="Copy instruction.md byte-for-byte into author_meta.json['query'] before running checks (task directory only).",
    )
    parser.add_argument(
        "--sync-rubrics",
        action="store_true",
        help="Copy root rubrics.json byte-for-byte to tests/rubrics.json before running checks (task directory only).",
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=None,
        dest="json_out",
        help="Optionally save the full JSON verdict to this file.",
    )
    args = parser.parse_args(argv)

    os.umask(0o022)

    if args.sync_query:
        if not args.input.is_dir():
            print("ERROR: --sync-query requires a task directory path, not a ZIP archive.", file=sys.stderr)
            return 2
        inst_path = args.input / "instruction.md"
        meta_path = args.input / "author_meta.json"
        if not inst_path.is_file() or not meta_path.is_file():
            print("ERROR: --sync-query requires both instruction.md and author_meta.json.", file=sys.stderr)
            return 2
        meta_doc = json.loads(meta_path.read_text(encoding="utf-8"))
        meta_doc["query"] = inst_path.read_text(encoding="utf-8")
        meta_path.write_text(json.dumps(meta_doc, indent=2) + "\n", encoding="utf-8")
        print(f"Synced author_meta.json['query'] from {inst_path} ({len(meta_doc['query'])} chars).", file=sys.stderr)

    if args.sync_rubrics:
        if not args.input.is_dir():
            print("ERROR: --sync-rubrics requires a task directory path, not a ZIP archive.", file=sys.stderr)
            return 2
        root_rub = args.input / "rubrics.json"
        tests_dir = args.input / "tests"
        if not root_rub.is_file() or not tests_dir.is_dir():
            print("ERROR: --sync-rubrics requires both rubrics.json and tests/ directory.", file=sys.stderr)
            return 2
        dst_rub = tests_dir / "rubrics.json"
        dst_rub.write_bytes(root_rub.read_bytes())
        print(f"Synced tests/rubrics.json from {root_rub} ({dst_rub.stat().st_size} bytes).", file=sys.stderr)

    try:
        if args.g1_only:
            verdict, _ = run_g1(args.input, lane=args.lane, private_similarity=False)
        else:
            # Locally, if uv isn't installed on an author's laptop, skip G2_HARBOR_LOAD cleanly
            # while still running all Docker builds, isolation proofs, and control replays.
            verdict = run_pipeline(args.input, require_harbor=False, lane=args.lane, private_similarity=False)
    except InfraError as exc:
        print(f"ERROR (local environment): {exc}", file=sys.stderr)
        print("Tip: ensure Docker is running locally, or pass --g1-only for static checks.", file=sys.stderr)
        return 2

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")

    sys.stdout.write(verdict.get("feedback_text", ""))

    status = verdict.get("status")
    if status == "PASS":
        return 0
    if status in ("INFRA_ERROR", "INFRA_RETRY"):
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
