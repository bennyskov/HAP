"""Generate a read-only macOS software inventory and optional baseline comparison."""

from __future__ import annotations

import argparse
import html
import json
import os
import platform
import plistlib
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from xml.parsers.expat import ExpatError

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "www" / "mac-software-audit.html"
BASELINE = Path.home() / ".config" / "hap" / "macos-fresh-baseline.json"
NO_BASELINE = "No fresh-install baseline supplied; differences cannot be verified."


def command(args: list[str]) -> str:
    env = os.environ | {"HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_INSTALL_CLEANUP": "1",
                        "HOMEBREW_NO_ANALYTICS": "1"}
    result = subprocess.run(args, capture_output=True, text=True, timeout=60, env=env, check=False)
    if result.returncode:
        raise RuntimeError(f"{args[0]} exited with status {result.returncode}")
    return result.stdout


def directory_names(path: Path, suffix: str = "") -> list[str]:
    try:
        path.stat()
    except FileNotFoundError:
        return []
    return sorted(item.name for item in path.iterdir() if not item.name.startswith(".") and item.name.endswith(suffix))


def applications(root: Path) -> list[str]:
    try:
        root.stat()
    except FileNotFoundError:
        return []
    result: list[str] = []
    def failed(error: OSError) -> None:
        raise error
    for folder, dirs, files in os.walk(root, onerror=failed, followlinks=False):
        for name in dirs + files:
            if name.endswith(".app") and not name.startswith("."):
                app = Path(folder) / name
                relative = str(app.relative_to(root))
                if app.is_symlink() and app.resolve().is_relative_to("/System"):
                    continue
                result.append(relative)
        dirs[:] = [name for name in dirs if not name.startswith(".") and not name.endswith((".app", ".bundle"))]
    return sorted(result)


def collect() -> dict:
    if platform.system() != "Darwin":
        raise RuntimeError("The software audit requires macOS.")
    sources: dict[str, list[str]] = {}
    errors: dict[str, str] = {}
    brew = shutil.which("brew")
    if not brew:
        brew = next((str(path) for path in (Path("/opt/homebrew/bin/brew"), Path("/usr/local/bin/brew"))
                     if path.is_file()), None)
    probes = {
        "Applications": lambda: applications(Path("/Applications")),
        "User applications": lambda: applications(Path.home() / "Applications"),
        "Homebrew formulae": lambda: command([brew, "list", "--formula", "--versions"]).splitlines() if brew else [],
        "Homebrew casks": lambda: command([brew, "list", "--cask", "--versions"]).splitlines() if brew else [],
        "Installer receipts": lambda: command(["/usr/sbin/pkgutil", "--pkgs"]).splitlines(),
        "System launch agents": lambda: directory_names(Path("/Library/LaunchAgents"), ".plist"),
        "System launch daemons": lambda: directory_names(Path("/Library/LaunchDaemons"), ".plist"),
        "User launch agents": lambda: directory_names(Path.home() / "Library/LaunchAgents", ".plist"),
        "Local commands": lambda: directory_names(Path("/usr/local/bin")),
        "User local commands": lambda: directory_names(Path.home() / ".local/bin"),
    }
    for name, probe in probes.items():
        try:
            sources[name] = probe()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            errors[name] = str(error)
    try:
        build = command(["/usr/bin/sw_vers", "-buildVersion"]).strip()
        if not build:
            raise RuntimeError("macOS build was empty")
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        build = ""
        errors["macOS build"] = str(error)
    try:
        outdated = json.loads(command([brew, "outdated", "--json=v2"])) if brew else {"formulae": [], "casks": []}
        if not isinstance(outdated, dict) or not all(isinstance(outdated.get(key), list) for key in ("formulae", "casks")):
            raise ValueError("unexpected Homebrew outdated metadata")
        updates = []
        for kind in ("formulae", "casks"):
            for item in outdated[kind]:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                    raise ValueError("unexpected Homebrew outdated item")
                updates.append(f"{item['name']} ({kind[:-1]})")
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        updates = []
        errors["Homebrew updates"] = str(error)
    clues = []
    for folder in (Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons"), Path.home() / "Library/LaunchAgents"):
        try:
            try:
                paths = list(folder.iterdir())
            except FileNotFoundError:
                continue
            for path in paths:
                if path.suffix != ".plist":
                    continue
                try:
                    with path.open("rb") as stream:
                        info = plistlib.load(stream)
                    if not isinstance(info, dict):
                        raise ValueError("not a plist dictionary")
                    program = info.get("Program")
                    if not program and isinstance(info.get("ProgramArguments"), list) and info["ProgramArguments"]:
                        program = info["ProgramArguments"][0]
                    if isinstance(program, str) and program.startswith("/"):
                        try:
                            Path(program).stat()
                        except FileNotFoundError:
                            clues.append(f"{path.name}: configured absolute executable not found")
                except (OSError, ValueError, plistlib.InvalidFileException, ExpatError) as error:
                    errors[f"Launch item {path.name}"] = str(error)
        except OSError as error:
            errors[f"Launch items {folder}"] = str(error)
    return {"schema": 1, "build": build, "sources": sources, "errors": errors, "updates": updates, "clues": clues}


def load_baseline(path: Path, current: dict) -> tuple[dict | None, str]:
    try:
        baseline = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(baseline, dict) or baseline.get("schema") != 1
                or not isinstance(baseline.get("build"), str)
                or not isinstance(baseline.get("sources"), dict)
                or not isinstance(baseline.get("errors"), dict)
                or not all(isinstance(key, str) and isinstance(value, list)
                           and all(isinstance(item, str) for item in value)
                           for key, value in baseline["sources"].items())):
            raise ValueError("invalid baseline format")
        if not current["build"] or baseline["build"] != current["build"]:
            return None, "Baseline macOS build differs or is unknown; comparison is unavailable."
        return baseline, "Compared with the supplied same-build baseline; it must come from a fresh comparable Mac."
    except FileNotFoundError:
        return None, NO_BASELINE
    except (OSError, ValueError) as error:
        return None, f"Baseline unavailable: {error}"


def render(snapshot: dict, baseline: dict | None, baseline_note: str) -> str:
    esc = html.escape
    sections = []
    for name, items in snapshot["sources"].items():
        reference = baseline["sources"].get(name) if baseline and name not in baseline["errors"] else None
        # Homebrew versions change independently of whether a package was installed.
        key = (lambda item: item.split()[0]) if name.startswith("Homebrew ") else (lambda item: item)
        known = {key(item) for item in reference} if reference is not None else set()
        lines = []
        for item in items:
            label = "not in baseline" if reference is not None and key(item) not in known else (
                "in baseline" if reference is not None else "baseline unknown"
            )
            lines.append(f"<li>{esc(item)} <small>— {label}</small></li>")
        comparison = "comparison unavailable" if reference is None else f"{sum(key(item) not in known for item in items)} not in baseline"
        sections.append(f"<section><h2>{esc(name)} ({len(items)})</h2><p>{comparison}</p><ul>{''.join(lines)}</ul></section>")
    errors = "".join(f"<li>{esc(name)}: {esc(error)}</li>" for name, error in snapshot["errors"].items())
    updates = "".join(f"<li>{esc(item)}</li>" for item in snapshot["updates"])
    clues = "".join(f"<li>{esc(item)}</li>" for item in snapshot["clues"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Mac software audit</title><style>
body{{font:16px system-ui;max-width:70rem;margin:2rem auto;padding:0 1rem;background:#15181d;color:#e6e6e6}}
a{{color:#9bc7ff}} section{{background:#1e232b;padding:1rem;margin:1rem 0;border-radius:10px}}
li{{overflow-wrap:anywhere}} small{{color:#aab8c7}}
</style></head><body><h1>Mac software audit</h1>
<p>Generated {esc(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}; macOS build {esc(snapshot['build'] or 'unknown')}.</p>
<p><a href="status-report.html">Workspace status</a> · <a href="index.html">Home</a></p>
<p>{esc(baseline_note)}</p>
<p>This is a read-only inventory, not proof that software is obsolete or safe to remove.
An update, old receipt, or missing baseline match is a review clue, not a deletion recommendation.
Receipts may remain after removal; launch item names do not prove a service is active.
Apple system apps on the sealed system volume are not enumerated. The inventory covers only the named
locations and Homebrew; other package managers, users, app data, login items, and custom paths are not covered.
Review dependencies, usage and vendor support before making any changes. This report contains local software metadata;
keep it private and do not commit it.</p>
<section><h2>Homebrew updates available</h2><p>Updates do not establish obsolescence.</p><ul>{updates or '<li>None reported, or check unavailable; see errors below.</li>'}</ul></section>
<section><h2>Possible orphaned background items</h2><p>Configured executables not found; verify before taking action.</p><ul>{clues or '<li>No missing absolute executable found in the scanned launch items.</li>'}</ul></section>
<section><h2>Incomplete checks</h2><ul>{errors or '<li>None reported.</li>'}</ul></section>
{''.join(sections)}</body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--snapshot", type=Path, help="Write an inventory snapshot instead of an HTML report")
    args = parser.parse_args()
    try:
        snapshot = collect()
        if args.snapshot:
            if snapshot["errors"]:
                raise RuntimeError("Incomplete inventory; refusing to write a baseline snapshot.")
            descriptor = os.open(args.snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(json.dumps(snapshot, indent=2) + "\n")
            print(f"Snapshot written to {args.snapshot}")
            return 0
        baseline, note = load_baseline(args.baseline, snapshot)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=".mac-software-audit-", dir=args.output.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(render(snapshot, baseline, note))
            os.replace(temporary, args.output)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        print(f"Mac software audit written to {args.output}")
        if snapshot["errors"] or (baseline is None and note != NO_BASELINE):
            print("Software audit incomplete; see report.")
            return 1
        return 0
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Software audit failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
