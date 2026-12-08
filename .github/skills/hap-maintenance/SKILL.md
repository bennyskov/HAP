---
name: hap-maintenance
description: Use this skill for repeatable maintenance of the HAP development workspace on macOS.
---

# **1. Skill Instructions**

## **1.1 Purpose**
Use this skill for repeatable maintenance of the HAP development workspace on macOS. This includes both `BASE` level tasks (system, runtime) and `HAP` level tasks (project structure, conventions).

## **1.2 Scope Boundary**
- **BASE**: Covers macOS, Homebrew, and HAP runtime maintenance. Use this for updating software, verifying runtime health, and validating shell/.venv behavior.
- **HAP**: Covers HAP framework alignment across projects. Use this for maintaining shared structure, reusable tools, common definitions, and documentation patterns.
- This skill does **not** cover domain-specific business logic for individual projects.

## **1.3 Use When**
- Updating hermes and Homebrew packages.
- Verifying shell environment loading and `.venv` activation.
- Validating provider API connectivity after environment changes.
- Reviewing whether shared files, names, and conventions are aligned across projects.
- Creating or refining reusable framework helpers, templates, or definitions.
- Standardizing how projects organize config, docs, scripts, and shared assets.
- Auditing framework-level docs, agents, or skills for consistency.
- Updating maintenance documentation after performing tasks.

## **1.4 Prerequisites**
Before running any terminal commands in this skill, **activate the project `.venv`**:
```bash
source /Users/bennyskov/Projects/HAP/.venv/bin/activate
```
**Why:** This prevents Python bytecode version conflicts and ensures correct package imports.

## **1.5 Invocation Modes**

The skill can be invoked with a short natural-language qualifier; no special command parser is required.

- **No qualifier or `update`**: Run the `BASE` update and verification flow in section 1.6.1. Do not substitute a read-only Copilot-layout check for maintenance.
- **`check`**: Run read-only environment and runtime checks only. Do not update software, caches, models, or services.
- **`hap`**: Review HAP framework alignment. Use a named asset or convention when provided; run the Copilot standard check when reviewing Copilot guidance.
- **`all`**: Run both the `BASE` update flow and HAP framework alignment. If no HAP asset is specified, check the Copilot standard and report the scope used.

Report every step that could not be completed and why; do not imply a failed or skipped update succeeded.

Every invocation mode ends by (re)generating the HTML status dashboard (section 1.6.4) so there is always a current, browsable snapshot of the workspace after any check or update.

## **1.6 Standard Maintenance Flow**

### **1.6.1 BASE: System and Runtime Maintenance**
- **Update Tooling**:
  - `brew update && brew upgrade`
  - If a cask upgrade requires administrator authentication that is unavailable, leave the upgrade pending, report it, and continue independent steps.
  - `hermes update`
- **Clear Caches**:
  - Clear stale Python bytecode, especially after updates, to prevent import errors.
  - `find ~/.hermes/hermes-agent -type f -name "*.pyc" -delete 2>/dev/null`
  - `find ~/.hermes/hermes-agent -depth -type d -name "__pycache__" -empty -delete 2>/dev/null`
- **Update Models**:
  - Pull the active local Ollama model (use `hermes status | awk '/  Model:/{print; exit}'` to check the model name without printing credential status).
  - `ollama pull qwen2.5-coder:7b`
- **Verify Runtime**:
  - `hermes --version`
  - `hermes gateway restart`
  - `hermes status --full | awk '/◆ Environment/{show=1} /◆ API Keys/{show=0} /◆ Gateway Service/{show=1} /◆ Scheduled Jobs/{show=0} show'` (plain `hermes status` now prints a condensed summary that omits the `◆`-prefixed sections; use `--full` to filter them)
- **Validate Environment**:
  - Confirm `~/.zshrc` sources `$HOME/.config/hermes/env.zsh`.
  - Ensure project `.venv` auto-activates correctly.
- **Validate APIs**:
  - Use non-destructive, read-only endpoints to check provider connectivity (e.g., list models).

### **1.6.2 HAP: Framework Alignment**
- **Identify Asset**: Pinpoint the framework asset, pattern, or convention to review.
- **Check Scope**: Confirm if it's shared across multiple projects or local to one.
- **Verify Consistency**: Check if naming, placement, and responsibility align with `HAP` standards.
- **Review Dependencies**: Ensure related docs, agents, and skills reference the current structure.
- **Standardize**: Refactor duplicated logic or inconsistent patterns into a shared, standardized form.
- **Check Copilot Standard**: Run the `hap-copilot-standard-check` skill to verify the documented HAP Copilot layout is still upheld and still matches the current upstream VS Code customization spec (instructions, skills, custom agents, and legacy chat modes). Flag stale file names, missing files, and outdated format references; fix them if confirmed.

### **1.6.3 Documentation and Cleanup**
- **Sync API Keys**: If keys changed, update `config/KEYS.md` to match `~/.config/hermes/env.zsh`. Never commit this file — it must stay in `.gitignore`.
- **Update Docs**: Add concise updates to `.github/docs/base-hermes-overview.document.md` and other relevant framework documents.

### **1.6.4 Status Dashboard**
- After any `check`, `update`, `hap`, or `all` pass, regenerate the HTML status dashboard:
  ```bash
  python3 /Users/bennyskov/Projects/HAP/src/status_report.py
  ```
- This runs read-only checks only (OS, disk, Homebrew, macOS application cask
  coverage, Python/venv, Hermes, and HAP/BUD/STRM git status) and writes a single
  self-contained file to `www/status-report.html` (regenerated in place each
  run — never commit it). The generated report is intentionally Git-visible.
- Report the output path and the per-section OK/WARN/ERROR summary the script prints. Each non-OK row is marked in the HTML (and listed in the "What is causing WARN / ERROR" box at the top) with the reason, so name the exact row when reporting. Do not treat a WARN/ERROR section as something to silently fix — surface it like any other maintenance finding.
- This script is read-only by design (it disables Homebrew's own auto-update network call); do not add update/write actions to it from this flow.

### **1.6.5 Pre-backup maintenance**

1. **Homebrew maintenance** — the daily runner upgrades already-installed,
   outdated, unpinned packages from the official Homebrew formula and cask
   catalogs before backup. Use the available Homebrew catalog without
   auto-updating taps, running as root, or invoking sudo. Report deferred
   updates and failures; continue the backup independently. The final daily
   dashboard and email report the maintenance result and remaining upgrades.
   Keep the full catalog refresh, Hermes updates and gateway restarts, and
   Ollama model updates in the periodic maintenance flow.

## **1.7 Safety Rules**
- Never print secret values in logs or docs.
- Use read-only endpoint checks for API validation.
- Always run within the activated project `.venv`.
- Keep framework changes minimal and ensure they are easy for other projects to adopt.
- Preserve clear boundaries between `BASE`, `HAP`, and project-specific layers.

## **1.8 Troubleshooting**

### **1.8.1 Import errors like "cannot import name 'env_float' from 'utils'"**
**Cause:** Stale Python bytecode cache, often from mismatched Python versions.
**Solution:** Clear all bytecode and compiled cache as shown in the `BASE` maintenance flow for HAP.

```bash
# Also clear any site-packages cache
find ~/.hermes/hermes-agent/venv -name "*.pyc" -delete 2>/dev/null

# Verify with any hermes command
hermes --version
```

**Prevention:**
- The maintenance skill includes cache clearing in the BASE maintenance flow.
- Avoid running `python3` directly in the hermes directory; use `hermes` command or call the venv Python: `.hermes/hermes-agent/venv/bin/python`
- Avoid setting `PYTHONPATH` to include the hermes directory, as it can cause version conflicts.
- Always activate the project `.venv` before running Python-dependent commands in terminal.

### **1.8.2 Gateway fails to restart**
**Cause:** PID mismatch or launchd state on macOS.

**Check:** `launchctl list | grep hermes` to see service status.

**Fix:** Restart manually:
```bash
hermes gateway stop
sleep 2
hermes gateway start
hermes status --full | awk '/◆ Gateway Service/{show=1; next} /◆ Scheduled Jobs/{show=0} show'
```

## **1.9 Outputs**
- Command summary.
- Software versions changed and any upgrades still pending, including administrator-authentication handoffs.
- Pass/fail status for environment, venv, and API checks.
- Updated overview notes when applicable.
- Path to the regenerated HTML status dashboard (`www/status-report.html`) and its per-section status summary.
