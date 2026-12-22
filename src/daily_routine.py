"""Run the HAP daily tier without an agent: python -B -m src.daily_routine."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from src import daily_backup, mac_software_audit, status_report, venv_sync

ROOT = status_report.REPO_ROOT
DASHBOARDS = {
    path.relative_to(ROOT).as_posix()
    for path in (status_report.DEFAULT_OUTPUT, daily_backup.DEFAULT_OUTPUT, mac_software_audit.OUTPUT)
}
APPROVAL_KEY = "hap.dailyApproved"


def command(args: list[str], cwd: Path = ROOT, *, data: str | None = None,
            timeout: float = 20, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = (os.environ if env is None else env) | {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    return subprocess.run(
        args, cwd=cwd, env=env, input=data, stdin=subprocess.DEVNULL if data is None else None,
        capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=timeout,
    )


def git(repo: Path, *args: str, timeout: int = 20) -> str:
    return command(["git", *args], repo, timeout=timeout).stdout.rstrip("\n")


def git_status(repo: Path) -> tuple[str, list[str], list[str]]:
    if Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo.resolve():
        raise ValueError("not a separate project repository")
    branch, *entries = git(
        repo, "status", "--porcelain=v1", "--branch", "-z", "--no-renames", "--untracked-files=all"
    ).split("\0")
    changes, reports = [], []
    for entry in filter(None, entries):
        (reports if repo == ROOT and entry[3:] in DASHBOARDS else changes).append(entry)
    return branch.removeprefix("## "), changes, reports


def sync_git(repo: Path, phase: str) -> str:
    label = f"{phase} Git sync: {repo.name}"
    operation = "preflight"
    try:
        _, changes, reports = git_status(repo)
        branch = git(repo, "symbolic-ref", "--short", "HEAD")
        upstream = git(repo, "rev-parse", "--symbolic-full-name", "@{upstream}")
        target = git(repo, "config", "--get", f"branch.{branch}.merge")
        expected_url = f"https://github.com/bennyskov/{repo.name}"
        allowed = {expected_url, f"{expected_url}.git"}
        if (
            git(repo, "config", "--get", f"branch.{branch}.remote") != "origin"
            or not target.startswith("refs/heads/")
            or upstream != f"refs/remotes/origin/{target.removeprefix('refs/heads/')}"
            or git(repo, "remote", "get-url", "origin") not in allowed
            or git(repo, "remote", "get-url", "--push", "--all", "origin") not in allowed
        ):
            raise ValueError("upstream or push destination is not the expected project remote")
        operation = "fetch"
        fetch = ("fetch", "--no-recurse-submodules", "--no-tags", "origin", f"{target}:{upstream}")
        git(repo, *fetch, timeout=45)
        base = git(repo, "rev-parse", upstream)
        head = git(repo, "rev-parse", "HEAD")
        behind, ahead = map(int, git(repo, "rev-list", "--left-right", "--count", f"{base}...{head}").split())
        if behind:
            raise ValueError(f"behind by {behind}, ahead by {ahead}; no history changed")
        if not changes and not ahead and not any(entry[0] not in " ?" for entry in reports):
            print(f"{label}: OK - up to date; no commit or push needed")
            return "OK"

        operation = "review gate"
        if any(entry[0] not in " ?" for entry in reports) or (
            repo == ROOT and ahead and git(
                repo, "log", "--full-history", "-m", "--format=%H", f"{base}..{head}", "--", *sorted(DASHBOARDS)
            )
        ):
            raise ValueError("generated dashboard staged or present in outgoing history")
        if any(entry[:2] not in {"A ", "D ", "M "} for entry in changes):
            raise ValueError(f"unstaged, untracked, or unsupported changes need review (ahead by {ahead})")
        tree = git(repo, "write-tree")
        try:
            approved = git(repo, "config", "--local", "--get", APPROVAL_KEY)
        except subprocess.CalledProcessError as error:
            if error.returncode != 1:
                raise
            approved = ""
        if approved != f"{head}:{tree}":
            raise ValueError(f"staged changes or pending commits need explicit review (ahead by {ahead})")

        if changes:
            operation = "commit"
            if git(repo, "rev-parse", "HEAD") != head or git(repo, "write-tree") != tree:
                raise ValueError("reviewed HEAD or index changed before commit")
            git(
                repo, "commit", "-m", "hap-daily-routine: update project files",
                "-m", "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>",
                timeout=45,
            )
            new_head, *parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()
            if parents != [head] or git(repo, "rev-parse", f"{new_head}^{{tree}}") != tree:
                raise ValueError("commit differs from the reviewed snapshot; nothing pushed")
            head = new_head
            print(f"{label}: committed {head[:12]}")

        operation = "push"
        git(repo, "push", "--no-follow-tags", "--recurse-submodules=no", "origin", f"{head}:{target}", timeout=60)
        operation = "post-push verification"
        git(repo, *fetch, timeout=45)
        _, remaining, generated = git_status(repo)
        if (
            git(repo, "rev-parse", upstream) != head or git(repo, "rev-parse", "HEAD") != head
            or remaining or any(entry[0] not in " ?" for entry in generated)
        ):
            raise ValueError("push returned success but the repo is no longer clean and aligned")
    except ValueError as error:
        print(f"{label}: BLOCKED at {operation} - {error}")
        return "BLOCKED"
    except (OSError, subprocess.SubprocessError) as error:
        print(f"{label}: BLOCKED at {operation} - {command_failure(error)}")
        return "BLOCKED"
    print(f"{label}: OK - pushed and verified {head[:12]}")
    return "OK"


def command_failure(error: OSError | subprocess.SubprocessError) -> str:
    if isinstance(error, subprocess.TimeoutExpired):
        return f"timed out after {error.timeout:g}s"
    if isinstance(error, subprocess.CalledProcessError):
        return f"command exited {error.returncode}"
    return type(error).__name__


def sweep_git(projects: list[Path]) -> None:
    for repo in projects:
        try:
            branch, changes, reports = git_status(repo)
        except (ValueError, OSError, subprocess.SubprocessError):
            print(f"Git status: {repo.name}: WARN - unable to read project status")
            continue
        untracked = sum(entry.startswith("??") for entry in changes)
        print(f"Git status: {repo.name}: {branch}; {len(changes) - untracked} changed, {untracked} untracked")
        for entry in reports:
            print(f"  Generated dashboard: {entry[3:]} ({entry[:2]})")


def run_step(label: str, args: list[str], *, data: str | None = None, timeout: int = 90,
             reports: bool = False, summary_prefixes: tuple[str, ...] = (),
             redacted_prefixes: tuple[str, ...] = (),
             env: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    failure = ""
    try:
        output = command(args, data=data, timeout=timeout, env=env).stdout
    except subprocess.CalledProcessError as error:
        output = error.stdout or ""
        failure = command_failure(error)
        if label == "Daily report email" and error.stderr:
            # The mail helper already emits a redacted diagnostic.
            detail = next((line for line in error.stderr.splitlines()
                           if line.startswith("Daily report email not confirmed: ")), "")
            if detail:
                failure = detail
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"{label}: ERROR - {command_failure(error)}")
        return "ERROR", {}

    sections = {section: status for status, section in re.findall(
        r"(?m)^ *\[\s*(OK|WARN|ERROR)\] ([^\r\n]+)$", output
    )} if reports else {}
    if reports and not sections and not failure:
        failure = "command did not emit a section summary"
    status = "ERROR" if failure or "ERROR" in sections.values() else "WARN" if "WARN" in sections.values() else "OK"
    print(f"{label}: {status}" + (f" - {failure}" if failure else ""))
    for section, result in sections.items():
        print(f"  {section}: {result}")
    for line in output.splitlines():
        if line.startswith(summary_prefixes):
            print(f"  {line.strip()}")
        elif line.startswith(redacted_prefixes):
            print(f"  {redact_paths(line.strip())}")
    return status, sections


def redact_paths(text: str) -> str:
    """Keep an error's reason but replace quoted strings and absolute paths with <path>."""
    return re.sub(r"'[^']*'|\"[^\"]*\"|(?<![\w<])/\S+", "<path>", text)


def maintain_homebrew() -> tuple[str, str]:
    env = status_report.brew_env()
    env.update(HOMEBREW_NO_SUDO="1", NONINTERACTIVE="1")
    deadline = time.monotonic() + 240

    def remaining() -> float:
        return max(0, deadline - time.monotonic())

    try:
        installed = json.loads(command(
            ["brew", "info", "--installed", "--json=v2"], env=env, timeout=min(45, remaining())
        ).stdout)
        outdated = json.loads(command(
            ["brew", "outdated", "--json=v2"], env=env, timeout=min(45, remaining())
        ).stdout)
        upgrades = []
        deferred = 0
        for kind, option, tap, name_field, full_field in (
            ("formulae", "--formula", "homebrew/core", "name", "full_name"),
            ("casks", "--cask", "homebrew/cask", "token", "full_token"),
        ):
            by_name = {}
            for item in installed[kind]:
                for name in {item[name_field], item[full_field]}:
                    by_name.setdefault(name, []).append(item)
            targets = []
            for item in outdated[kind]:
                name = item["name"]
                matches = by_name.get(name, [])
                if len(matches) != 1 or matches[0]["tap"] != tap or item["pinned"]:
                    deferred += 1
                    continue
                token = matches[0][name_field]
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9@+_.-]*", token):
                    raise ValueError("invalid package token")
                targets.append(f"{tap}/{token}")
            if targets:
                upgrades.append((option, targets))
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Homebrew maintenance: ERROR - inventory {command_failure(error)}")
        return "ERROR", "Homebrew package inventory failed."
    except (ValueError, KeyError, TypeError):
        print("Homebrew maintenance: ERROR - unexpected package inventory")
        return "ERROR", "Homebrew package inventory was invalid."

    failed = False
    upgraded = 0
    for option, targets in upgrades:
        timeout = int(remaining())
        if timeout <= 0:
            print(f"Homebrew maintenance: ERROR - time budget expired before {option} upgrades")
            failed = True
            break
        status, _ = run_step(
            f"Homebrew {option.removeprefix('--')} upgrades",
            ["brew", "upgrade", option, *targets], timeout=timeout, env=env,
        )
        failed |= status == "ERROR"
        if status != "ERROR":
            upgraded += len(targets)
    result = "ERROR" if failed else "WARN" if deferred else "OK"
    summary = f"Upgraded {upgraded} package(s); {deferred} pinned, nonofficial, or unidentified update(s) deferred."
    if not upgrades and not deferred:
        summary = "No eligible outdated packages were found."
    print(f"Homebrew maintenance: {result} - {summary}")
    return result, summary


def check_standard(projects: list[Path]) -> str:
    status, _ = run_step("Architecture references", [sys.executable, "-B", "src/architecture_refs.py"])
    findings = []
    if (ROOT / ".github/prompts").exists():
        findings.append("retired prompts directory is present")
    if not (ROOT / ".github/copilot-instructions.md").is_file():
        findings.append("baseline instructions are missing")
    for finding in findings:
        print(f"Standard check: {ROOT.name}: WARN - {finding}")
    venvs_synced = venv_sync.main(["--upgrade", *(repo.name for repo in projects)]) == 0
    if status == "OK" and (findings or not venvs_synced):
        status = "WARN"
    print(f"Standard and venv checks: {status}")
    return status


def check_hermes_update() -> str:
    """Report whether a Hermes release is waiting; never install it from the nightly run."""
    try:
        output = command(["hermes", "update", "--check"], timeout=120).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Hermes update: WARN - the update check failed ({type(exc).__name__})")
        return "WARN"
    available = re.search(r"release available: (.+)", output)
    if available:
        print(f"Hermes update: WARN - {available.group(1).strip()} is available; run `hermes update`")
        return "WARN"
    if re.search(r"^\s*\u2713 ", output, re.MULTILINE) or "Holding at this build" in output:
        print("Hermes update: OK - up to date")
        return "OK"
    print("Hermes update: WARN - the update check gave no clear answer")
    return "WARN"


def main() -> int:
    if sys.platform != "darwin" or os.geteuid() == 0 or sys.prefix == sys.base_prefix:
        print("ERROR: Run the daily routine as a normal macOS user in the HAP venv.")
        return 1

    python = [sys.executable, "-B"]
    projects = [ROOT.parent / name for name in status_report.TRACKED_REPOS]
    opening = {repo.name.lower(): sync_git(repo, "Opening") for repo in projects}
    cleanup, _ = run_step("Disk cleanup", [*python, "scripts/disk_cleanup.py", "--apply"],
                          timeout=180, summary_prefixes=("APPLY: ",))
    maintenance, maintenance_summary = maintain_homebrew()
    backup, _ = run_step("Backup", [*python, "-m", "src.daily_backup"], timeout=43200, reports=True,
                         summary_prefixes=(
                             "Backup dashboard written to ",
                             "  Current state: Running", "  Current state: Idle",
                             "  Latest completed backup: ",
                             "  Sample file verification: ", "  Backup verification: ",
                             "  Copied entries: ", "  Unchanged entries: ",
                         ), redacted_prefixes=("  Copy error: ",))
    sweep_git(projects)
    standard = check_standard(projects)
    endpoint, _ = run_step("Local Ollama API", [
        "curl", "--noproxy", "*", "--fail", "--silent", "--max-time", "10",
        "--output", "/dev/null", "http://127.0.0.1:11434/api/tags",
    ])
    hermes = status_report.get_hermes_section()
    print(f"Hermes runtime: {status_report.STATUS_LABEL[hermes.status]}")
    hermes_update = check_hermes_update()
    closing = {
        repo.name.lower(): sync_git(repo, "Closing") if opening[repo.name.lower()] == "OK" else "BLOCKED"
        for repo in projects
    }
    audit, _ = run_step("Mac software audit", [*python, "-m", "src.mac_software_audit"], timeout=360,
                        summary_prefixes=("Mac software audit written to ",))
    dashboard, sections = run_step("Workspace dashboard", [
        *python, "src/status_report.py",
        "--homebrew-maintenance-status", maintenance,
        "--homebrew-maintenance-summary", maintenance_summary,
    ],
                                   timeout=150, reports=True, summary_prefixes=("Status report written to ",))
    if audit != "OK":
        dashboard = "ERROR"
    summary = {
        **{name: closing.get(name, "SKIPPED") for name in ("hap", "bud", "strm")},
        "cleanup": cleanup,
        "maintenance": maintenance,
        "backup": backup,
        "standard": standard,
        "runtime": endpoint if endpoint != "OK" else status_report.STATUS_LABEL[hermes.status],
        "hermes_update": hermes_update,
        "dashboard": dashboard,
        "applications": sections.get("macOS Applications", "SKIPPED"),
    }
    print("Daily summary: " + ", ".join(f"{key}: {status}" for key, status in summary.items()))
    email, _ = run_step("Daily report email", [*python, "-m", "src.daily_report_email"],
                        data=json.dumps(summary))
    return int(email != "OK" or "ERROR" in summary.values() or "BLOCKED" in closing.values())


if __name__ == "__main__":
    raise SystemExit(main())
