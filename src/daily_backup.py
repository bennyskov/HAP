"""Check Time Machine and copy the backup shared volume to the second disk.

Run from HAP: python3 -B -m src.daily_backup
Use --status-only to generate a dashboard without copying.
Default output: www/status_report_backup.html (generated, never commit it).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from src.status_report import Section, STATUS_ERROR, STATUS_LABEL, STATUS_OK, STATUS_WARN, render_html, worst

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKUP_VOLUME = Path("/Volumes/Storage 5 TB ( volume shared with time machine )")
DEFAULT_OUTPUT = REPO_ROOT / "www" / "status_report_backup.html"
ARCHIVE_VOLUME = Path("/Volumes/Virtuel Machines & Photos ( 1 TB - SSD )")
ARCHIVE_DESTINATION = ARCHIVE_VOLUME / "backup-shared-copy"
ARCHIVE_EXCLUDED_ROOT_DIRS = {
    ".Trashes", ".TemporaryItems", ".DocumentRevisions-V100", ".Spotlight-V100", ".fseventsd",
    # Photos libraries are backed up manually; never read or write them here.
    "This is the new permanent path for photos",
    "This is the new permanent path for photos (backup)",
}


def _tmutil(*arguments: str) -> str:
    result = subprocess.run(
        ["/usr/bin/tmutil", *arguments], capture_output=True, text=True, timeout=30, check=False
    )
    if result.returncode:
        raise RuntimeError(
            f"tmutil {arguments[0]} exited {result.returncode}: "
            f"{result.stderr.strip() or result.stdout.strip() or 'no diagnostic output'}"
        )
    return result.stdout


def time_machine() -> Section:
    section = Section(
        "Time Machine", STATUS_OK,
        note="One sample cannot prove all files are present, current, or recoverable.",
    )
    section.add("Backup action", "Not requested", STATUS_OK, "HAP did not start a backup")
    try:
        if not _tmutil("destinationinfo").strip():
            raise RuntimeError("No Time Machine destination was reported")
        section.add("Destination", "Configured")
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        section.add("Destination", str(exc), STATUS_ERROR, "Unable to verify Time Machine destination")
    try:
        output = _tmutil("status")
        running = re.search(r"\bRunning\s*=\s*([01])\s*;", output)
        if running is None:
            raise RuntimeError("tmutil status did not contain a recognized Running field")
        if running.group(1) == "1":
            phase = re.search(r"\bBackupPhase\s*=\s*([^;]+);", output)
            section.add(
                "Current state", f"Running ({phase.group(1).strip() if phase else 'phase unavailable'})",
                STATUS_WARN, "Backup is in progress; completion is not yet verified",
            )
        else:
            section.add(
                "Current state", "Idle", STATUS_OK,
                "No backup is currently running",
            )
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        section.add("Current state", str(exc), STATUS_ERROR, "Unable to verify Time Machine status")
    try:
        latest = _tmutil("latestbackup").strip()
        if not latest:
            raise RuntimeError("tmutil latestbackup returned no completed backup")
        match = re.search(r"(\d{4}-\d{2}-\d{2}-\d{6})\.backup(?:/|$)", latest)
        try:
            completed = datetime.strptime(match.group(1), "%Y-%m-%d-%H%M%S") if match else None
        except ValueError:
            completed = None
        age = datetime.now() - completed if completed else None
        if age is None or age < -timedelta(minutes=5) or age > timedelta(hours=48):
            section.add("Latest completed backup", latest, STATUS_WARN, "Backup date is unavailable, in the future, or over 48 hours old")
        else:
            section.add("Latest completed backup", latest)
        if not Path(latest).is_absolute():
            raise RuntimeError("Latest backup path is not absolute")
        sample = (REPO_ROOT / "src" / "status_report.py").relative_to("/")
        checked = False
        for prefix in (Path(), Path("System/Volumes/Data")):
            candidate = Path(latest) / prefix / sample
            try:
                info = candidate.stat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise RuntimeError("Time Machine sample is not a regular file")
            output = _tmutil("verifychecksums", str(candidate)).strip()
            if output:
                raise RuntimeError(f"Time Machine checksum verification reported: {output}")
            section.add("Sample file verification", "Checksum verified", STATUS_OK,
                        "One repository file in the latest backup; not a full restore test")
            checked = True
            break
        if not checked:
            section.add("Sample file verification", "Unavailable", STATUS_WARN,
                        "The latest backup or sample file is not accessible; no file checksum was verified")
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        section.add("Backup verification", str(exc), STATUS_WARN, "Time Machine backup or sample could not be verified")
    return section


def _reject_symlinks(path: Path) -> None:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Backup paths must be absolute and contain no '..'")
    for component in (*reversed(path.parents), path):
        if component.is_symlink():
            raise ValueError(f"Symbolic links are not allowed in backup paths: {component}")


def _identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _copy_file(source: Path, destination: Path, volume: Path) -> int:
    _reject_symlinks(source)
    _reject_symlinks(destination)
    if not os.path.ismount(volume):
        raise OSError("External backup volume is no longer mounted")
    destination.parent.mkdir(parents=True, exist_ok=True)
    source_fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    temporary: Path | None = None
    try:
        with os.fdopen(source_fd, "rb") as original:
            before = os.fstat(original.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("Only regular files can be backed up")
            temp_fd, temp_name = tempfile.mkstemp(prefix=".hap-backup-", dir=destination.parent)
            temporary = Path(temp_name)
            with os.fdopen(temp_fd, "w+b") as copied:
                digest = hashlib.sha256()
                count = 0
                while chunk := original.read(1024 * 1024):
                    copied.write(chunk)
                    digest.update(chunk)
                    count += len(chunk)
                copied.flush()
                os.fsync(copied.fileno())
                copied.seek(0)
                if hashlib.file_digest(copied, "sha256").digest() != digest.digest():
                    raise OSError("Copied file checksum did not match")
                if (
                    count != before.st_size
                    or _identity(os.fstat(original.fileno())) != _identity(before)
                    or _identity(source.stat(follow_symlinks=False)) != _identity(before)
                ):
                    raise OSError("Source changed during copying; previous backup was retained")
                os.utime(copied.fileno(), ns=(before.st_atime_ns, before.st_mtime_ns))
            if not os.path.ismount(volume):
                raise OSError("External backup volume disconnected during copying")
            _reject_symlinks(destination)
            os.replace(temporary, destination)
            temporary = None
            return count
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def archive_backup(source: Path, destination: Path, volume: Path) -> Section:
    section = Section("Backup shared copy", STATUS_OK, note="Incremental file tree; destination-only entries are retained, not historical versions.")
    try:
        for path in (source, destination, volume):
            _reject_symlinks(path)
        if not os.path.ismount(source) or not os.path.ismount(volume):
            raise OSError("Both backup volumes must be mounted")
        if not destination.is_relative_to(volume) or destination == volume:
            raise ValueError("Archive destination must be inside its mounted volume")
        if destination.is_relative_to(source) or source.is_relative_to(destination):
            raise ValueError("Archive source and destination must not overlap")
        copied = unchanged = copied_bytes = 0

        def scan_error(exc: OSError) -> None:
            raise exc

        for directory, directories, files in os.walk(source, followlinks=False, onerror=scan_error):
            if not os.path.ismount(source) or not os.path.ismount(volume):
                raise OSError("A backup volume disconnected during copying")
            parent = Path(directory)
            _reject_symlinks(parent)
            target_parent = destination / parent.relative_to(source)
            _reject_symlinks(target_parent)
            target_parent.mkdir(parents=True, exist_ok=True)
            if parent == source:
                directories[:] = [name for name in directories if name not in ARCHIVE_EXCLUDED_ROOT_DIRS]
                files = [name for name in files if not name.startswith(".")]
            for entry in directories[:] + files:
                path = parent / entry
                target = target_parent / entry
                info = path.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    if entry in directories:
                        directories.remove(entry)
                    link = os.readlink(path)
                    if _identity(path.stat(follow_symlinks=False)) != _identity(info):
                        raise OSError("Symbolic link changed during copying")
                    if target.is_symlink():
                        if os.readlink(target) == link:
                            unchanged += 1
                            continue
                    elif target.exists():
                        raise ValueError(f"Destination conflicts with symbolic link: {target}")
                    fd, name = tempfile.mkstemp(prefix=".hap-link-", dir=target_parent)
                    os.close(fd)
                    temporary = Path(name)
                    try:
                        temporary.unlink()
                        os.symlink(link, temporary)
                        if _identity(path.stat(follow_symlinks=False)) != _identity(info):
                            raise OSError("Symbolic link changed during copying")
                        if not os.path.ismount(source) or not os.path.ismount(volume):
                            raise OSError("A backup volume disconnected during copying")
                        os.replace(temporary, target)
                    finally:
                        temporary.unlink(missing_ok=True)
                    copied += 1
                elif stat.S_ISDIR(info.st_mode):
                    _reject_symlinks(target)
                    target.mkdir(exist_ok=True)
                elif stat.S_ISREG(info.st_mode):
                    _reject_symlinks(target)
                    if target.exists():
                        previous = target.stat()
                        if not stat.S_ISREG(previous.st_mode):
                            raise ValueError(f"Destination conflicts with regular file: {target}")
                        if (info.st_size, info.st_mtime_ns) == (previous.st_size, previous.st_mtime_ns):
                            unchanged += 1
                            continue
                    copied_bytes += _copy_file(path, target, volume)
                    if not os.path.ismount(source):
                        raise OSError("Source volume disconnected during copying")
                    copied += 1
                else:
                    raise ValueError(f"Backup source contains a special file: {path}")
        section.add("Copy destination", str(destination))
        section.add("Copied entries", str(copied))
        section.add("Unchanged entries", str(unchanged))
        section.add("Copied MiB", f"{copied_bytes / (1024 * 1024):.2f}")
    except (OSError, ValueError) as exc:
        section.add("Copy error", str(exc), STATUS_ERROR, "Backup shared copy is incomplete")
    return section


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status-only", action="store_true", help="Only check status and pending copies")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Backup dashboard output path")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.error("This backup routine requires macOS")
    if os.geteuid() == 0:
        parser.error("Run as your normal user; do not use sudo")
    sections = [time_machine()]
    dashboard_error = False
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            render_html(sections, title="HAP Backup Status Report", heading="HAP Daily Backup Status"),
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"ERROR: Could not write backup dashboard: {exc}", file=sys.stderr)
        dashboard_error = True
    if not dashboard_error:
        print(f"Backup dashboard written to {args.output}")
    if not args.status_only:
        sections.append(archive_backup(BACKUP_VOLUME, ARCHIVE_DESTINATION, ARCHIVE_VOLUME))
    for section in sections:
        print(f"[{STATUS_LABEL[section.status]}] {section.title}")
        for row in section.rows:
            print(f"  {row.label}: {row.value}" + (f" ({row.reason})" if row.reason else ""))
    return 1 if dashboard_error or worst(*(section.status for section in sections)) == STATUS_ERROR else 0


if __name__ == "__main__":
    raise SystemExit(main())
