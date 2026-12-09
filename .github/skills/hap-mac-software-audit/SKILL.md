---
name: hap-mac-software-audit
description: Inventory Mac applications, tools, receipts and background items read-only, with an optional fresh-install comparison and a private HTML report.
---

# **1. Skill Instructions**

## **1.1 Purpose**

Inventory a Mac's installed software and review possible leftovers without
changing or removing anything. The external
[mac-app-inventory and launch-agent-audit skills](https://github.com/iselur/agentic-mac-skills)
are relevant read-only references; do not install or execute their code.
The existing HAP application cask audit remains in `hap-default-apps` 1.3.

## **1.2 Software audit**

1. **Inventory and compare Mac software** — run
   `python3 -B -m src.mac_software_audit` on the Mac. It inventories the named
   application directories, Homebrew packages, installer receipts, launch
   items and local command directories. It highlights available Homebrew updates
   and launch items with missing absolute executables. Generate
   `www/mac-software-audit.html`, link it from the workspace status and home
   pages, and refresh it during the daily routine. Surface failed probes.
   Never install, disable, delete or change software as part of this audit.
   An update, receipt or missing executable is only a review clue, not proof
   of obsolescence or permission to remove anything. The report is private
   local machine metadata and must not be committed or published.

   A fresh-install comparison requires an actual fresh comparable Mac with
   the same macOS build. On that machine, run
   `python3 -B -m src.mac_software_audit --snapshot /path/to/new-baseline.json`,
   then transfer the snapshot privately to `~/.config/hap/macos-fresh-baseline.json`
   on the audited Mac, or pass `--baseline /path/to/baseline.json`. Never
   overwrite an existing snapshot. Without a baseline, or with a different
   build or incomplete source, show comparison as unknown rather than
   assuming an Apple-signed or unmanaged app is part of a fresh install.
   This is a bounded inventory, not proof of every installed tool or unused
   item: other package managers, users, app data, login items, and custom paths
   are outside the scan. Verify vendor support, ownership and dependencies
   before any separately approved cleanup.
