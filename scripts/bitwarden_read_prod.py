"""Verify one configured production Bitwarden secret without revealing it."""

from __future__ import annotations

import json
import os
import pwd
import subprocess
import sys
import uuid
from pathlib import Path

HOME = Path("/Users/bennyskov")
BWS_CLI = HOME / ".local/bin/bws"
CLOUD_URLS = ("https://vault.bitwarden.com", "https://vault.bitwarden.eu")


class ReadTestError(Exception):
    """An error safe to display without command output."""


def _capture(command: list[str], environment: dict[str, str], stage: str) -> str:
    try:
        result = subprocess.run(
            command, env=environment, capture_output=True, text=True,
            timeout=60, check=False,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise ReadTestError(f"{stage} could not complete; no raw output displayed.") from None
    if result.returncode != 0:
        raise ReadTestError(f"{stage} failed; check access locally, without sharing raw output.")
    return result.stdout


def _verify_read() -> None:
    if sys.platform != "darwin" or pwd.getpwuid(os.getuid()).pw_name != "bennyskov":
        raise ReadTestError("Run on macOS as bennyskov, without sudo.")
    server = os.environ.get("HAP_BWS_SERVER_URL", "")
    if server not in CLOUD_URLS:
        raise ReadTestError("Export the approved Bitwarden cloud URL as HAP_BWS_SERVER_URL.")
    try:
        project_id = str(uuid.UUID(os.environ.get("HAP_BWS_PROD_PROJECT_ID", "")))
        secret_id = str(uuid.UUID(os.environ.get("HAP_BWS_PROD_SECRET_ID", "")))
    except ValueError:
        raise ReadTestError(
            "Export valid HAP_BWS_PROD_PROJECT_ID and HAP_BWS_PROD_SECRET_ID UUIDs."
        ) from None
    if not BWS_CLI.is_file() or not os.access(BWS_CLI, os.X_OK):
        raise ReadTestError("Install and verify the official bws CLI first.")

    environment = {"HOME": str(HOME), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    token = _capture([
        "/usr/bin/security", "find-generic-password",
        "-a", "bennyskov", "-s", "hap-bitwarden-secrets", "-w",
        str(HOME / "Library/Keychains/login.keychain-db"),
    ], environment, "Keychain read").rstrip("\r\n")
    if not token:
        raise ReadTestError("The selected Keychain token is empty.")
    output = _capture([
        str(BWS_CLI), "secret", "get", secret_id,
        "--output", "json", "--server-url", server,
    ], {**environment, "BWS_ACCESS_TOKEN": token}, "Secrets Manager read")

    try:
        secret = json.loads(output)
    except json.JSONDecodeError:
        raise ReadTestError("Secrets Manager returned invalid JSON; no response displayed.") from None
    if isinstance(secret, list) and len(secret) == 1:
        secret = secret[0]
    if not isinstance(secret, dict):
        raise ReadTestError("Secrets Manager returned an unexpected response shape.")
    expected = {"id": secret_id, "projectId": project_id}
    mismatches = [field for field, value in expected.items() if secret.get(field) != value]
    if mismatches:
        raise ReadTestError(
            "Response identifiers did not match the selected production secret: "
            + ", ".join(mismatches)
            + ". No values displayed."
        )


def main() -> int:
    try:
        _verify_read()
    except ReadTestError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("PASS: authenticated and read the selected production secret; identifiers matched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
