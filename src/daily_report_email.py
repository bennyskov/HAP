"""Send the HAP daily status summary to the default Himalaya mailbox itself."""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


GIT_STEPS = "1.3.1 steps 1 and 7"
CHECKS = {
    "hap": (GIT_STEPS, "HAP Git sync"),
    "bud": (GIT_STEPS, "BUD Git sync"),
    "strm": (GIT_STEPS, "STRM Git sync"),
    "cleanup": ("1.3.1 step 2", "Disk cleanup"),
    "maintenance": ("hap-maintenance 1.6.5 step 1", "Homebrew maintenance"),
    "backup": ("1.3.1 step 3", "Backup"),
    "standard": ("1.3.1 step 5", "Standard and venv check"),
    "runtime": ("1.3.1 step 6", "Runtime"),
    "hermes_update": ("1.3.1 step 6", "Hermes update"),
    "dashboard": ("1.3.1 step 8", "Workspace dashboard"),
    "applications": ("1.3.1 step 8", "Application cask audit"),
}
STATUS_COLORS = {
    "ERROR": "#c62828",
    "BLOCKED": "#c62828",
    "WARN": "#b8860b",
    "SKIPPED": "#b8860b",
    "OK": "#15803d",
}
STATUSES = set(STATUS_COLORS)
LOCAL_REPORT_URL = (Path(__file__).resolve().parents[1] / "www" / "status-report.html").as_uri()
GIT_DETAILS = {
    "OK": "The local branch matches its upstream.",
    "BLOCKED": "Git could not safely sync this repository. Check the local cron summary for the specific "
               "blocker, resolve it, and review the repository before the next sync.",
}
DETAILS = {
    **dict.fromkeys(("hap", "bud", "strm"), GIT_DETAILS),
    "cleanup": {
        "OK": "The eligible user cache cleanup finished without errors.",
        "ERROR": "Cache cleanup did not finish cleanly; some files may have been left untouched. "
                 "Check the local cron summary for errors before deciding whether another cleanup is safe.",
    },
    "maintenance": {
        "OK": "No eligible Homebrew updates were pending or their upgrade commands succeeded.",
        "WARN": "Pinned, nonofficial, or unidentified updates were deferred.",
        "ERROR": "Homebrew inventory or an upgrade failed, so some packages may remain outdated. "
                 "Check the local cron summary for the failed operation and any required action.",
    },
    "backup": {
        "OK": "The backup checks passed.",
        "WARN": "A backup check needs attention; Time Machine status does not verify individual files.",
        "ERROR": "At least one backup action failed, so the backup cannot be considered complete. "
                 "Check the backup dashboard and local cron summary for the affected action and required follow-up.",
    },
    "standard": {
        "OK": "Architecture references and the automated Copilot standard checks passed.",
        "WARN": "A project may be missing or out of sync with shared Copilot guidance.",
        "ERROR": "The architecture reference check did not pass, so the documented skill references "
                 "may be inconsistent. Check the local cron summary for the reported mismatch.",
    },
    "runtime": {
        "OK": "Hermes and the local Ollama API responded without warnings.",
        "WARN": "Hermes reported a runtime warning.",
        "ERROR": "Hermes or the local Ollama API check failed, so runtime availability was not confirmed. "
                 "Check the local cron summary and service status to identify which check failed.",
    },
    "hermes_update": {
        "OK": "Hermes is on the latest release.",
        "WARN": "A new Hermes release is available, or the check could not tell. "
                "Run `hermes update --check`, then `hermes update` when no job is running.",
    },
    "dashboard": {
        "OK": "The workspace dashboard was updated without findings.",
        "WARN": "The dashboard was updated and contains warnings.",
        "ERROR": "A dashboard check or report generation failed; the linked report may be stale "
                 "or incomplete. Check the local cron summary before relying on its contents.",
    },
    "applications": {
        "OK": "The macOS application and Homebrew cask audit found no warnings.",
        "WARN": "The audit found unmanaged apps, cask discrepancies, or incomplete inventory.",
        "ERROR": "The macOS application cask audit failed, so application coverage could not be "
                 "fully assessed. Check the local cron summary for the failed inventory or audit step.",
    },
}
OTHER_DETAILS = {
    "OK": "The check passed.",
    "WARN": "Review the finding in the local report.",
    "ERROR": "The check failed and its expected result was not confirmed. "
             "Check the local cron summary for details before taking further action.",
    "BLOCKED": "The check could not proceed safely. Check the local cron summary for the blocker "
               "and resolve it before attempting the check again.",
    "SKIPPED": "No result was available for this check.",
}


def build_message(summary: object, identity: bytes, timestamp: datetime, *, report_url: str | None = None) -> EmailMessage:
    if not isinstance(summary, dict) or summary.keys() != CHECKS.keys() or not all(
        isinstance(status, str) and status in STATUSES for status in summary.values()
    ):
        raise ValueError("Expected one allowed status for each daily check.")

    sender = BytesParser(policy=policy.default).parsebytes(identity)["From"]
    if not sender or sender.defects or len(sender.addresses) != 1 or not sender.addresses[0].domain:
        raise ValueError("The default mail account did not provide a single sender address.")

    overall = next(status for status in ("ERROR", "BLOCKED", "WARN", "SKIPPED", "OK")
                   if status in summary.values())
    date = timestamp.date().isoformat()
    heading = f"HAP daily report | {date} | {overall}"
    if report_url is None:
        report_url = LOCAL_REPORT_URL
        link_label = "Open workspace dashboard on the HAP Mac"
    else:
        url = urlsplit(report_url)
        if (url.scheme not in {"http", "https"} or not url.hostname or
                url.username is not None or url.query or any(char.isspace() for char in report_url)):
            raise ValueError("HAP_REPORT_URL must be an HTTP(S) dashboard URL without credentials or a query.")
        link_label = "Open workspace dashboard"
    rows = [
        (step, label, summary[key], DETAILS[key].get(summary[key], OTHER_DETAILS[summary[key]]))
        for key, (step, label) in CHECKS.items()
    ]
    message = EmailMessage(policy=policy.SMTP)
    message["From"] = str(sender)
    message["To"] = sender.addresses[0].addr_spec
    message["Subject"] = heading
    message["Date"] = format_datetime(timestamp)
    message.set_content("\n".join([
        heading, "", *(f"{step} | {label}: {status} - {detail}" for step, label, status, detail in rows),
        "", f"{link_label}: {report_url}",
    ]))
    headers = "".join(
        f"<th scope='col'>{label}</th>"
        for label in ("Step IDs", "Function name", "Status", "Status explanation")
    )
    table_rows = []
    for step, label, status, detail in rows:
        indicator = (
            f"<td style='color:{STATUS_COLORS[status]};text-align:center;font-size:26px'>"
            "<span aria-hidden='true'>&#9679;</span></td>"
        )
        table_rows.append(
            f"<tr><td>{escape(step)}</td><th scope='row'>{escape(label)}</th>{indicator}"
            f"<td><strong>{status}:</strong> {escape(detail)}</td></tr>"
        )
    message.add_alternative(
        f"<html><body><h1>{escape(heading)}</h1>"
        f"<table cellpadding='6' cellspacing='0' border='1'>"
        f"<thead><tr>{headers}</tr></thead><tbody>{''.join(table_rows)}</tbody></table>"
        f'<p><a href="{escape(report_url)}">{escape(link_label)}</a></p></body></html>',
        subtype="html",
    )
    return message


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Print the plain-text report without sending.")
    args = parser.parse_args()
    try:
        summary = json.loads(sys.stdin.read(4096))
        if sys.stdin.read(1):
            raise ValueError("Daily report input exceeds 4096 characters.")
        identity = subprocess.run(
            ["himalaya", "message", "compose", "--body", ""],
            stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=15,
        ).stdout
        message = build_message(
            summary, identity, datetime.now(ZoneInfo("Europe/Copenhagen")), report_url=os.getenv("HAP_REPORT_URL")
        )
        if args.preview:
            print(message.get_body(preferencelist=("plain",)).get_content(), end="")
            return 0
        subprocess.run(
            ["himalaya", "message", "send"],
            input=message.as_bytes(), capture_output=True, check=True, timeout=60,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        print(f"Daily report email not confirmed: {reason}. Do not retry automatically.", file=sys.stderr)
        return 1
    print("Daily report email accepted by the mail client.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
