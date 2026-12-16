#!/usr/bin/env python3
"""Verify Rust and Python basis replay against a shared fixture."""

from __future__ import annotations

import difflib
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str], environment: dict[str, str]) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")

        raise RuntimeError(
            f"command failed with exit status {result.returncode}: "
            + " ".join(command)
        )

    return result.stdout


def compare(
    expected: str,
    actual: str,
    expected_name: str,
    actual_name: str,
) -> bool:
    if expected == actual:
        return True

    difference = difflib.unified_diff(
        expected.splitlines(keepends=True),
        actual.splitlines(keepends=True),
        fromfile=expected_name,
        tofile=actual_name,
    )

    sys.stderr.writelines(difference)
    return False


def main() -> int:
    environment = os.environ.copy()
    python_source = str(ROOT / "python" / "src")
    existing_path = environment.get("PYTHONPATH")

    environment["PYTHONPATH"] = (
        python_source
        if not existing_path
        else python_source + os.pathsep + existing_path
    )

    events = ROOT / "fixtures" / "basis-events.csv"

    try:
        expected = (
            ROOT / "fixtures" / "basis-expected.csv"
        ).read_text(encoding="utf-8")

        rust = run(
            [
                "cargo",
                "run",
                "--quiet",
                "-p",
                "dirac-rv",
                "--example",
                "basis_replay",
                "--",
                str(events),
            ],
            environment,
        )

        python = run(
            [
                sys.executable,
                "-m",
                "dirac_research.basis_replay",
                str(events),
            ],
            environment,
        )

        checks = [
            compare(expected, rust, "expected", "rust"),
            compare(expected, python, "expected", "python"),
            compare(rust, python, "rust", "python"),
        ]

        if not all(checks):
            return 1

        destination = ROOT / "artifacts" / "basis"
        destination.mkdir(parents=True, exist_ok=True)

        (destination / "rust.csv").write_text(
            rust, encoding="utf-8"
        )
        (destination / "python.csv").write_text(
            python, encoding="utf-8"
        )

    except (OSError, RuntimeError) as error:
        print(f"basis verification failed: {error}", file=sys.stderr)
        return 1

    print(
        "PASS: Rust and Python match all 14 expected basis outcomes."
    )
    print("Decision files: artifacts/basis/rust.csv and python.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
