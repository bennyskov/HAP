---
name: hap-default-apps
description: Check the editable default macOS application list and install missing applications with Homebrew casks.
---

# **1. Skill Instructions**

## **1.1 Purpose**

Check the default macOS applications and command-line tools and install
missing Homebrew taps, formulae and casks. The shared, editable list is
[config/Brewfile](../../../config/Brewfile). Use its names and per-entry
arguments; do not maintain a second list.

## **1.2 Invocation modes**

- No qualifier or `install`: check the list, then install missing applications.
- `check`: report missing applications without installing or updating them
  (Homebrew itself is still installed first if missing, per 1.3 step 1).
- `add <name>`: verify the exact token with `brew info --cask <name>` or
  `brew info --formula <name>`, then add one `cask "token"` or `brew "token"`
  line in the matching Brewfile section unless already present. Do not install
  it unless the user also requests installation.
- `sync`: add every Homebrew item installed on request but not yet listed.
  Compare `brew tap`, `brew leaves --installed-on-request` and
  `brew list --cask` with the Brewfile and add only the missing entries.
  Do not add dependency-only formulae or remove listed entries.

## **1.3 Default application setup**

1. **Ensure Homebrew is installed** - require macOS, then check for Homebrew
   first with `command -v brew || test -x /opt/homebrew/bin/brew || test -x /usr/local/bin/brew`.
   If it is missing (in both `check` and install mode), install it with the
   official installer:

   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

   The installer asks for the Mac login password and confirmation, so run it
   in a visible interactive terminal and let the user answer there; never
   collect the password in chat or run the installer itself with `sudo`. Then
   add Homebrew to the shell as the installer instructs (Apple silicon:
   `echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile` unless
   already present, and `eval "$(/opt/homebrew/bin/brew shellenv)"` in the
   current shell). Verify with `brew --version`; if installation fails or is
   cancelled, report Homebrew as pending and stop. Run later commands from the
   HAP repository root. Do not change unrelated software or run cleanup commands.
2. **Maintain the application list** - read `config/Brewfile`. It has three
   sections: taps, command-line tools (`brew`) and applications (`cask`). Keep
   one entry per item, using Homebrew tokens rather than display names. The
   list contains the requested AppCleaner, Visual Studio Code, Google Chrome,
   DaisyDisk, Bitwarden, Obsidian, Gemini and Claude casks, plus the taps,
   top-level formulae and casks Homebrew had installed on 2026-12-04. The requested `gemini`
   token installs MacPaw Gemini 2 (a duplicate-file cleaner), not Google Gemini.
   DaisyDisk appears only once. Preserve `args: { force: true }` only on Bitwarden, as requested;
   this permits Homebrew's requested force behavior when installation is needed.
   Do not apply force to other applications or replace an existing application
   merely because it was installed outside Homebrew.

   Keep both Password Manager packages in the Brewfile: the `bitwarden` desktop
   cask and the `bitwarden-cli` formula, which provides `bw`. Neither provides
   `bws`. Install the Secrets Manager CLI separately using
   [hap-bitwarden-secrets](../hap-bitwarden-secrets/SKILL.md) 1.3 step 2;
   do not add `bws` to the Brewfile.
3. **Check installed applications** - enumerate the entries without installing:

   ```bash
   HOMEBREW_NO_AUTO_UPDATE=1 brew bundle list --tap --file=config/Brewfile
   HOMEBREW_NO_AUTO_UPDATE=1 brew bundle list --formula --file=config/Brewfile
   HOMEBREW_NO_AUTO_UPDATE=1 brew bundle list --cask --file=config/Brewfile
   HOMEBREW_NO_AUTO_UPDATE=1 brew tap
   HOMEBREW_NO_AUTO_UPDATE=1 brew list --formula
   HOMEBREW_NO_AUTO_UPDATE=1 brew list --cask
   ```

   A tap or formula is present when Homebrew lists it. A cask without an
   application artifact (for example a command-line cask such as `ngrok`) is
   present when Homebrew registers it. For each cask with an application
   artifact, read `brew info --json=v2 --cask <token>` to identify
   its application artifact and any configured target name. Check that bundle
   in `/Applications`, `~/Applications` and any app directory configured through
   `HOMEBREW_CASK_OPTS` or that cask's Brewfile arguments. Skip an existing
   application even if it is not registered with Homebrew. If Homebrew registers a cask but its application bundle is missing, report
   the inconsistent installation as needing repair rather than claiming success
   or automatically reinstalling it.

   Record each application's state before installing. A malformed Brewfile,
   unavailable cask, unreadable directory or Homebrew failure is an error,
   not evidence that an application is missing. In `check` mode, report and stop.
4. **Install missing applications** - in install mode, handle only entries
   confirmed absent, in Brewfile order: add missing taps with
   `brew tap <name>`, then install missing formulae with
   `brew install --formula <token>`. For casks that are absent and not already
   registered with Homebrew, run `brew install --cask <token>`. For Bitwarden only, use
   `brew install --cask bitwarden --force`, as specified in the Brewfile.
   Pass arguments separately; never evaluate the list as shell commands.

   Do not run `brew bundle install` for the whole list: it may try to replace
   applications installed outside Homebrew. Do not upgrade, reinstall or
   uninstall existing applications. Installation may require native administrator
   approval; never collect passwords in chat. Report failures, existing-app
   conflicts or pending approvals explicitly; do not delete conflicting apps.
5. **Verify and report** - after each successful install, verify the tap,
   formula or cask (and any application bundle) using the checks in step 3.
   Report which applications were already installed (including unmanaged apps),
   newly installed, or remain missing/blocked. Claim success only when every
   application is present and no checks failed. Keep the Brewfile as the source
   of truth for future additions and machine setup.
6. **Convert unmanaged applications** - when the user asks, move apps installed
   outside Homebrew under cask management one at a time, starting from the top
   of the Brewfile, and stop after each app for the user to confirm. For each:
   quit the app; remove the existing bundle (root-owned apps need
   `sudo rm -rf "/Applications/<App>.app"` run by the user in an interactive
   terminal, since the agent cannot prompt for a password); run
   `brew install --cask <token>`; then verify with `brew list --cask <token>`
   and that the bundle exists. Settings in `~/Library` are kept. Use the
   vendor's uninstaller instead for apps with background helpers (Logitech,
   RealVNC, NordVPN, OneDrive), and leave Mac App Store apps alone unless the
   user explicitly asks.
7. **Audit application cask coverage** — in the daily workspace dashboard,
   scan `/Applications` and its vendor folders, not the contents of app bundles.
   Compare the bundles with installed Homebrew cask targets and versions, and
   flag missing targets, version differences, and App Store editions at
   registered targets. Compare unmatched apps with the public Homebrew
   catalog; distinguish direct casks, vendor installers, App Store apps,
   system apps, and known vendor helpers. Report an unavailable inventory
   or catalog rather than assuming there are no matches. This check is
   read-only: it does not install Homebrew or install, replace, or remove apps.

## **1.4 Reestablish the default setup**

On a restored Mac, clone HAP and run this skill in install mode; step 1
installs Homebrew first when needed. it is an on-demand setup workflow; only the audit in step 7 runs daily.
Checking the application bundle does not verify app
licensing, sign-in or successful launch.

## **1.5 Retired applications**

1. **Keep retired apps out of the default setup** — when an application is
   retired, remove its entry from the Brewfile and remove obsolete maintenance
   tasks and guidance that would reinstall or upgrade it.
