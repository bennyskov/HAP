---
name: hap-propagate-standard
description: Use this skill to make sure each project's .venv (HAP, BUD, STRM, future projects) is synced — HAP's Python version plus the project's own requirements.txt installed — and upgraded nightly within each requirements.txt.
---

# **1. Skill Instructions**

## **1.1 Purpose**

HAP, BUD, STRM, and future projects are **separate git repositories** living as siblings under `~/Projects (on Mini)/`, each with its own `.venv`.

This skill does one thing: make sure every project's `.venv` is synced. It does **not** copy `.github` files, instructions, agents, docs, or skills between repos; each project owns its own `.github` content.

## **1.2 What "synced" means**

A project's `.venv` is synced when all of these hold:

1. **It exists** — `<project>/.venv` is a real virtual environment (`pyvenv.cfg` present).
2. **Same Python as HAP** — it runs the same Python minor version as HAP's `.venv`. HAP is the reference and is never recreated by this skill.
3. **Own requirements installed** — every requirement in the project's **own** `requirements.txt` is installed. Packages are never copied from HAP or between projects.

A project without a `requirements.txt` cannot be synced; report it and let the user author one. Do not generate one from `pip freeze` automatically.

## **1.3 Sync flow**

1. **Check (read-only)** — from HAP:

   ```bash
   .venv/bin/python -B -m src.venv_sync
   ```

   [venv_sync.py](../../../src/venv_sync.py) prints one `OK` or `WARN` line per project and changes nothing. Add project names to check only those.

2. **Sync** — only when asked to fix drift, or in the periodic tier of `hap-daily-routine`:

   ```bash
   .venv/bin/python -B -m src.venv_sync --apply BUD
   ```

   For a subproject whose `.venv` is missing or on another Python version, it recreates the venv with `venv --clear` using HAP's base interpreter, which removes packages not listed in `requirements.txt`. It then runs `pip install -r requirements.txt`. For HAP it only installs missing requirements.

3. **Nightly upgrade** — the scheduled `hap-daily-routine` runs this for every project:

   ```bash
   .venv/bin/python -B -m src.venv_sync --upgrade
   ```

   It syncs as in step 2, then upgrades pip and each requirement to the newest version its `requirements.txt` specifier allows. If `pip check` then fails, it reinstalls the previous versions and reports `WARN`. When Playwright changes, it also runs `playwright install chromium`. Packages outside `requirements.txt` are not upgraded, and the Python minor version never changes here.

4. **Verify** — re-run step 1 and report each project's final status.

5. **Commit** — this skill changes no tracked files (`.venv` is ignored). If the user added or changed a `requirements.txt`, commit it inside that project's repo through `hap-daily-routine` 1.3.3.

## **1.4 Moving to a new Python minor version**

HAP's `.venv` sets the version for every project, and nothing moves it automatically. To move all projects (for example 3.15 to 3.16):

1. Check that every project's requirements have wheels for the new version in a throwaway venv.
2. Recreate HAP's venv: `/opt/homebrew/opt/python@3.X/bin/python3.X -m venv --clear .venv`, then install `requirements.txt` and any extra packages HAP still uses (`scripts/framework.py`). If Playwright changed, run `.venv/bin/python -m playwright install chromium`.
3. Run **1.3** step 2 with `--apply` for the other projects, then each project's tests.

Homebrew patch releases (3.15.x) need no action: each venv points at `/opt/homebrew/opt/python@3.X`, which Homebrew maintenance keeps current.

## **1.5 New subproject**

1. Create its `requirements.txt` and run **1.3** step 2 for it.
2. Register the project: add it to the repo list in `hap-daily-routine` 1.1, `TRACKED_REPOS` in `src/status_report.py` and `PROJECTS` in `src/venv_sync.py`, then follow the `hap-architecture` capture flow so the architecture page and requirements register show it.

## **1.6 Guardrails**

- Never copy `.github` files or packages between projects.
- Never recreate HAP's `.venv` from this skill; it is the reference.
- The scheduled daily tier runs `--upgrade` (1.3 step 3) and nothing stronger; it never recreates HAP's `.venv` or changes the Python minor version.
- Never invent a `requirements.txt` for a project; a missing file is reported, not guessed.
