---
name: hap-architecture
description: Use this skill to capture user instructions into skills, maintain the HAP home and architecture pages and the requirements register, and reestablish HAP and its subprojects from the skills.
---

# **1. Skill Instructions**

## **1.1 Purpose**

The skills are the source of truth for how HAP and its subprojects (BUD,
STRM, future projects) work. Every durable instruction from the user must end
up in a skill step, so the workspace can always be reestablished and explained
from the skills alone. This skill owns that capture process, the requirements
register, and the two pages that visualize it.

## **1.2 Pages**

- [index.html](../../../www/index.html) — the HAP home page. Links to the
  architecture page and both status reports
  (`www/status-report.html`, `www/status_report_backup.html`).
- [architecture.html](../../../www/architecture.html) — the HAP architecture:
  layers, the daily/periodic flowchart, the reestablish flow, the skills map,
  and the requirements register.

Every step on the architecture page carries a reference badge such as
`1.3.1 step 1 · Opening git sync`. The same number and step name exist in the
named skill, so a badge can always be followed back to its instruction. Each
reference is encoded as `data-skill`, `data-section`, `data-step` and
`data-name` attributes, which [architecture_refs.py](../../../src/architecture_refs.py)
validates against the skill files.

## **1.3 Capture flow**

Run this whenever the user gives a durable instruction (a new behavior,
script, page, schedule, or rule — not a one-off question):

1. **Capture the instruction** — update the owning skill, or create a new
   skill when none fits. Write the instruction as a numbered step with a bold
   step name under a numbered heading, so it can be referenced.
2. **Register the request** — add an item to **1.5** with the date, the
   request in short form, and the skill reference(s) where it now lives.
3. **Update the architecture page** — add or adjust the matching nodes in
   `www/architecture.html`. Badge text, `data-section`, `data-step` and
   `data-name` must match the skill exactly.
4. **Update the home page** — when a new page or report is added, link it from
   `www/index.html`.
5. **Verify references** — run the reference check and its tests; fix every
   reported mismatch before finishing:

   ```bash
   source /Users/bennyskov/Projects/HAP/.venv/bin/activate
   cd /Users/bennyskov/Projects/HAP
   python3 -B src/architecture_refs.py
   python3 -B -m unittest discover -s tests -p 'test_*.py'
   ```

## **1.4 Reestablish HAP and subprojects**

Skills describe the workflows; the code they run (`scripts/`, `src/`,
`tests/`) lives in git. Together they are enough to rebuild the workspace:

1. **Restore repositories** — clone `bennyskov/HAP`, `bennyskov/BUD` and
   `bennyskov/STRM` as siblings under `~/Projects/`. If a remote is missing,
   use `hap-sync-copied-library`.
2. **Create the virtual environment** — in HAP:
   `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.
3. **Restore the runtime** — run `hap-maintenance` (update mode) for
   Homebrew, Hermes and Ollama. Run `hap-default-apps` to check and install the
   default macOS applications from `config/Brewfile`.
4. **Restore subproject venvs** — run `hap-propagate-standard` 1.3 step 2
   for each subproject.
5. **Verify the architecture** — run the reference check in **1.3** step 5.
6. **Run the daily routine** — run `hap-daily-routine`; it regenerates both
   status reports linked from the home page. Restore the direct Hermes cron
   job as described in `hap-daily-routine` 1.7.

## **1.5 Requirements register**

User requests, newest last, with where each one is captured:

1. **Disk cleanup** — 2026-11-15: a tight Python disk cleanup, now run
   immediately after the opening git sync (pip/Homebrew caches older than
   7 days, other user app caches older than 30 days). Captured in
   `hap-daily-routine` 1.3.1 step 2
   and `scripts/disk_cleanup.py`.
2. **Daily backup** — 2026-11-15: a `hap-daily-backup` skill started by the
   daily routine; first force a Time Machine backup, then copy touched files
   from iCloud `PRIVAT` to the external disk `backup shared/PRIVAT`. Captured
   in `hap-daily-backup` 1.3 step 1 and `hap-daily-routine` 1.3.1 step 3.
   The `PRIVAT` copy was removed by item 57.
3. **Backup status report** — 2026-11-15: a separate
   `www/status_report_backup.html` showing the backup status. Captured in
   `hap-daily-backup` 1.3 step 2.
4. **Daily git sync** — 2026-11-15: commit and push any missing update in the
   daily routine, with the commit stating the daily routine made it. Captured
   in `hap-daily-routine` 1.3.1 steps 1 and 7 and 1.3.3.
5. **Status home page** — 2026-11-15: a home page linking the status reports.
   Captured in this skill, 1.2 and 1.3 step 4.
6. **Architecture page** — 2026-11-15: a page showing the HAP architecture and
   a flowchart of the steps, with reference points matching the skill step
   numbers and names. Captured in this skill, 1.2 and 1.3 step 3.
7. **Skills as source of truth** — 2026-11-15: always update the skills with
   every user instruction so HAP and the subprojects can be reestablished from
   the skills. Captured in this skill, 1.1, 1.3 and 1.4, and in
   `.github/copilot-instructions.md` 1.5.
8. **Web page directory** — 2026-11-15: move the home page and
   `status-report*` into `www/` and update their links and generator paths.
   Captured in this skill, 1.7 step 1, and `hap-daily-routine` 1.3.1 step 8.
9. **Backup report directory** — 2026-11-15: move the backup status report into
   `www/` and update its references. Captured in this skill, 1.7 step 1, and
   `hap-daily-backup` 1.3 step 2.
10. **Keep web content visible to Git** — 2026-11-15: do not git-ignore
    content in `www/`. Captured in this skill, 1.7 step 2, and
    `hap-daily-routine` 1.3.3 step 2.
11. **Architecture page directory** — 2026-11-15: move the architecture page
    into `www/` and update its links and reference checker. Captured in this
    skill, 1.7 step 1, and `src/architecture_refs.py`.
12. **Remove legacy prompts directory** — 2026-11-16: remove `.github/prompts/`
    and keep reusable workflows in skills. Captured in this skill, 1.8 step 1,
    and `.github/instructions/copilot-standard.instructions.md` 1.4.5.
13. **Archive backup shared** — 2026-11-16: create dated ZIP archives of the
    backup shared volume with the exclusions in step 28 and retain the latest
    five on Virtuel Machines. Captured in `hap-daily-backup` 1.3 step 3.
14. **Make PRIVAT files iCloud-only** — 2026-11-16: after the backup, remove
    local downloads of eligible iCloud `PRIVAT` files while retaining cloud and
    external backup copies. Removed by item 57.
15. **Use built-in OpenSSH for SFTP** — 2026-11-24: replace the Python SFTP
    server workflow with the built-in macOS OpenSSH service. Captured in
    `hap-openssh-sftp-server` 1.3 steps 1–6.
16. **Make OpenSSH setup stepwise** — 2026-11-24: keep the SFTP workflow
    concise, executable one step at a time, and paused for user actions and
    approvals. Captured in `hap-openssh-sftp-server` 1.2 and 1.3.
17. **Restore SFTP network documentation** — 2026-11-24: retain the requested
    hosts-file aliases and document the router forwarding rule as already
    configured by the user, with external verification still required.
    Captured in `hap-openssh-sftp-server` 1.4 step 1 and 1.3 step 6.
18. **Document Windows SFTP transfers** — 2026-11-24: record the confirmed
    Windows key-based LAN connection, safe `authorized_keys` editing, optional
    Windows hosts-file setup, and recursive `put -R` usage. Captured in
    `hap-openssh-sftp-server` 1.3 steps 4–5, 1.4 step 1, and 1.5 steps 1–2.
19. **Default macOS applications** — 2026-12-04: maintain an editable list of
    default applications, check whether they are installed, and install missing
    Homebrew casks. Include the eight unique requested casks, with force enabled
    only for Bitwarden. Captured in `hap-default-apps` 1.3 steps 1–5 and
    `config/Brewfile`.
20. **Install Homebrew first** — 2026-12-04: before checking default apps,
    make sure Homebrew is installed and install it with the official
    `install.sh` script when missing. Captured in `hap-default-apps` 1.3 step 1.
21. **Record installed Homebrew packages** — 2026-12-04: add the taps,
    top-level formulae and casks already installed with Homebrew to
    `config/Brewfile`, and check/install them in the default setup. Captured in
    `hap-default-apps` 1.2 (`sync`) and 1.3 steps 2–5.
22. **Convert unmanaged apps one by one** — 2026-12-04: uninstall apps
    installed outside Homebrew and reinstall them as casks, one at a time from
    the top of the Brewfile, stopping after each. Captured in
    `hap-default-apps` 1.3 step 6.
23. **Daily application cask audit** — 2026-12-04: include the read-only
    `/Applications` scan and Homebrew cask comparison in the daily workspace
    report. Captured in `hap-default-apps` 1.3 step 7 and
    `hap-daily-routine` 1.3.1 step 8.
24. **Opening git sync for all projects** — 2026-12-05: start the daily
    routine by committing eligible changes and pushing pending local commits
    for every project covered by the workflow. Captured in `hap-daily-routine`
    1.3.1 step 1 and 1.3.3.
25. **Daily routine at 05:00** — 2026-12-05: use Hermes cron to run the
    HAP daily tier at 05:00 Copenhagen time. Captured in `hap-daily-routine`
    1.7 step 1.
26. **Daily report by email** — 2026-12-05: send a formatted status email at
    the end of the scheduled daily run. Captured in `hap-daily-routine`
    1.3.1 step 10 and `src/daily_report_email.py`.
27. **Execute real daily work from Hermes cron** — 2026-12-05: replace the
    prompt-only run with a direct script and verify a real cron invocation
    through the local reports and email. Captured in `hap-daily-routine`
    1.7 steps 1–3 and `src/daily_routine.py`.
28. **Exclude protected archive directories** — 2026-12-05: omit the top-level
    `.Trashes`, `.TemporaryItems`, and `.DocumentRevisions-V100` directories
    from the ZIP without changing their permissions. Captured in
    `hap-daily-backup` 1.3 step 3.
29. **Retire the OneCLI/NanoClaw setup** — 2026-12-05: retire this setup and
    leave its retired applications out of the defaults.
    Captured in `hap-default-apps` 1.5 step 1 and `config/Brewfile`.
30. **Explain and link the emailed checks** — 2026-12-05: give each check a
    short explanation and end the email with the workspace dashboard URL.
    Captured in `hap-daily-routine` 1.3.1 step 10.
31. **Show the emailed checks in a status table** — 2026-12-05: show step
    IDs, function name, a colored bullet in the matching red/yellow/green
    column, and a text explanation. Captured in `hap-daily-routine` 1.3.1
    step 10.
32. **Reset user caches once and retain daily age limits** — 2026-12-06:
    clear verified user caches once regardless of age, then keep the
    age-limited daily cleanup before backup. Captured in
    `hap-daily-routine` 1.3.1 step 2 and `scripts/disk_cleanup.py`.
33. **Use the current backup volume names** — 2026-12-06: use the renamed
    mounted disks for the existing `PRIVAT` mirror and ZIP archive folder.
    Captured in `hap-daily-backup` 1.2 and 1.3 step 3, and
    `src/daily_backup.py`. This updates the volume paths in items 2 and 13.
34. **Remove retired application guidance** — 2026-12-06: remove the retired
    application from macOS and remove its setup and maintenance references
    from the active workspace. Captured in `hap-default-apps` 1.5 step 1.
35. **Run Homebrew maintenance before backup** — 2026-12-06: upgrade eligible
    installed Homebrew packages after disk cleanup and before the daily backup.
    Captured in `hap-maintenance` 1.6.5 step 1 and `hap-daily-routine`
    1.3.1 step 3.
36. **Report pre-backup maintenance** — 2026-12-06: include the maintenance
    status and concise result in the runtime overview, workspace dashboard,
    and daily email. Captured in `hap-daily-routine` 1.3.1 steps 8–10,
    `hap-maintenance` 1.6.5 step 1, and `src/daily_report_email.py`.
37. **Set up Bitwarden Secrets Manager access** — 2026-12-06: provide an
    interactive API setup and a non-disclosing test-secret read for macOS
    account `bennyskov`; the current test organization uses the EU region.
    Captured in `hap-bitwarden-secrets` 1.3 steps 1–7.
38. **Include Bitwarden Password Manager tools in Homebrew setup** — 2026-12-08:
    keep the `bitwarden` desktop cask and `bitwarden-cli` formula in the
    default setup. Install `bws` separately. Captured in `hap-default-apps`
    1.3 step 2 and `config/Brewfile`.
39. **Update the Bitwarden read-test marker** — 2026-12-08: use the revised
    public marker for the disposable secret and require an exact match
    without printing the returned value. Captured in `hap-bitwarden-secrets`
    1.3 steps 3 and 6.
40. **Reuse the Bitwarden read-test profile** — 2026-12-08: save the approved
    test UUIDs and cloud region outside Git so an explicit repeat test needs
    no re-entry. Captured in `hap-bitwarden-secrets` 1.2 and 1.3 steps 3 and 6.
41. **Use standard Bitwarden test exports** — 2026-12-08: use the same local
    export convention as other HAP keys for the test IDs and cloud URL, keep
    the token in Keychain, and run the check from `scripts/` rather than
    inline in the skill. Captured in `hap-bitwarden-secrets` 1.3 steps 3, 5–7.
42. **Daily Outlook cleanup with configurable filters** — 2026-12-08: create
    `hap-outlook-cleanup`, find a suitable Internet skill, and support daily
    cleanup of multiple mailboxes with an editable filter configuration.
    Captured in `hap-outlook-cleanup` 1.3 steps 1–5, 1.4–1.6, and
    `config/hap_outlook_cleanup.json`. Preview first; approved moves only,
    with no deletion or automatic scheduling.
43. **Outlook cleanup configuration tutorial** — 2026-12-08: add a worked,
    field-by-field tutorial with example rules beside the filter template.
    Captured in `hap-outlook-cleanup` 1.7 step 1 and
    `config/hap_outlook_cleanup.md`.
44. **Outlook cleanup: no permanent deletion; flexible folder sources** —
    2026-12-08: when a user asks to permanently delete old mail in a named
    folder, move matches into `HAP Cleanup/<folder>` instead and explain that
    automatic deletion is a deliberate out-of-scope hard rule; the user
    empties the destination folder themselves once satisfied. Also allow a
    rule source to be any named top-level folder the user manages (not only
    Inbox/subfolders), and add an explicit `match_all` flag so a whole folder
    can be matched by age alone without an implicit catch-all. Captured in
    `hap-outlook-cleanup` 1.3 steps 3 and 5, and 1.4.
45. **Real Outlook cleanup execution via STRM's proven pattern** — 2026-12-08:
    investigated whether STRM's mailbox read-and-forward mechanism
    (`ortie` OAuth broker + direct Microsoft Graph REST calls) could execute
    `hap-outlook-cleanup`, confirmed it with a live read-only check (account
    scope, mailbox identity, and the real `DSV`/`hetzner` folders), and
    implemented `scripts/outlook_cleanup.py` using that same pattern rather
    than duplicating STRM's code. Added the required `ortie_account` field
    per mailbox. Captured in `hap-outlook-cleanup` 1.8, `scripts/outlook_cleanup.py`,
    and `tests/test_outlook_cleanup.py`.
46. **Auto-create missing destination folders only** — 2026-12-08: every
    `preview` and `apply-group` run now creates whichever `HAP Cleanup/...`
    destination segments are missing, since an empty folder touches no mail
    and needs no approval; source folders are never auto-created, and an
    ambiguous name still stops the rule rather than creating a duplicate.
    Verified live: created `HAP Cleanup`, `HAP Cleanup/DSV` and
    `HAP Cleanup/Hetzner` once, then confirmed a second run made no changes.
    Captured in `hap-outlook-cleanup` 1.3 steps 3–4 and 1.8 step 4.
47. **Unattended scheduling without ask_user, gated per-policy not per-run** —
    2026-12-08: explained the real-world pattern (approve the
    policy once, then run automatically, bounded by hard caps, reversible,
    and audited - the same model Exchange retention policies and
    server-side Inbox Rules use) and implemented it as `scripts/outlook_cleanup.py
    scheduled`. It moves mail only for a mailbox whose owner has set
    `unattended_ok: true` themselves in their own private config - never set
    by this skill or an agent - still capped by `max_moves_per_mailbox`,
    still never deletes, and logs every move to
    `logs/outlook_cleanup/<mailbox>.jsonl` for after-the-fact audit instead
    of a live gate. Declined a plain approval-bypass `apply --force`, since
    that would remove the only check before an unattended run moves mail.
    Captured in `hap-outlook-cleanup` 1.9 and `config/hap_outlook_cleanup.md`
    1.10.
48. **Empty-folder consolidation rule, with two bugs caught and fixed live** —
    2026-12-08: added a second rule kind, `empty_folders`, that moves
    (never deletes) top-level folders with zero messages and zero child
    folders into `HAP Cleanup`, reusing the same cap, re-verification and
    audit log as message rules. Live testing against the real mailbox
    caught two real gaps before any folder moved: a well-known-ID-only
    reserved-folder check missed a non-well-known folder literally named
    "Junk" (the mailbox's true, Danish-localized junk folder had a
    different ID), and nothing stopped a now-empty source folder (e.g.
    "DSV", after its messages were moved) from colliding with its own
    already-existing `HAP Cleanup/DSV` destination. Fixed both: a
    display-name fallback for every well-known folder, and excluding any
    top-level name already used in any configured destination path.
    Captured in `hap-outlook-cleanup` 1.3 step 3, 1.4, and 1.10.
49. **Delete an already-emptied destination subfolder instead of moving it again** —
    2026-12-08: once the user manually empties a
    reviewed destination subfolder (e.g. `HAP Cleanup/DSV`) in Outlook,
    delete that now-empty subfolder on the next run rather than leaving it
    behind, since there is nowhere further to move a folder already at its
    destination. Gated by a new required `delete_emptied_destination_subfolders`
    boolean on `empty_folders` rules (ships `false`); re-verifies emptiness
    immediately before deleting. Confirmed Graph's folder delete is itself
    a reversible soft-delete (moves to Deleted Items, like deleting a
    folder in Outlook), so the skill's "never deletes mail" guarantee is
    unaffected - there is no mail left in an empty folder to lose.
    Captured in `hap-outlook-cleanup` 1.3 step 3, 1.4, and 1.10 step 5.
50. **Also delete an emptied messages-rule source folder, not just a destination subfolder** —
    2026-12-08: when the user asked why their own
    now-empty "zanox" source folder (and "DSV") weren't being cleaned up,
    found that step 3's collision protection (excluding a top-level folder
    whose name matches a configured destination segment) correctly stopped
    it from being *moved*, but left it as a permanently orphaned empty
    shell with no other outcome. Extended the same
    `delete_emptied_destination_subfolders` flag to also delete such an
    emptied source folder - same re-verify-before-delete, same
    soft-delete-to-Deleted-Items guarantee, never the `HAP Cleanup` root.
    Captured in `hap-outlook-cleanup` 1.3 step 3, 1.4, and 1.10 step 6.
51. **Fusion and Standard Copilot session defaults** — 2026-12-09: use Fusion
    and Standard as the defaults for new HAP chat sessions. Preserve each
    session's manually selected model and reasoning level; when there is no
    manual override, reset the next new session to Fusion and Standard.
    Captured in `.github/copilot-instructions.md` 1.8 and
    `hap-copilot-standard-check` 1.5.
52. **Mac software inventory and fresh-install comparison** — 2026-12-09:
    find a suitable Mac audit skill and provide a read-only software and
    background-item report, linked from the workspace status. Compare against
    an actual compatible fresh-install baseline when available and flag review
    clues without assuming software is obsolete. Captured in
    `hap-mac-software-audit` 1.2 step 1 and `src/mac_software_audit.py`.
53. **Uncompressed backup copy and Time Machine check** — 2026-12-12:
    replace repeated full ZIP creation with an incremental uncompressed copy
    of the backup volume on the second drive; retain existing ZIPs. Check
    Time Machine status and the latest completed backup without starting it.
    This supersedes the manual start and ZIP behavior in items 2 and 13.
    Captured in `hap-daily-backup` 1.3 steps 1 and 3, and
    `hap-daily-routine` 1.3.1 step 3.
54. **Single larger email status indicator** — 2026-12-14: show the
    colored status bullet in one column and make it larger. This supersedes
    the separate color columns in item 31. Captured in `hap-daily-routine`
    1.3.1 step 10 and `src/daily_report_email.py`.
55. **Longer email error explanations** — 2026-12-14: provide slightly longer,
    actionable explanations for errors and blockers without guessing their
    causes. Captured in `hap-daily-routine` 1.3.1 step 10 and
    `src/daily_report_email.py`.
56. **Propagate only syncs venvs** — 2026-12-21: `hap-propagate-standard`
    only makes sure each project's `.venv` runs HAP's Python version with its
    own `requirements.txt` installed; it no longer copies `.github` files, and
    the daily routine no longer compares subproject `.github` files with HAP.
    Captured in `hap-propagate-standard`, `hap-daily-routine` 1.3.1 step 5
    and 1.3.2 step 2, and `src/venv_sync.py`.
57. **Remove the PRIVAT backup** — 2026-12-21: the iCloud `PRIVAT` folder
    was removed, so drop the `PRIVAT` copy and the iCloud-only eviction steps
    from the daily backup. Supersedes the `PRIVAT` parts of items 2, 14
    and 33. Captured in `hap-daily-backup` 1.2 and 1.3, and
    `src/daily_backup.py`.
58. **Back up photos manually** — 2026-12-26: the daily backup skips and never
    touches `This is the new permanent path for photos` and
    `This is the new permanent path for photos (backup)`; the user copies them
    periodically. It also skips `.Spotlight-V100` and `.fseventsd`. Captured
    in `hap-daily-backup` 1.3 step 3 and `src/daily_backup.py`.
59. **Skip macOS-protected cache folders** — 2026-12-26: disk cleanup counts
    folders macOS refuses to open as protected, not as errors. Captured in
    `hap-daily-routine` 1.3.1 step 2 and `scripts/disk_cleanup.py`.

## **1.6 Guardrails**

- Never leave a durable user instruction only in chat; finish the capture flow
  in **1.3** in the same task.
- Do not renumber or rename an existing skill step without updating the
  architecture page in the same change; the reference check must pass.
- Keep private data out of the pages: show folder roles and paths, never file
  names or contents from iCloud, backups, logs, or credentials.
- The home and architecture pages are static, version-controlled files. Status
  reports are generated by the daily routine and must never be committed.
  Content in `www/` is intentionally Git-visible; report the generated
  dashboards separately and leave them unstaged during routine sync.

## **1.7 Web page locations**

1. **Keep the pages and reports in www** — keep the home and architecture
   pages at `www/index.html` and `www/architecture.html`, and generate the
   workspace and backup reports at `www/status-report.html` and
   `www/status_report_backup.html`. Keep navigation, skill links, report
   generators and the reference checker aligned with these locations.
2. **Do not ignore www content** — keep all `www/` paths visible to Git,
   including nested paths matching general ignore rules. Review content before
   committing and never commit secrets or generated reports.

## **1.8 Copilot workflow layout**

1. **Keep reusable workflows in skills** — omit `.github/prompts/` from the HAP
   layout. Migrate any needed legacy prompt workflows into `.github/skills/`
   rather than recreating the directory.
