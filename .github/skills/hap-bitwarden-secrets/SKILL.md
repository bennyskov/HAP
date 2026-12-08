---
name: hap-bitwarden-secrets
description: Set up Bitwarden Secrets Manager API access for macOS user bennyskov and verify one test-secret read without displaying credentials.
---

# **1. Skill Instructions**

## **1.1 Purpose**

Set up and test Bitwarden Secrets Manager API access on macOS as `bennyskov`.
Use the official `bws` CLI, a narrowly scoped machine account, and the user's
login Keychain. Secrets Manager is separate from the Bitwarden Password Manager
desktop app: installing the app does not enable this API or expose vault logins.

This is an on-demand, interactive setup, not part of the daily routine.
Creating this skill does not authorize running it or reading existing secrets.

## **1.2 Scope and approvals**

- Start with a separate project containing only a disposable, non-sensitive
  test secret. Never grant access to the whole organization or personal vault.
- Run one numbered step at a time. At each **PAUSE**, use `ask_user` and wait
  for confirmation. If the user is unavailable, stop; do not bypass approvals.
- When the user asks to run `hap-bitwarden-secrets` with existing approved
  local exports, start at step 6. Do not repeat setup or run cleanup unless
  requested.
- The user enters passwords, MFA, and access tokens locally. Never request
  them in chat, screenshots, command arguments, shell history, or repo files.
- Run the test locally in the user's macOS session. If a Keychain approval
  cannot be handled in that session, have the user run step 6 in Terminal
  rather than relaxing access controls. Capture the token and API output
  locally; report only PASS/ERROR, not decrypted JSON.
- Keychain access is not an isolation boundary against other processes running
  as `bennyskov`. Do not promise unattended access or secret isolation from
  Copilot. Production credentials need a separately approved runner and scope.

## **1.3 Setup and read test**

1. **Confirm account and region** - Run `id -un` and `uname -m`. Require
   macOS and account `bennyskov`; stop rather than switching user or using sudo.
   Ask the user to confirm their Secrets Manager organization and cloud region:
   US (`https://vault.bitwarden.com`) or EU (`https://vault.bitwarden.eu`).
   The organization used for the current test is in the EU region. Confirm
   this remains the target organization before reusing that setting. Verify
   Secrets Manager is enabled for the organization. This workflow does not
   configure self-hosted servers or the Password Manager `bw` API.

   **PAUSE:** Confirm the organization, region, and disposable test scope.

2. **Install the Secrets Manager CLI** - Use the
   [official CLI installation guidance](https://bitwarden.com/help/secrets-manager-cli/#download-and-install)
   and [official releases](https://github.com/bitwarden/sdk-sm/releases).
   Select a stable release tagged `bws-v...`, not the repository's latest
   language SDK release. Select its macOS ARM64 archive for `arm64`, or
   x86-64 archive for `x86_64`, and verify it against the accompanying
   `bws-sha256-checksums-<version>.txt` before running the binary. Install
   it as `/Users/bennyskov/.local/bin/bws`, creating that directory if needed.
   Reuse an existing verified CLI at that path. Do not assume `brew install bws`
   exists, use an unofficial tap, or pipe an unreviewed download into a shell.

   Run `/Users/bennyskov/.local/bin/bws --version` and
   `/Users/bennyskov/.local/bin/bws secret get --help`. Confirm support for
   `--output json` and `--server-url`. Stop on installation or verification
   errors; do not call an unverified binary.

   **PAUSE:** Confirm CLI provenance and successful version/help checks.

3. **Create a disposable test project** - In the Secrets Manager web app,
   have the user create a project named `HAP API read test`. Add exactly one
   secret with key `HAP_READ_TEST` and value `bitwsecret`. This value is a
   public test marker, not a password. Set `HAP_BWS_TEST_PROJECT_ID`,
   `HAP_BWS_TEST_SECRET_ID`, and `HAP_BWS_SERVER_URL` as exports in
   `~/.config/hermes/env.zsh`, and mirror those three export lines in the
   Git-ignored [KEYS.md](../../../config/KEYS.md). Keep both files owner-only
   (mode `0600`). Do not put the token or secret value in either file.

   **PAUSE:** Confirm the project contains only the test marker.

4. **Create scoped machine access** - Have the user create a machine account
   named `HAP macOS read test`, grant **Can read** access only to the test
   project, and generate a short-lived access token. Confirm the expiry and
   project permissions in the web app; a successful read alone does not prove
   read-only permissions. No write/delete API test is needed.

   **PAUSE:** Confirm the scope and expiry, without sending the token to chat.

5. **Store the token in login Keychain** - As `bennyskov`, have the user open
   Keychain Access and create a password item in the **login** Keychain with
   item/service name `hap-bitwarden-secrets-test`, account `bennyskov`, and
   the machine-account token as its password. If an item already exists,
   obtain approval before replacing it. Keep Keychain access prompts enabled;
   do not grant unrestricted application access or choose **Always Allow**
   merely to make automation work.

   Never use `security add-generic-password -w <token>` or `bws --access-token
   <token>`: those put the token in process arguments. Do not print the result
   of `security find-generic-password -w` to a terminal or tool transcript.

   **PAUSE:** Confirm the item was saved locally, not its contents.

6. **Verify one secret read** - Load the standard local exports and run
   [bitwarden_read_test.py](../../../scripts/bitwarden_read_test.py). No
   UUIDs or region inputs are needed for a repeat test. The user approves any
   Keychain prompt personally. The script passes `BWS_ACCESS_TOKEN` only to
   the `bws` child process; it never sets a shell-wide export for the token.
   It verifies only the selected test secret and does not log raw output.

   ```sh
   /bin/zsh -fc 'source "$HOME/.config/hermes/env.zsh" &&
     exec "$HOME/Projects/HAP/.venv/bin/python3" -B "$HOME/Projects/HAP/scripts/bitwarden_read_test.py"'
   ```

   An ERROR exits nonzero. Do not retry with a broader token, dump JSON, enable
   shell tracing/debug logging, or substitute a production secret. Report the
   failed stage and resolve the account, region, token, or UUID locally.

   **PAUSE:** Request only the PASS line or sanitized ERROR line. Do not claim
   a live API test passed based on documentation or mocked tests.

7. **Revoke test access and report** - When the user is done testing, have them
   revoke the test token and delete its Keychain item. Remove the disposable project
   and machine account only with confirmation. Remove the three test exports
   from both local files when retiring the project. The CLI can retain
   encrypted authentication state; revocation may not take effect in a
   cached session until it expires.
   Follow the official CLI's
   [state guidance](https://bitwarden.com/help/secrets-manager-cli/#config-state)
   to remove only this test token's state file, or opt out of state caching
   before testing immediate revocation. Never delete the whole state directory
   if it contains other sessions.

   Record only CLI version, confirmed region, read-test PASS/ERROR, and cleanup
   completed/pending. Keep tokens, secret UUIDs, and responses out of Git,
   reports, and chat. Any later production access needs a new explicit scope
   and approval; this skill does not give Copilot general vault access.

## **1.4 References**

- [Bitwarden Secrets Manager CLI](https://bitwarden.com/help/secrets-manager-cli/)
- [Machine accounts and project permissions](https://bitwarden.com/help/machine-accounts/)
- [Access tokens](https://bitwarden.com/help/access-tokens/)
