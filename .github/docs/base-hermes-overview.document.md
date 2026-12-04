# **1. BASE Hermes Overview**

## **1.1 Purpose**

This document tracks the current state of the `BASE`-level Hermes runtime (macOS, Homebrew, and the Hermes agent itself) so maintenance runs have a quick reference point instead of re-discovering the environment each time.

## **1.2 Runtime Snapshot**

Updated by the `hap-maintenance` skill's "Documentation and Cleanup" step. Reflects the most recent maintenance pass.

- Last updated: 2026-12-04
- Hermes Agent version: v0.23.6 (2026.9.24) (local `a6d60eda2aa6`, stable update channel; up to date)
- Install method: git, at `~/.hermes/hermes-agent`
- Python: 3.14.9
- Config version: v56 (migrated from v54 during the 2026-12-03 update)
- Active local model: `qwen2.5-coder:7b` (Ollama)
- Gateway manager: `launchd`
- Provider connectivity: On 2026-12-04, local Ollama and the public OpenRouter model list responded successfully. OpenAI, Anthropic, Gemini, and GitHub were reachable without credentials; authenticated access was not checked. On 2026-12-01, the configured `GITHUB_TOKEN` returned 401 and overrode the valid `gh` keyring login; rotate or remove it.
- Ollama: 0.40.21 (Homebrew service `sh.brew.ollama` restored after the upgrade; local API and active model verified).
- Casks: Docker Desktop 4.99.0 remains installed; the upgrade to 4.101.0 requires administrator approval in an interactive terminal.
- Latest maintenance (2026-12-04): Homebrew upgraded `gemini-cli`, `gh`, `llhttp`, `mpg123`, `node`, `ollama`, `pipenv`, and `xz`. Hermes stayed on v0.23.6, cleared stale bytecode, and restarted the gateway during its update. The gateway declined a second restart because sessions were active; its running state was verified. The active Ollama model was refreshed. The untrusted taps, old update autostashes, and pending `homeassistant` plugin update were left alone.
- Previous maintenance (2026-12-03): Homebrew upgraded `ca-certificates`, `openssl@3`, `openssl@4`, `pipenv`, and `sdl3`. The untrusted `momenbasel/tap` and `steipete/tap` were excluded. Hermes updated from v0.23.5 to v0.23.6, migrated config to v56, and reported an unknown `messaging` toolset for `cli` and a pending `homeassistant` plugin update. Two old update autostashes remain untouched. Hermes cleared 160 stale cache directories during its update; the pass removed another 2,044 bytecode files outside protected directories. The active Ollama model was refreshed, the gateway restarted, and HAP venv auto-activation passed. Zsh reported missing Docker completion targets.
- Subsequent maintenance on 2026-12-01: Homebrew formulae and Hermes remained current; `bitwarden` remained pending. Hermes cleared 153 stale cache directories during its update, and the maintenance pass removed 58 additional `.pyc` files and 14 empty cache directories outside protected paths. The active Ollama model was refreshed, its client and server both reported 0.40.19, and the gateway restarted successfully. Shell activation and provider results were unchanged.
- Earlier maintenance: The 2026-12-01 pass upgraded `pipx`, `simdutf`, `mlx`, `mlx-c`, `freetds`, `node` (26.14.0), `ollama`, and `virtualenv`. Hermes was already up to date and restarted its gateway during `hermes update`. The pass cleared 1,624 `.pyc` files, restarted Ollama, and refreshed the model. A repeat pass on 2026-11-28 found Homebrew and Hermes up to date, refreshed the active model, cleared caches in permitted directories, and restarted the gateway successfully. Earlier that day, Homebrew upgraded `libffi`, `himalaya`, `zstd`, `pipenv`, `gh`, `pipx`, `libyaml`, `gemini-cli`, and `ollama`, and Hermes upgraded from v0.23.4 to v0.23.5. Homebrew's outdated check excludes the untrusted `steipete/tap`, and `gemini-cli` is deprecated and scheduled for disablement on 2026-12-18. Hermes still reports two old, unrestored update autostashes and a pending `homeassistant` plugin update. The Ollama server was not restarted to avoid interrupting other users.
- Shell activation: the zsh hook sets `VIRTUAL_ENV` and `PATH` when entering HAP, but an interactive `python3` alias bypasses the venv. `command python3` resolves to the venv interpreter in HAP.

## **1.3 Key Commands**

- `hermes --version` — check installed version and update status
- `hermes status --full` — full runtime, API key, and service status
- `hermes doctor` — deeper diagnostics (env, config, SSL, packages)
- `hermes update` — pull latest code and sync skills/config
- `hermes gateway restart` — restart the background gateway service

## **1.4 Known Quirks**

- After `hermes update`, a stale "gateways may still be serving pre-update modules" warning can persist in `hermes status` output even after a successful `hermes gateway restart` with a new PID. `hermes doctor` reporting "Version files consistent" is the reliable signal that the update actually applied; treat the warning as cosmetic unless doctor also flags a version mismatch.
- The `~/.zshrc` auto-activate hook for the HAP project venv must not `source .venv/bin/activate` directly: that script depends on `$BASH_SOURCE`, which this machine's zsh (5.9) does not populate, so sourcing it resolves `VIRTUAL_ENV` to the parent of the current directory instead of the venv path (silently breaking `PATH`/`VIRTUAL_ENV`). The hook now sets `VIRTUAL_ENV`/`PATH`/`_OLD_VIRTUAL_PATH` directly instead of sourcing the bash-only script. The hook also previously pointed at a stale `~/Projects/hermes-agent-project` directory and was repointed to `~/Projects/HAP`. On the Mac mini the workspace lives at `~/Projects ( mini )/HAP`, so the hook falls back to that path when `~/Projects/HAP` does not exist.
- `brew upgrade --cask docker-desktop` fails partway through because removing `/Library/PrivilegedHelperTools/com.docker.*` requires `sudo`, and this machine has no passwordless-sudo rule or Touch ID sudo configured, so it cannot complete non-interactively (from an agent, script, or cron).
  - **Fix applied**: enabled `autoDownloadUpdates` in `~/Library/Group Containers/group.com.docker/settings.json` so Docker Desktop pre-downloads new versions itself. You still need to click "Update" once via the Docker Desktop GUI (or `Docker menu > Check for Updates`) when it's running, which uses Docker's own privileged-helper auth (a normal macOS password/Touch ID dialog) instead of Homebrew/sudo.
  - **Maintenance handoff**: Docker Desktop was current (4.94.0) at the 2026-10-11 check. When it is outdated again, run `sudo -v && brew upgrade --cask docker-desktop` in a user-controlled interactive terminal and enter the password only at the sudo prompt. Verify afterward with `brew outdated --cask docker-desktop`; maintenance does not create passwordless sudo rules or assume authorization transfers between terminals.

## **1.5 Maintenance Cadence**

Run `/hap-maintenance` periodically to keep Homebrew packages, Hermes, and the active Ollama model current, clear stale Python bytecode caches, and re-validate the shell/`.venv` environment. The default invocation runs BASE maintenance; use `hap` or `all` to include framework alignment and the Copilot customization standard check.

Use `hap-daily-routine` as the entry point for the recurring cross-project pass: it sequences a cheap daily status/drift check (git status across HAP/BUD/STRM, `hap-copilot-standard-check`, `hap-maintenance check`) and a heavier periodic pass (`hap-maintenance`, `hap-propagate-standard` when drift is found, and committing/pushing each repo) without duplicating any of their logic.
