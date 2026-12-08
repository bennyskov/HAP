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
ZIP tests cover top-level dot-file and protected-directory exclusion, nested hidden entries, empty
folders, old timestamps, five-archive retention, symlink preservation, special
file failures, unmounted volumes, and command failure reporting.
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
transport failure reporting with a mock. It also checks step IDs, the six
table columns, exact colored-bullet placement, per-status explanations, local and
hosted dashboard links, and rejection of unsafe link values. No real mail is sent.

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
