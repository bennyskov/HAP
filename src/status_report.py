"""Generate a self-contained HTML status dashboard for the HAP workspace.

Collects read-only, non-destructive status for the local OS, disk usage,
Homebrew, macOS applications, Python/venv, Hermes, and the HAP/BUD/STRM git
repos, then renders everything into a single HTML file with no external assets.
The application audit downloads the public Homebrew catalog without sending
the local app inventory.

Usage:
    python3 src/status_report.py [--output PATH]

Default output: www/status-report.html (generated, never commit it).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from xml.parsers.expat import ExpatError

import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = REPO_ROOT.parent
TRACKED_REPOS = ["HAP", "BUD", "STRM"]
DEFAULT_OUTPUT = REPO_ROOT / "www" / "status-report.html"
DISK_WARN_PCT = 90
DISK_ERROR_PCT = 95
APPLICATIONS_DIR = Path("/Applications")
CASK_CATALOG_URL = "https://formulae.brew.sh/api/cask.json"

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_ERROR = "error"


@dataclass
class Row:
    """One line in a card; status/reason mark the row that caused a WARN/ERROR."""

    label: str
    value: str
    status: str = "ok"
    reason: str = ""


@dataclass
class Section:
    """One card in the dashboard."""

    title: str
    status: str
    rows: list[Row] = field(default_factory=list)
    note: str | None = None

    def add(self, label: str, value: str, status: str = "ok", reason: str = "") -> None:
        self.rows.append(Row(label, value, status, reason))
        self.status = worst(self.status, status)


def run(cmd: list[str], timeout: int = 20, env: dict | None = None) -> subprocess.CompletedProcess | None:
    """Run a read-only command and return the result, or None if it fails."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return None


def brew_env() -> dict:
    """Environment for brew commands that forbids its own auto-update network call,
    keeping status checks strictly read-only."""
    env = os.environ.copy()
    env["HOMEBREW_NO_AUTO_UPDATE"] = "1"
    return env


def worst(*statuses: str) -> str:
    """Combine section statuses, escalating to the worst one found."""
    order = {STATUS_OK: 0, STATUS_WARN: 1, STATUS_ERROR: 2}
    return max(statuses, key=lambda s: order.get(s, 2)) if statuses else STATUS_OK


# ----------------------------------------------------------------------------
# OS status
# ----------------------------------------------------------------------------
def get_os_section() -> Section:
    section = Section("OS Status", STATUS_OK)
    section.add("Hostname", socket.gethostname())
    section.add("System", f"{platform.system()} {platform.release()}")
    section.add("Machine", platform.machine())
    if platform.system() == "Darwin":
        sw_vers = run(["sw_vers", "-productVersion"])
        if sw_vers and sw_vers.returncode == 0:
            section.add("macOS version", sw_vers.stdout.strip())

    uptime = datetime.now() - datetime.fromtimestamp(psutil.boot_time())
    section.add("Uptime", str(timedelta(seconds=int(uptime.total_seconds()))))

    cpu_count = psutil.cpu_count(logical=True) or 1
    try:
        load1, load5, load15 = os.getloadavg()
        load_limit = cpu_count * 2
        busy = load1 >= load_limit
        section.add(
            "Load average (1/5/15m)",
            f"{load1:.2f} / {load5:.2f} / {load15:.2f}",
            STATUS_WARN if busy else STATUS_OK,
            f"1-min load ≥ {load_limit} (2 × {cpu_count} CPUs)" if busy else "",
        )
    except (AttributeError, OSError):
        pass

    mem = psutil.virtual_memory()
    high_mem = mem.percent >= 90
    section.add(
        "Memory used",
        f"{mem.percent:.0f}% of {mem.total / 1e9:.1f} GB",
        STATUS_WARN if high_mem else STATUS_OK,
        "memory use ≥ 90%" if high_mem else "",
    )
    return section


# ----------------------------------------------------------------------------
# Disk status
# ----------------------------------------------------------------------------
def _is_noise_mount(mountpoint: str, fstype: str) -> bool:
    """Filter out macOS system-volume splits and sandboxed container mounts
    that duplicate or distort the real, user-relevant disk usage."""
    if fstype in {"autofs", "devfs", "nullfs"}:
        return True
    if mountpoint.startswith("/private/var/folders"):
        return True
    if mountpoint == "/Volumes/Recovery":
        return True
    if mountpoint.startswith("/System/Volumes/") and mountpoint != "/System/Volumes/Data":
        return True
    return False


def get_disk_section() -> Section:
    section = Section("Disk Status", STATUS_OK)
    try:
        partitions = psutil.disk_partitions(all=False)
    except OSError:
        section.status = STATUS_ERROR
        section.note = "Unable to read disk partitions."
        return section

    candidates = [p for p in partitions if not _is_noise_mount(p.mountpoint, p.fstype)]
    # On macOS, "/" is the read-only sealed system volume and "/System/Volumes/Data"
    # is the writable volume that actually holds user data; prefer Data when both exist.
    if any(p.mountpoint == "/System/Volumes/Data" for p in candidates):
        candidates = [p for p in candidates if p.mountpoint != "/"]

    for part in candidates:
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            continue
        percent = usage.percent
        if percent >= DISK_ERROR_PCT:
            part_status, reason = STATUS_ERROR, f"≥ {DISK_ERROR_PCT}% full"
        elif percent >= DISK_WARN_PCT:
            part_status, reason = STATUS_WARN, f"≥ {DISK_WARN_PCT}% full"
        else:
            part_status, reason = STATUS_OK, ""
        label = "Macintosh HD (Data)" if part.mountpoint == "/System/Volumes/Data" else part.mountpoint
        section.add(
            f"{label} ({part.fstype})",
            f"{percent:.1f}% used — {usage.free / 1e9:.1f} GB free of {usage.total / 1e9:.1f} GB",
            part_status,
            reason,
        )

    if not section.rows:
        section.status = STATUS_WARN
        section.note = "No readable partitions found."
    return section


# ----------------------------------------------------------------------------
# Homebrew status
# ----------------------------------------------------------------------------
def get_brew_section(
    maintenance_status: str | None = None, maintenance_summary: str | None = None
) -> Section:
    section = Section("Homebrew", STATUS_OK)

    def add_maintenance_result() -> None:
        if maintenance_status is not None and maintenance_summary is not None:
            status = {
                "OK": STATUS_OK,
                "WARN": STATUS_WARN,
                "ERROR": STATUS_ERROR,
            }[maintenance_status]
            section.add("Pre-backup maintenance", maintenance_summary, status)

    if not shutil.which("brew"):
        section.status = STATUS_ERROR
        section.note = "brew not found on PATH."
        add_maintenance_result()
        return section

    env = brew_env()
    version = run(["brew", "--version"], env=env)
    if version and version.returncode == 0:
        section.add("Version", version.stdout.splitlines()[0].strip())

    formulae = run(["brew", "list", "--formula"], env=env)
    casks = run(["brew", "list", "--cask"], env=env)
    if formulae and formulae.returncode == 0:
        section.add("Installed formulae", str(len(formulae.stdout.split())))
    if casks and casks.returncode == 0:
        section.add("Installed casks", str(len(casks.stdout.split())))

    outdated = run(["brew", "outdated", "--quiet"], timeout=60, env=env)
    if outdated and outdated.returncode == 0:
        pending = [line.strip() for line in outdated.stdout.splitlines() if line.strip()]
        if pending:
            section.add("Outdated packages", f"{len(pending)} — {', '.join(pending)}",
                        STATUS_WARN, "upgrades available")
        else:
            section.add("Outdated packages", "0 — up to date")
    else:
        section.add("Outdated packages", "check failed", STATUS_WARN, "brew outdated failed")
    add_maintenance_result()
    return section


# ----------------------------------------------------------------------------
# Applications and Homebrew cask coverage
# ----------------------------------------------------------------------------
def _valid_cask_metadata(cask: object) -> bool:
    if not isinstance(cask, dict) or not isinstance(cask.get("token"), str):
        return False
    names = cask.get("name", [])
    artifacts = cask.get("artifacts")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return False
    if not isinstance(artifacts, list):
        return False
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            return False
        if "app" in artifact:
            app = artifact["app"]
            if not isinstance(app, list) or not app or not isinstance(app[0], str):
                return False
            if "target" in artifact and not isinstance(artifact["target"], str):
                return False
    return True


def _read_casks(section: Section, cmd: list[str], label: str, *, installed: bool = False) -> list[dict] | None:
    status = STATUS_ERROR if installed else STATUS_WARN
    result = run(cmd, timeout=30, env=brew_env())
    if result is None or result.returncode != 0:
        reason = "command unavailable or timed out" if result is None else f"exit status {result.returncode}"
        section.add(label, "Unavailable", status, reason)
        return None

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        data = None
    if installed:
        data = data.get("casks") if isinstance(data, dict) else None
    if not isinstance(data, list) or not all(map(_valid_cask_metadata, data)) or (not installed and not data):
        section.add(label, "Unavailable", status, "unexpected Homebrew metadata")
        return None
    return data


def _catalog_matches(casks: list[dict]) -> dict[str, set[tuple[str, bool]]]:
    matches: dict[str, set[tuple[str, bool]]] = defaultdict(set)
    # These vendor installers do not declare their installed bundle names.
    vendor_targets = {
        "logi-options+": "logioptionsplus",
        "logitech-g-hub": "lghub",
        "realvnc-connect": "realvnc server",
    }
    for cask in casks:
        if cask.get("disabled"):
            continue
        token = cask["token"]
        for artifact in cask["artifacts"]:
            if artifact.get("app"):
                name = artifact.get("target") or artifact["app"][0]
                matches[Path(name).stem.casefold()].add((token, False))
            elif "pkg" in artifact or "installer" in artifact:
                for name in [*cask.get("name", []), vendor_targets.get(token, token)]:
                    matches[name.casefold()].add((token, True))
    return matches


def _app_paths(root: Path, section: Section) -> list[Path]:
    def report_error(error: OSError) -> None:
        section.add("Application inventory", "Scan incomplete", STATUS_ERROR, str(error))

    apps = []
    for directory, folders, files in os.walk(root, onerror=report_error):
        apps.extend(Path(directory, name) for name in folders + files if name.endswith(".app")
                    and not name.startswith("."))
        folders[:] = [name for name in folders if not name.startswith(".") and not name.endswith(".app")]
    return sorted(apps, key=lambda app: str(app).casefold())


def _numeric_version(version: str) -> str:
    return re.sub(r"(?:\.0)+$", "", version) if re.fullmatch(r"\d+(?:\.\d+)*", version) else ""


def get_applications_section() -> Section:
    section = Section("macOS Applications", STATUS_OK)
    if platform.system() != "Darwin":
        section.note = "Application audit applies only to macOS."
        return section

    installed = _read_casks(section, ["brew", "info", "--json=v2", "--cask", "--installed"],
                            "Installed casks", installed=True)
    catalog = _read_casks(section, ["curl", "--fail", "--silent", "--show-error", "--compressed",
                                   CASK_CATALOG_URL], "Public cask catalog")
    candidates = _catalog_matches(catalog or [])
    installed_tokens = {cask["token"] for cask in installed or []}
    targets = {}
    for cask in installed or []:
        for artifact in cask["artifacts"]:
            if "app" not in artifact:
                continue
            target = artifact.get("target")
            if not isinstance(target, str) or not Path(target).is_absolute():
                section.add(cask["token"], "Cask target unknown", STATUS_ERROR, "invalid Homebrew app target")
            elif Path(target).is_relative_to(APPLICATIONS_DIR):
                targets[Path(target)] = cask

    apps = _app_paths(APPLICATIONS_DIR, section)
    section.add("App bundles found", str(len(apps)))
    vendor_helpers = (
        "com.logi.ghub.installer", "com.logi.optionsplus.driverhost",
        "com.logi.pluginservice", "com.realvnc.vncserver_uninstaller",
    )
    unmanaged_matches = 0
    for app in apps:
        label = str(app.relative_to(APPLICATIONS_DIR))
        try:
            wrapped = (app / "WrappedBundle").is_dir()
            bundle = app / ("WrappedBundle" if wrapped else "Contents")
            with (bundle / "Info.plist").open("rb") as stream:
                info = plistlib.load(stream)
            if not isinstance(info, dict):
                raise ValueError("expected an app metadata dictionary")
            app_store = (bundle / "_MASReceipt" / "receipt").is_file() or (
                wrapped and (app / "Wrapper" / "iTunesMetadata.plist").is_file()
            )
            system_app = app.is_symlink() and app.resolve().is_relative_to("/System")
        except (OSError, ValueError, RuntimeError, plistlib.InvalidFileException, ExpatError) as error:
            section.add(label, "Bundle unreadable", STATUS_ERROR, str(error))
            continue

        cask = targets.get(app)
        matching = candidates.get(app.stem.casefold(), set())
        candidate_text = ", ".join(
            f"{token} (vendor installer)" if via_installer else token
            for token, via_installer in sorted(matching)
        )
        if cask:
            token = cask["token"]
            expected = str(cask.get("installed", "")).split(",")[0]
            actual = str(info.get("CFBundleShortVersionString", ""))
            expected_number, actual_number = _numeric_version(expected), _numeric_version(actual)
            versions = f" — cask {expected or 'unknown'}, app {actual or 'unknown'}"
            if app_store:
                section.add(label, f"{token}{versions}", STATUS_WARN, "App Store edition at the cask target")
            elif expected_number and actual_number and expected_number != actual_number:
                section.add(label, f"{token}{versions}", STATUS_WARN, "bundle version differs from cask registration")
            else:
                section.add(label, f"Installed cask: {token}{versions}")
        elif app_store:
            section.add(label, "App Store" + (f"; cask alternative: {candidate_text}" if matching else ""))
        elif system_app:
            section.add(label, "Apple system app")
        elif info.get("CFBundleIdentifier") in vendor_helpers:
            section.add(label, "Vendor helper or uninstaller; not a separate cask")
        elif matching:
            installers = sorted(token for token, via_installer in matching if via_installer and token in installed_tokens)
            if installers:
                section.add(label, f"Vendor installer cask registered: {', '.join(installers)}; bundle not tracked")
            elif installed is None:
                section.add(label, f"Cask available: {candidate_text}; registration not verified")
            else:
                unmanaged_matches += 1
                section.add(label, f"Cask available: {candidate_text}")
        else:
            section.add(label, "No public cask match" if catalog is not None else "Cask availability unknown")

    for app in sorted(targets.keys() - set(apps)):
        section.add(str(app.relative_to(APPLICATIONS_DIR)), targets[app]["token"], STATUS_ERROR,
                    "registered cask target is missing")
    if unmanaged_matches:
        section.add("Cask coverage", f"{unmanaged_matches} app bundle(s) have a cask but aren't managed",
                    STATUS_WARN, "see app rows for candidates")
    return section


# ----------------------------------------------------------------------------
# Python / venv status
# ----------------------------------------------------------------------------
def get_python_section() -> Section:
    section = Section("Python / venv", STATUS_OK)
    section.add("Interpreter", sys.version.split()[0])
    section.add("Executable", sys.executable)
    for repo in TRACKED_REPOS:
        if (PROJECTS_DIR / repo / ".venv").is_dir():
            section.add(f"{repo} .venv", "present")
        else:
            section.add(f"{repo} .venv", "missing", STATUS_WARN, "no .venv in project")
    return section


# ----------------------------------------------------------------------------
# Hermes status
# ----------------------------------------------------------------------------
def get_hermes_section() -> Section:
    section = Section("Hermes", STATUS_OK)
    if not shutil.which("hermes"):
        section.status = STATUS_ERROR
        section.note = "hermes command not found on PATH."
        return section

    version = run(["hermes", "--version"])
    if version and version.returncode == 0:
        first_line = version.stdout.splitlines()[0].strip() if version.stdout else "unknown"
        section.add("Version", first_line)
        if "up to date" in version.stdout.lower():
            section.add("Update status", "up to date")
        else:
            section.add("Update status", "update available", STATUS_WARN, "newer Hermes available")
    else:
        section.add("Version", "unavailable", STATUS_WARN, "hermes --version failed")

    hstatus = run(["hermes", "status"])
    if hstatus and hstatus.returncode == 0:
        lines = hstatus.stdout.splitlines()
        for label, key in (("Model", "Model:"), ("Provider", "Provider:"), ("Gateway", "Gateway:"), ("Jobs", "Jobs:")):
            value = next((line.split(key, 1)[1].strip() for line in lines if key in line), None)
            if value is None:
                if label == "Gateway":
                    section.add("Gateway", "not reported", STATUS_WARN, "gateway state missing")
                continue
            if label == "Gateway" and "running" not in value.lower():
                section.add(label, value, STATUS_WARN, "gateway not running")
            else:
                section.add(label, value)
    else:
        section.add("Gateway", "status check failed", STATUS_WARN, "hermes status failed")
    return section


# ----------------------------------------------------------------------------
# Git repo status (HAP / BUD / STRM)
# ----------------------------------------------------------------------------
def get_git_section(output_path: Path = DEFAULT_OUTPUT) -> Section:
    section = Section("Git Repos", STATUS_OK)
    for repo in TRACKED_REPOS:
        repo_path = PROJECTS_DIR / repo
        if not repo_path.is_dir():
            section.add(repo, "directory not found", STATUS_WARN, "repo folder missing")
            continue
        command = ["git", "-C", str(repo_path), "status", "--short", "--branch"]
        try:
            relative_output = output_path.resolve().relative_to(repo_path.resolve())
        except ValueError:
            pass
        else:
            command.extend(["--", ".", f":(exclude,literal){relative_output.as_posix()}"])
        result = run(command)
        if not result or result.returncode != 0:
            section.add(repo, "not a git repo / status failed", STATUS_WARN, "git status failed")
            continue
        lines = result.stdout.splitlines()
        branch_line = lines[0] if lines else ""
        dirty_count = len(lines) - 1 if lines else 0
        details = branch_line.replace("## ", "")
        reasons = []
        if dirty_count:
            details += f" — {dirty_count} changed file(s)"
            reasons.append("uncommitted changes")
        if "ahead" in branch_line or "behind" in branch_line:
            reasons.append("not in sync with remote")
        if "..." not in branch_line:
            details += " (no remote tracking)"
        section.add(repo, details or "clean", STATUS_WARN if reasons else STATUS_OK, ", ".join(reasons))
    return section


# ----------------------------------------------------------------------------
# HTML rendering
# ----------------------------------------------------------------------------
STATUS_LABEL = {STATUS_OK: "OK", STATUS_WARN: "WARN", STATUS_ERROR: "ERROR"}
STATUS_ICON = {STATUS_WARN: "⚠", STATUS_ERROR: "✖"}

CSS = """
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #15181d; color: #e6e6e6; margin: 0; padding: 2rem; }
h1 { font-size: 1.4rem; margin-bottom: 0.2rem; }
.meta { color: #9aa4b2; margin-bottom: 1rem; font-size: 0.9rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 1rem; }
.card { background: #1e232b; border-radius: 10px; padding: 1rem 1.25rem; border-left: 5px solid #555; }
.card.ok { border-left-color: #3fb950; }
.card.warn { border-left-color: #d29922; }
.card.error { border-left-color: #f85149; }
.card h2 { margin: 0 0 0.6rem 0; font-size: 1.05rem; display: flex; justify-content: space-between; align-items: center; }
.badge { font-size: 0.7rem; font-weight: 700; padding: 0.15rem 0.5rem; border-radius: 999px; letter-spacing: 0.05em; white-space: nowrap; }
.badge.ok { background: rgba(63,185,80,0.15); color: #3fb950; }
.badge.warn { background: rgba(210,153,34,0.15); color: #d29922; }
.badge.error { background: rgba(248,81,73,0.15); color: #f85149; }
table { width: 100%; border-collapse: collapse; font-size: 0.85rem; table-layout: fixed; }
td { padding: 0.25rem 0.4rem; vertical-align: top; overflow-wrap: anywhere; }
td.label { color: #9aa4b2; width: 40%; }
tr.warn td { background: rgba(210,153,34,0.12); }
tr.error td { background: rgba(248,81,73,0.15); }
tr.warn td.label, tr.error td.label { font-weight: 600; }
tr.warn td.label { color: #d29922; box-shadow: inset 3px 0 0 #d29922; }
tr.error td.label { color: #f85149; box-shadow: inset 3px 0 0 #f85149; }
.reason { display: block; font-size: 0.75rem; margin-top: 0.15rem; }
tr.warn .reason { color: #d29922; }
tr.error .reason { color: #f85149; }
.note { color: #9aa4b2; font-size: 0.85rem; font-style: italic; }
.summary { background: #1e232b; border-radius: 10px; padding: 0.75rem 1.25rem; margin-bottom: 1.25rem; font-size: 0.9rem; }
.summary h2 { font-size: 0.95rem; margin: 0 0 0.4rem 0; }
.summary ul { margin: 0; padding-left: 1.2rem; }
.summary li { margin: 0.2rem 0; }
.summary li.warn { color: #d29922; }
.summary li.error { color: #f85149; }
.summary .ok { color: #3fb950; }
"""


def render_row(row: Row) -> str:
    icon = STATUS_ICON.get(row.status, "")
    label = f"{icon} {row.label}" if icon else row.label
    reason = (
        f"<span class='reason'>{STATUS_LABEL[row.status]}: {html.escape(row.reason)}</span>"
        if row.status != STATUS_OK and row.reason else ""
    )
    return (
        f"<tr class='{row.status}'><td class='label'>{html.escape(label)}</td>"
        f"<td>{html.escape(row.value)}{reason}</td></tr>"
    )


def render_card(section: Section) -> str:
    rows_html = "".join(render_row(r) for r in section.rows)
    note_html = f"<p class='note'>{html.escape(section.note)}</p>" if section.note else ""
    badge = STATUS_LABEL[section.status]
    return f"""
    <div class="card {section.status}">
      <h2>{html.escape(section.title)} <span class="badge {section.status}">{badge}</span></h2>
      <table>{rows_html}</table>
      {note_html}
    </div>"""


def problems(sections: list[Section]) -> list[tuple[str, str]]:
    """List (status, message) for every row or card that is not OK, worst first."""
    found = []
    for s in sections:
        for r in s.rows:
            if r.status != STATUS_OK:
                reason = f" ({r.reason})" if r.reason else ""
                found.append((r.status, f"{s.title} → {r.label}: {r.value}{reason}"))
        if s.note and s.status != STATUS_OK:
            found.append((s.status, f"{s.title}: {s.note}"))
    return sorted(found, key=lambda p: 0 if p[0] == STATUS_ERROR else 1)


def render_summary(sections: list[Section]) -> str:
    items = problems(sections)
    if not items:
        return "<div class='summary'><span class='ok'>✔ All checks OK</span></div>"
    lis = "".join(
        f"<li class='{status}'>{STATUS_ICON[status]} <strong>{STATUS_LABEL[status]}</strong> "
        f"{html.escape(msg)}</li>"
        for status, msg in items
    )
    return f"<div class='summary'><h2>What is causing WARN / ERROR</h2><ul>{lis}</ul></div>"


def render_html(
    sections: list[Section], *, title: str = "HAP Status Report", heading: str = "HAP Workspace Status",
    software_audit_link: bool = False,
) -> str:
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cards = "".join(render_card(s) for s in sections)
    overall = worst(*(s.status for s in sections))
    navigation = ('<p><a href="mac-software-audit.html">Mac software audit</a> · '
                  '<a href="index.html">Status home</a></p>') if software_audit_link else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>{CSS}</style>
</head>
<body>
<h1>{html.escape(heading)}</h1>
{navigation}
<p class="meta">Generated {generated} on {socket.gethostname()} &middot; overall: <strong>{STATUS_LABEL[overall]}</strong></p>
{render_summary(sections)}
<div class="grid">{cards}</div>
</body>
</html>"""


def build_sections(
    output_path: Path = DEFAULT_OUTPUT, *, maintenance_status: str | None = None,
    maintenance_summary: str | None = None,
) -> list[Section]:
    return [
        get_os_section(),
        get_disk_section(),
        get_brew_section(maintenance_status, maintenance_summary),
        get_applications_section(),
        get_python_section(),
        get_hermes_section(),
        get_git_section(output_path),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="HTML output path")
    parser.add_argument("--homebrew-maintenance-status", choices=("OK", "WARN", "ERROR"))
    parser.add_argument("--homebrew-maintenance-summary", help="Short result from the pre-backup Homebrew pass")
    args = parser.parse_args()
    if (args.homebrew_maintenance_status is None) != (args.homebrew_maintenance_summary is None):
        parser.error("Homebrew maintenance status and summary must be provided together")
    if args.homebrew_maintenance_summary is not None and len(args.homebrew_maintenance_summary) > 240:
        parser.error("Homebrew maintenance summary must be at most 240 characters")

    sections = build_sections(
        args.output, maintenance_status=args.homebrew_maintenance_status,
        maintenance_summary=args.homebrew_maintenance_summary,
    )
    output_html = render_html(sections, software_audit_link=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(output_html, encoding="utf-8")
    print(f"Status report written to {args.output}")

    overall = worst(*(s.status for s in sections))
    for section in sections:
        print(f"  [{STATUS_LABEL[section.status]:>5}] {section.title}")
        for row in section.rows:
            if row.status != STATUS_OK:
                reason = f" ({row.reason})" if row.reason else ""
                print(f"          -> {row.label}: {row.value}{reason}")
    return 0 if overall != STATUS_ERROR else 1


if __name__ == "__main__":
    raise SystemExit(main())
