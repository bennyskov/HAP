# **1. Disk Cleanup Tests**

## **1.1 Running**

From the HAP repository root:

```bash
source .venv/bin/activate
python3 -B -m unittest discover -s tests -p 'test_disk_cleanup.py' -v
```

## **1.2 Scope**

[test_disk_cleanup.py](test_disk_cleanup.py) tests
[disk_cleanup.py](../scripts/disk_cleanup.py) using isolated temporary fixtures,
never the real user's caches. Cases cover preview mode, separate 7/30-day
retention boundaries, recent access/change protection, an explicit one-time
age override that still protects excluded entries, retained directories,
symlinks, hardlinks, protected content, changes between scanning and deletion,
missing caches, and explicit I/O failures including the CLI's nonzero exit status.

# **2. Daily Backup Tests**

## **2.1 Running**

From the HAP repository root:

```bash
source .venv/bin/activate
python3 -B -m unittest discover -s tests -p 'test_daily_backup.py' -v
```

## **2.2 Scope**

[test_daily_backup.py](test_daily_backup.py) tests
[daily_backup.py](../src/daily_backup.py) with isolated temporary source and
destination fixtures and mocked Time Machine commands/mount checks. Tests never
start Time Machine or copy real iCloud files. Cases cover new/touched/unchanged
files, size changes with preserved timestamps, non-pruning copies, status-only
mode, missing sources/unmounted disks, symlink and placeholder handling,
atomic-copy failures, changing sources, explicit command errors, and dashboard
generation after a failed backup. The backup dashboard's default output path and
the existing workspace dashboard's default title and heading are also covered.
Second-copy tests cover incremental new and changed files, retained destination
entries and ZIPs, top-level exclusions, nested hidden entries, empty folders,
symlink preservation and conflicts, special files, and unmounted volumes.
Time Machine tests check destination, running state, backup recency, and
sample-checksum success or failure without starting a backup; they do not
assert integrity of all files.
The iCloud-only step uses mocked iCloud operations and temporary files to check
backup verification, unsafe or changed files, failure gating, and status-only
behavior. A macOS helper test checks that ordinary local files are never evicted;
tests never evict real iCloud files.

# **3. Architecture Reference Tests**

## **3.1 Running**

From the HAP repository root:

```bash
source .venv/bin/activate
python3 -B -m unittest discover -s tests -p 'test_architecture_refs.py' -v
```

## **3.2 Scope**

[test_architecture_refs.py](test_architecture_refs.py) tests
[architecture_refs.py](../src/architecture_refs.py). Cases check the real
`www/architecture.html` and its skill links, the checker's default page path,
and temporary skill and page fixtures covering matching references, renamed
steps, steps missing from the page, unknown steps/sections/skills,
section-title mismatches, and ignoring numbered lines inside code fences.

# **4. Status Report Tests**

## **4.1 Running**

From the HAP repository root:

```bash
source .venv/bin/activate
python3 -B -m unittest discover -s tests -p 'test_status_report.py' -v
```

## **4.2 Scope**

[test_status_report.py](test_status_report.py) checks the workspace report's
default and explicit output paths, the home and architecture page links, and
Git ignore behavior for web content and other paths. System status collection
is mocked; explicit-output testing uses a temporary directory, and the Git
ignore test uses hypothetical paths without modifying the real reports.
The Homebrew section's daily maintenance status and summary are rendered and
the status-report CLI passes them through to the section builder.
An isolated temporary Git repository verifies the generated report does not
count its own output as a change while unrelated edits remain visible.
Application audit tests use temporary app bundles and mocked Homebrew and
catalog responses. They cover registration/version discrepancies, missing
targets, App Store editions, vendor installers, nested bundle exclusion, and
an unavailable catalog.

# **5. Daily Report Email Tests**

[test_daily_report_email.py](test_daily_report_email.py) verifies the formatted
self-addressed MIME message, rejects arbitrary report content, and tests
transport failure reporting with a mock. It also checks step IDs, the four
table columns, enlarged colored bullets in one status column, actionable error
and blocked explanations, local and hosted dashboard links, and rejection of
unsafe link values. No real mail is sent.

# **6. Daily Routine Tests**

[test_daily_routine.py](test_daily_routine.py) verifies the order of the
scheduled checks and one status-only email after upgrade and backup failures,
with macOS actions mocked. It checks that only official outdated packages are
targeted, without sudo, and that an upgrade failure does not block the backup.
Temporary Git repositories and a local bare remote verify
approved commit/push, rejection after review becomes stale, and blocking
generated dashboards in outgoing history.

# **7. Bitwarden Read Test**

[test_bitwarden_read_test.py](test_bitwarden_read_test.py) uses mock Keychain
and Bitwarden responses to verify the local exports select one read and that
unrelated keys are not forwarded. It also verifies invalid exports stop
before Keychain access and a marker mismatch does not reveal the value.

# **8. Bitwarden Production Read**

[test_bitwarden_read_prod.py](test_bitwarden_read_prod.py) mocks Keychain and
Secrets Manager boundaries to verify the configured production IDs are used,
the token is passed via the CLI-supported environment variable, and
production key/value data never appears in output.

# **9. Outlook Cleanup Tests**

## **9.1 Running**

```bash
source .venv/bin/activate
python3 -B -m unittest discover -s tests -p 'test_outlook_cleanup.py' -v
```

## **9.2 Scope**

[test_outlook_cleanup.py](test_outlook_cleanup.py) tests
[outlook_cleanup.py](../scripts/outlook_cleanup.py) with mocked `ortie`
subprocess calls and mocked `urllib.request.urlopen` responses - no real
mailbox, token, or network access. Cases cover: configuration contract
validation (the shipped template, duplicate IDs, `match_all` combined with
or without positive filters, destinations outside `HAP Cleanup/`, multi-segment
top-level sources, invalid addresses, the required `unattended_ok` and
`kind` fields, and the `empty_folders` kind's own shape); the pure
`rule_matches` and `protection_reason` matching/protection logic;
`FolderIndex` unique/ambiguous/missing folder resolution and reserved-folder
detection (including by Inbox ID); `ensure_destination_folder` creating only
missing segments, reusing existing ones, and refusing an ambiguous name;
`find_empty_top_level_folders` and `protected_destination_names` - including
two regressions caught via live testing against the real mailbox: a folder
literally named "Junk" with no well-known-ID match, and a now-empty source
folder (e.g. "DSV") that would otherwise collide with its own
`HAP Cleanup/DSV` destination; `configure`'s template-copy-once behavior
with owner-only file permissions; `ortie_token` success/missing-binary/
empty-token handling; Graph pagination, the scan-cap error, and
URL-encoded message and folder moves; `move_rule_group`'s audit-record
creation for both rule kinds, per-mailbox cap enforcement, and re-verifying
a folder is still empty immediately before moving it; `append_audit_log`'s
JSONL append and sanitized filenames; `scheduled`'s per-mailbox
`unattended_ok` gate (skips when false, moves and logs when true);
`delete_folder`/`find_empty_destination_children`/`move_rule_group`'s
deletion path for already-moved-in destination subfolders - deleting only
when `delete_emptied_destination_subfolders` is true, re-verifying
emptiness immediately beforehand, and never deleting when the flag is
false; and `find_emptied_source_folders`/`move_rule_group`'s companion
deletion path for an emptied `messages`-rule source folder (e.g. "zanox")
that the collision check protects from being moved - deleting it only
under the same flag, tagging its audit record's `origin` as
`emptied_source` versus `destination_child`, and never touching the
`HAP Cleanup` root, Inbox, or a reserved system folder.

# **10. Mac Software Audit Tests**

[test_mac_software_audit.py](test_mac_software_audit.py) exercises baseline
validation and comparison, HTML escaping, incomplete scans, private report
permissions, snapshot overwrite protection, and application bundle boundaries
with temporary files and mocked inventories. Daily routine tests check the
audit invocation and prevent generated reports from being committed.
