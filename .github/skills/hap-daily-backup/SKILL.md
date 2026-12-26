---
name: hap-daily-backup
description: Check Time Machine, write the backup dashboard, and copy the backup volume to the second disk.
---

# **1. Skill Instructions**

## **1.1 Purpose**

Run the daily backup after disk cleanup and Homebrew maintenance but before
the remaining daily checks. This skill owns backup logic; the daily routine
only invokes it.

## **1.2 Paths and prerequisites**

- Run as the normal macOS user, never with sudo.
- Activate the HAP virtual environment.
- Backup volume: `/Volumes/Storage 5 TB ( volume shared with time machine )` must
  already be mounted. Never create a replacement volume directory on the
  internal disk or fall back to another destination.
- There is no iCloud `PRIVAT` backup step; the folder was removed on
  2026-12-21. Do not recreate it or substitute another iCloud source.
- Time Machine must already have a destination configured.
- Second uncompressed copy destination:
  `/Volumes/Virtuel Machines & Photos ( 1 TB - SSD )/backup-shared-copy/`.
  The `Virtuel Machines & Photos ( 1 TB - SSD )` volume must already be mounted.

## **1.3 Execution**

```bash
source /Users/bennyskov/Projects/HAP/.venv/bin/activate
cd /Users/bennyskov/Projects/HAP
python3 -B -m src.daily_backup
```

[daily_backup.py](../../../src/daily_backup.py) performs these steps in order:

1. **Check Time Machine:** query the configured destination, current status,
   and latest completed backup without starting or stopping a backup.
   Warn if its date is unknown, in the future, or over 48 hours old.
   When accessible, use `tmutil verifychecksums` on the backed-up HAP
   `src/status_report.py` as a small sample; otherwise warn that no file
   checksum was verified. One sample does not verify all files, exclusions,
   recoverability, or future scheduling. If authorization or Full Disk
   Access is required, report the error; do not collect passwords or use sudo.
2. **Generate the backup dashboard**, including when the Time Machine check fails:
   `www/status_report_backup.html`. It shows the generation timestamp, Time
   Machine destination/live state/latest completed backup and explicit errors.
   It is a snapshot, not a live completion monitor or persisted last-success
   record. The generated report is Git-visible but must never be committed.
3. **Copy the backup shared volume:** maintain an uncompressed file tree of
   `/Volumes/Storage 5 TB ( volume shared with time machine )` in
   `/Volumes/Virtuel Machines & Photos ( 1 TB - SSD )/backup-shared-copy/`.
   Copy only new files or files whose size or nanosecond modification time
   differs, staging and checksum-verifying each changed file before replacing
   its previous copy. Preserve relative paths, file modification times, empty
   directories, and symbolic links without following them.
   Files use private permissions; ACLs, extended attributes and other filesystem
   metadata are not copied. Changes that preserve both size and modification
   time are not detected. Do not delete destination-only entries or existing ZIP
   archives. This is a current copy, not five historical snapshots.
   Exclude top-level dot files and the top-level macOS-managed directories `.Trashes`,
   `.TemporaryItems`, `.DocumentRevisions-V100`, `.Spotlight-V100`, and `.fseventsd`.
   Also exclude the top-level `This is the new permanent path for photos` and
   `This is the new permanent path for photos (backup)` directories: never read,
   write, or remove them. The user backs up photos manually. Keep other dot directories
   and nested dot entries, even when a nested name matches an exclusion.
   Do not change permissions on the excluded directories. Fail explicitly on
   special files, inaccessible files, or a file changing during copying rather
   than claiming a complete copy. This is not a filesystem snapshot;
   concurrent additions or removals may not be captured. Require both volumes
   to be mounted; do not create a
   fallback volume. Report copy errors in the command output.
   The dashboard is written before this step and does not show its result.

Time Machine failure must not prevent the dashboard or the independent
shared-volume copy. A nonzero exit indicates an
error; report it and continue independent daily checks, without automatic retries.

## **1.4 Status-only mode**

To refresh the dashboard without copying files:

```bash
source /Users/bennyskov/Projects/HAP/.venv/bin/activate
cd /Users/bennyskov/Projects/HAP
python3 -B -m src.daily_backup --status-only
```

This checks Time Machine and writes only the HTML dashboard; it does not copy
files or modify ZIP archives.

## **1.5 Expected output**

- Time Machine destination, current state, latest reported completed backup,
  and sample-file checksum verification or a warning if unavailable.
- Dashboard path and per-section OK/WARN/ERROR states.
- Uncompressed second-copy counts and errors.
- Any required action: mount the disk, grant macOS access interactively, or
  retry an unstable file after it stops changing.
