"""Check or sync each project's .venv: python -B -m src.venv_sync [--apply | --upgrade] [PROJECT ...].

A project's venv is in sync when it exists, runs HAP's Python minor version,
and has every requirement in the project's own requirements.txt installed.
Packages are never copied between projects. Without --apply or --upgrade nothing changes.
--upgrade syncs, then upgrades pip and each requirement to the newest version its
specifier allows; if pip check then fails, the previous versions are reinstalled.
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


def installed(repo: Path) -> dict[str, str]:
    """Installed distributions as {lowercased name: version}."""
    out = run([str(repo / ".venv/bin/python"), "-m", "pip", "list", "--format=json"], repo, 60)
    return {item["name"].lower(): item["version"] for item in json.loads(out)}


def upgrade(repo: Path) -> str:
    """Upgrade pip and requirements within their specifiers; roll back if pip check fails."""
    pip = [str(repo / ".venv/bin/python"), "-m", "pip"]
    before = installed(repo)
    run([*pip, "install", "--quiet", "--upgrade", "pip", "-r", "requirements.txt"], repo, 900)
    after = installed(repo)
    changed = sorted(name for name, version in after.items() if before.get(name) != version)
    try:
        run([*pip, "check"], repo, 60)
    except subprocess.CalledProcessError:
        restore = [f"{name}=={before[name]}" for name in changed if name in before]
        added = [name for name in changed if name not in before]
        if restore:
            run([*pip, "install", "--quiet", *restore], repo, 900)
        if added:
            run([*pip, "uninstall", "--quiet", "--yes", *added], repo, 300)
        return f"upgrade rolled back ({len(changed)} package(s)); pip check failed"
    if "playwright" in changed:
        run([str(repo / ".venv/bin/python"), "-m", "playwright", "install", "chromium"], repo, 900)
    return f"upgraded {len(changed)} package(s)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="recreate or install to fix drift")
    mode.add_argument("--upgrade", action="store_true",
                      help="sync, then upgrade requirements within their specifiers")
    parser.add_argument("projects", nargs="*", default=list(PROJECTS))
    args = parser.parse_args(argv)
    args.apply = args.apply or args.upgrade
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
            synced = False
            if findings and args.apply and findings != ["requirements.txt is missing"]:
                sync(repo, reference, base)
                findings = check(repo, reference)
                synced = not findings
            if args.upgrade and not findings:
                result = upgrade(repo)
                findings = check(repo, reference)
                if not findings:
                    status = "WARN" if "rolled back" in result else "OK"
                    failed = failed or status == "WARN"
                    print(f"Venv sync: {name}: {status} - Python {reference}; {result}")
                    continue
            elif synced:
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
