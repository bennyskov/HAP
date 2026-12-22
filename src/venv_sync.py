"""Check or sync each project's .venv: python -B -m src.venv_sync [--apply] [PROJECT ...].

A project's venv is in sync when it exists, runs HAP's Python minor version,
and has every requirement in the project's own requirements.txt installed.
Packages are never copied between projects. Without --apply nothing changes.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ("HAP", "BUD", "STRM")
ENV = os.environ | {"PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1"}


def run(args: list[str], cwd: Path, timeout: float) -> str:
    return subprocess.run(
        args, cwd=cwd, env=ENV, stdin=subprocess.DEVNULL, capture_output=True,
        encoding="utf-8", errors="replace", check=True, timeout=timeout,
    ).stdout


def python_info(python: Path) -> tuple[str, str]:
    """Return (major.minor, base interpreter) for a venv's python."""
    out = run([str(python), "-I", "-c",
               "import sys; print('%d.%d' % sys.version_info[:2]); print(sys._base_executable)"],
              python.parent, 20).split("\n")
    return out[0], out[1]


def missing_requirements(repo: Path) -> list[str]:
    """Packages pip would install from requirements.txt (dry run, no changes)."""
    report = run([str(repo / ".venv/bin/python"), "-m", "pip", "install", "--dry-run", "--quiet",
                  "--report", "-", "-r", "requirements.txt"], repo, 180)
    return sorted(item["metadata"]["name"] for item in json.loads(report or "{}").get("install", []))


def check(repo: Path, reference: str) -> list[str]:
    """Return findings for one project; an empty list means in sync."""
    python = repo / ".venv/bin/python"
    if not (repo / "requirements.txt").is_file():
        return ["requirements.txt is missing"]
    if not python.exists() or not (repo / ".venv/pyvenv.cfg").is_file():
        return [".venv is missing"]
    version, _ = python_info(python)
    if version != reference:
        return [f".venv uses Python {version}, HAP uses {reference}"]
    missing = missing_requirements(repo)
    return [f"{len(missing)} requirement(s) not installed: {', '.join(missing)}"] if missing else []


def sync(repo: Path, reference: str, base: str) -> None:
    python = repo / ".venv/bin/python"
    if repo != ROOT and (not python.exists() or python_info(python)[0] != reference):
        run([base, "-m", "venv", "--clear", ".venv"], repo, 120)
    run([str(python), "-m", "pip", "install", "--quiet", "-r", "requirements.txt"], repo, 900)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="recreate or install to fix drift")
    parser.add_argument("projects", nargs="*", default=list(PROJECTS))
    args = parser.parse_args(argv)
    try:
        reference, base = python_info(ROOT / ".venv/bin/python")
    except (OSError, subprocess.SubprocessError, IndexError):
        print("Venv sync: HAP: ERROR - HAP .venv is unavailable; it is the reference")
        return 1

    failed = False
    for name in args.projects:
        repo = ROOT.parent / name
        try:
            findings = check(repo, reference)
            if findings and args.apply and findings != ["requirements.txt is missing"]:
                sync(repo, reference, base)
                findings = check(repo, reference)
                if not findings:
                    print(f"Venv sync: {name}: OK - synced to Python {reference} and requirements.txt")
                    continue
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            reason = f"exited {error.returncode}" if isinstance(error, subprocess.CalledProcessError) \
                else type(error).__name__
            findings = [f"check or sync failed ({reason})"]
        if findings:
            failed = True
            print(f"Venv sync: {name}: WARN - {'; '.join(findings)}")
        else:
            print(f"Venv sync: {name}: OK - Python {reference}, requirements installed")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
