---
name: hap-daily-routine
description: Use this skill to run the routine pass that keeps HAP and its subprojects (BUD, STRM, future projects) current, drift-free, and synced to GitHub.
---

# **1. Skill Instructions**

## **1.1 Purpose**

This skill orchestrates the other HAP maintenance skills into a sensible daily/periodic sequence. It does not duplicate their logic — it calls them in the right order and adds the one missing piece: routine git status/commit/push across all project repos.

Repos currently covered: `HAP`, `BUD`, `STRM`. Add new sibling projects to this list when they are registered via `hap-propagate-standard` 1.4.

## **1.2 Why a separate skill**

Each existing skill has a narrow job and should stay that way:

- `hap-maintenance` updates software and checks framework alignment — it does not touch subprojects or git remotes.
- `hap-daily-backup` checks Time Machine, writes the backup dashboard, and copies the backup volume to the second disk.
- `hap-architecture` captures user instructions into skills, keeps the home page, architecture page and requirements register current, and describes how to reestablish HAP and its subprojects.
- `hap-copilot-standard-check` is read-only verification — it does not fix anything or touch other repos.
- `hap-propagate-standard` checks and syncs each project's `.venv` (HAP's Python version plus the project's own `requirements.txt`, upgraded nightly within its specifiers) — it does not copy `.github` files, run Homebrew or Hermes updates or commit/push.
- `hap-sync-copied-library` is for repo init, GitHub creation, or recovering a blocked push — it is not meant for routine day-to-day commits.

None of them, individually or combined, cover "is there uncommitted or unpushed work sitting in BUD/STRM right now?" This skill closes that gap and gives a single entry point for "is everything current and in sync today?"

## **1.3 Two tiers**

### **1.3.1 Daily tier (git sync, cleanup, maintenance, backup, and checks)**

1. **Opening git sync** — before cleanup, backup, or other maintenance,
   apply **1.3.3** to every project repo in **1.1**. Commit eligible local
   changes and push pending local commits to each repo's verified upstream.
   Report the outcome per repo. If a repo is blocked, continue with the
   others; do not retry that repo later in the same run unless the blocker
   has been explicitly resolved. Scheduled runs use the reviewed snapshot
   gate in **1.7** step 2 before committing or pushing.

2. **Disk cleanup** — run immediately after the opening git sync:

   ```bash
   source /Users/bennyskov/Projects/HAP/.venv/bin/activate
   python3 -B /Users/bennyskov/Projects/HAP/scripts/disk_cleanup.py --apply
   ```

   [disk_cleanup.py](../../../scripts/disk_cleanup.py) removes only current-user-owned
   regular files under `~/Library/Caches`: `pip/` and `Homebrew/` files must be
   older than 7 days; other user app cache files must be older than 30 days.
   Modification, access, and metadata-change times must all meet the threshold.
   These are the default macOS cache locations; custom pip/Homebrew locations
   outside this tree are deliberately not cleaned. App caches may rebuild or
   require downloads; close apps before a pass where practical. Age checks do
   not guarantee that a file is unused by a running app.
   The script retains directories, skips symlinks, hardlinks, other owners,
   mounted filesystems and protected directory names, and never cleans system
   caches, Trash, Downloads, projects, credentials, or models.
   Cache directories that macOS privacy protection refuses to open (`EPERM`)
   are skipped and counted as `protected dirs`, not errors. Do not grant Full
   Disk Access just to clean them. Other failures still fail the step.
   No sudo. Omitting `--apply` provides a read-only preview.
   For an explicitly requested one-time reset only, add `--include-recent`
   to the preview and then to `--apply` to include files of any age without
   bypassing the other safeguards. Close apps where practical. For verified
   default uv and npm package caches, use their native cleanup commands in
   the same one-time pass, not the file scanner or the schedule. Confirm the
   cache paths are user-owned local directories, not symlinks or mount
   points, before running:

   ```bash
   uv --no-config cache clean --cache-dir "$HOME/.cache/uv"
   npm cache clean --force --cache "$HOME/.npm"
   ```

   Skip uv if any installed environment uses uv's symlink link mode, and
   do not force uv cleanup. The npm command clears `_cacache`, not `_npx`
   or the rest of `~/.npm`. System caches, other app data, and unverified
   cache locations are out of scope. The scheduled pass never uses the
   age override or the package-cache reset commands.
   Report eligible/deleted counts, allocated MiB, skipped entries, and errors;
   allocated size is not guaranteed freed disk space. If cleanup returns nonzero,
   report the partial failure, do not retry deletion automatically, and continue
   independent read-only checks.

3. **Daily backup** — after disk cleanup, first run [hap-maintenance](../hap-maintenance/SKILL.md)
   1.6.5 step 1 (Homebrew maintenance). Report its status separately and
   proceed even if upgrades fail or are deferred. Then invoke
   [hap-daily-backup](../hap-daily-backup/SKILL.md) before the remaining checks. It first
   checks Time Machine without starting it, then always generates
   `www/status_report_backup.html`.
   It also updates the uncompressed second copy of the backup volume. Allow up
   to 12 hours for the first large copy; report timeouts and resume on a later
   run. Report per-section status; a running backup is not completed.
   Continue independent checks after errors, without retrying backup actions.

4. **Git status sweep** — for each repo in **1.1**:

   ```bash
   cd /Users/bennyskov/Projects/<REPO> && git status --short --branch --untracked-files=all
   ```

   Flag: uncommitted changes, unexpected untracked files, and `ahead`/`behind`
   counts versus the remote (if one exists). Content in `www/` is intentionally
   Git-visible. List the two generated reports separately; their visibility
   alone must not block sync.

5. **Standard and venv check** — run `hap-copilot-standard-check` against HAP only; subprojects own their `.github` content and are not compared with HAP. Run the nightly venv upgrade in `hap-propagate-standard` 1.3 step 3 for every repo in **1.1** (sync, upgrade within `requirements.txt`, roll back if `pip check` fails). Also run `python3 -B src/architecture_refs.py` to confirm the architecture page still matches the skill steps (see `hap-architecture` 1.3 step 5).
6. **Runtime check** — run `hap-maintenance check` (read-only: `hermes status`, venv activation, API connectivity). Do not run the `update` flow in the daily tier, and never run `hermes update` itself: the job runs inside the Hermes gateway, which an update can restart. Instead run `hermes update --check` and report `Hermes update: OK` when Hermes is current, or `WARN` when a release is available or the check fails; install it from **1.3.2** step 1.
7. **Daily git sync** — if eligible changes or new local commits appeared
   after the opening pass, follow **1.3.3** again for the affected repos.
   Report any blockers and continue with the other repos; never automatically
   sync venvs.
8. **Workspace status dashboard** — always regenerate the HTML dashboard as the last check, so it reflects the current state after the git sync:

   ```bash
   source /Users/bennyskov/Projects/HAP/.venv/bin/activate
   python3 /Users/bennyskov/Projects/HAP/src/status_report.py
   ```

   Include the read-only macOS application cask audit in
   [hap-default-apps](../hap-default-apps/SKILL.md) 1.3 step 7. Report cask
   candidates and registration mismatches without installing or repairing apps.
   Also run [hap-mac-software-audit](../hap-mac-software-audit/SKILL.md)
   before the dashboard. Generate the separate software report and link it from
   the dashboard; report an audit failure as a dashboard error. Treat that
   generated report as private and exclude it from routine Git sync.
   Include the pre-backup Homebrew maintenance status and concise result in the
   Homebrew section of this dashboard.
   This writes `www/status-report.html` (generated; never commit it; see
   `hap-maintenance` section 1.6.4). Do not skip this step, even when the other
   checks find nothing. If the script fails, report the failure as a finding.
9. **Report** — a short pass/fail summary per repo and per check, including
   commits and pushes, cleanup and backup results, both dashboard paths and
   their per-section OK/WARN/ERROR summaries. Both reports are linked from the
   home page `www/index.html`.
10. **Email the daily report** — at the end of the scheduled run, even
    when individual checks fail, run
    [daily_report_email.py](../../../src/daily_report_email.py) once with the
    HAP venv interpreter. Pass a JSON object on stdin containing exactly the
    keys `hap`, `bud`, `strm` (Git sync results), `cleanup`, `maintenance`, `backup`,
    `standard`, `runtime`, `dashboard`, and `applications`. Each value must
    be `OK`, `WARN`, `ERROR`, `BLOCKED`, or `SKIPPED`, based on actual
    results. Mark unrun checks `SKIPPED`; never assume success.
    Pipe that JSON to `PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH" .venv/bin/python -B src/daily_report_email.py`
    from the HAP repository.
    The helper sends an HTML table with a plain-text alternative to the
    configured default Himalaya mailbox itself. Use the columns **Step IDs**,
    **Function name**, **Status**, and **Status explanation**.
    Reference the daily-tier step numbers and show one large (26px) colored
    bullet in the status column: red for `ERROR` or `BLOCKED`, yellow for
    `WARN` or `SKIPPED`, green for `OK`. Put the status text in the explanation
    so it is readable without color. Give errors and blockers a slightly longer,
    actionable explanation and point to local details when the cause is unknown;
    do not invent specific causes. End both versions with the workspace dashboard link.
    By default this is a local file URL for the HAP Mac;
    mail clients may block local links. If the dashboard is already hosted
    privately, export its full HTTP(S) address as `HAP_REPORT_URL` in the
    installed Hermes launcher. Do not include credentials or query strings in
    the URL, or publish the dashboard just to make the email link work.
    Do not include raw
    output, full dashboards, private file names, or credentials. If sending
    fails, retain the local summary and report the failure without retrying.

### **1.3.2 Periodic tier (heavier, run weekly or before a significant work session)**

1. **Maintenance update** — run `hap-maintenance` with no qualifier (or `all` if framework alignment should be reviewed too) — this covers Homebrew/Hermes/Ollama updates and calls `hap-copilot-standard-check` internally for the HAP framework-alignment portion.
2. **Venv sync** — if the daily tier's venv upgrade still reported an out-of-sync `.venv`, run `hap-propagate-standard` 1.3 step 2 for the affected project(s) only.
3. **Periodic git sync** — if periodic actions produced new changes or local commits, sync the affected
   repos using the same safety checks and commit attribution in **1.3.3**.
4. **Git status recheck** — re-run the daily tier's git status sweep to confirm each repo is up to date with its remote and report any intentionally unstaged dashboards separately.
5. **Dashboard refresh** — regenerate the workspace status dashboard (daily tier step 8) so it shows the state after the periodic actions. Refresh the backup dashboard with `hap-daily-backup`'s status-only mode if a current Time Machine snapshot is needed; do not start a second backup pass.

### **1.3.3 Safe git sync**

Apply these steps separately to every project repo covered by **1.1**:

1. **Preflight** — check the branch, status, staged and unstaged changes, untracked paths, and
   upstream. If there is no upstream, the branch is detached, or the remote is
   unavailable, report the repo as blocked without committing or pushing.
   Fetch the configured upstream and check ahead/behind against the refreshed
   tracking branch. If behind or diverged, stop for that repo; do not pull,
   merge, rebase, force-push, or rewrite history automatically.
2. **Review candidates** — before staging or pushing, review the candidate paths and changes, including
   already-staged changes and commits pending push. For HAP, the generated
   dashboards `www/status-report.html` and `www/status_report_backup.html`
   are not commit candidates: report their untracked or unstaged changes and
   leave them untouched. If either is staged or included in a commit pending
   push, block HAP's sync and report it. Never include secrets, credentials,
   private data, other generated or protected content, or ignored paths. Do not
   read excluded files to inspect their contents. If any other candidate is
   unsafe, cannot be reviewed safely, or its eligibility is uncertain, block
   the whole repo and report why; do not silently omit it or push existing
   commits from that repo. Preserve existing staged changes.
3. **Stage and commit** — stage only the individually reviewed eligible paths, including tracked
   deletions. Do not use blanket `git add -A` on the entire repo. Recheck the
   complete staged diff before committing. If there are staged changes, create
   a commit with a short factual description identifying the daily routine and
   the required co-author trailer, for example:

   ```text
   hap-daily-routine: update project files

   Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>
   ```

   Do not create an empty commit. If only previously committed changes are
   ahead, push them without creating a new commit or rewriting their messages.
4. **Push** — push only to the current branch's verified configured upstream, without
   force. If the commit or push fails, report the error and any remaining local
   changes or commits; do not automatically retry, modify the remote, or claim
   the repo is synced. A blocked push-protection or authentication issue needs
   explicit resolution, not history rewriting in this routine.
5. **Verify sync** — after a successful push, refresh the upstream and recheck local status and
   ahead/behind. If the refresh fails, report synchronization as unverified.
   Report the commit identifier, push result, and any remaining changes for each
   repo; a clean, up-to-date repo needs no commit or push.

## **1.4 Decision flow**

```text
Start
  -> Run daily tier (1.3.1)
  -> Any drift, blocked git sync, or stale runtime found?
       no  -> report "all current" and stop
       yes -> is this a scheduled/periodic pass, or did the user ask to fix it now?
                no  -> report findings only, stop
                yes -> run periodic tier (1.3.2) for the affected repos/steps only
```

Do not run the full periodic tier just because the daily tier found one small thing — only act on what was actually flagged (e.g. don't run a Homebrew upgrade because STRM had an uncommitted file).

## **1.5 Guardrails**

- Never force-push, rewrite history, or delete a branch as part of this routine — that is `hap-sync-copied-library` territory and requires its explicit safety steps.
- Never commit `config/KEYS.md` or any file matching the credential patterns in `copilot-ignore.instructions.md`; if a git status sweep shows one of these, stop the affected repo's sync and flag it instead of committing or pushing.
- Keep commit messages short and factual and identify `hap-daily-routine`; do not fabricate a detailed changelog if the actual diff is trivial.
- Do not automatically retry an authentication-gated upgrade left pending by `hap-maintenance`.
- Treat this skill as an orchestrator only; if one of the underlying skills changes its flow, this skill's references should be re-read, not duplicated.

## **1.6 Expected Output**

Return a short routine report:

- Tier run (daily / periodic).
- Disk cleanup result (eligible/deleted files, allocated MiB, skipped entries, errors).
- Pre-backup Homebrew maintenance result and any deferred upgrades.
- Backup result and path to `www/status_report_backup.html`, including Time Machine's current state and file-copy counts.
- Per-repo git status (clean / dirty / ahead / behind / no remote).
- Per-repo commit identifier, push result, and blocked or skipped sync reason
  for the opening pass and any later sync.
- Standard check findings for HAP, per-project venv status, and whether any venv was synced.
- Runtime/software check results, if the periodic tier ran.
- Path to the regenerated HTML status dashboard (`www/status-report.html`) and its per-section summary.
- Any blocked or deferred step (auth-gated upgrade, missing remote, secret-scanning block) and what it needs next.

## **1.7 Hermes schedule**

1. **Schedule the daily tier at 05:30** — use Hermes cron on the HAP
   Mac. The job `HAP daily routine` runs **1.3.1** only, from the HAP
   repository, by executing [daily_routine.py](../../../src/daily_routine.py)
   directly with `--no-agent`. Do not prompt a model to simulate the steps.
   Use `Europe/Copenhagen`, local cron delivery, and no late catch-up.
   Keep the default Himalaya account configured for the final status email.
   Install the versioned launcher as a real file inside Hermes' scripts
   directory (not a symlink). From HAP:

   ```bash
   mkdir -p "$HOME/.hermes/scripts"
   install -m 700 scripts/hap-daily-cron.sh "$HOME/.hermes/scripts/hap-daily-cron.sh"
   hermes cron list
   ```

   Edit the existing job in place; use `create` only if there is no daily job.

   ```bash
   hermes cron edit <job-id> --script hap-daily-cron.sh --no-agent \
     --prompt '' --unpin --provider '' --clear-skills
   hermes cron create '30 5 * * *' --script hap-daily-cron.sh --no-agent \
     --name 'HAP daily routine' --workdir "$HOME/Projects/HAP" \
     --timezone Europe/Copenhagen --catch-up off --deliver local
   ```

   The script uses the HAP venv. The automated standard check covers
   architecture references, baseline and legacy prompt paths, and the
   shared/templated instruction files. Use the full standard-check skill
   for a qualitative review. Homebrew maintenance has a four-minute budget
   and backup has a 45-minute budget to
   leave time for the final checks and email within Hermes' default
   one-hour script timeout. Check that the Mac and gateway are available
   at 05:30 and that catch-up is off. 05:30 leaves Time Machine time to
   finish before the backup step reads the shared drive.

2. **Review Git before unattended sync** — the scheduled run checks every
   repo in **1.1**, but does not stage or publish unreviewed work. In the
   target repo, review **all** pending commits, staged changes, and local
   candidates under **1.3.3**. Stage only the individually reviewed paths
   and recheck the staged diff. Verify there are no other uncommitted
   changes except HAP's unstaged or untracked dashboards. Only then record
   the exact reviewed HEAD and index tree for the next opening sync:

   ```bash
   git config --local hap.dailyApproved "$(git rev-parse HEAD):$(git write-tree)"
   ```

   A changed HEAD or index requires a new review. The runner checks the
   configured fetch and push destinations, refuses behind or diverged
   branches and staged or outgoing dashboards, and pushes only the checked
   commit to the configured branch. A clean, aligned repo needs no approval.
   If blocked, the runner leaves it local, reports why, and continues the
   other checks. To revoke a pending approval, run
   `git config --local --unset hap.dailyApproved`.

3. **Verify a real cron run** — verify the job and next fire time with
   `hermes cron list` and the scheduler with `hermes cron status`. For an
   explicitly requested live test, check that there is no active run, then
   use `hermes cron run <job-id>` once. Check the new row in
   `hermes cron runs <job-id>`, its script output, both dashboard timestamps,
   and the report's receipt in the configured mailbox. A scheduled job, an
   running Time Machine backup, and a successful mail send are not proof
   of run completion, backup completion, or inbox delivery, respectively.
   Do not retry destructive steps or send a duplicate email automatically.
