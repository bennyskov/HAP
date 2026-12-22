import io
import json
import re
import subprocess
import unittest
from datetime import datetime, timezone
from html import unescape
from unittest.mock import patch

from src import daily_report_email


IDENTITY = b"From: Test Account <person@example.test>\r\n\r\n"
SUMMARY = dict.fromkeys(daily_report_email.CHECKS, "OK")


class DailyReportEmailTest(unittest.TestCase):
    def test_should_build_a_multipart_report_to_the_sender(self):
        message = daily_report_email.build_message(
            {**SUMMARY, "backup": "ERROR"}, IDENTITY, datetime(2026, 12, 5, tzinfo=timezone.utc)
        )
        self.assertEqual(message["To"].addresses[0].addr_spec, message["From"].addresses[0].addr_spec)
        self.assertEqual(str(message["Subject"]), "HAP daily report | 2026-12-05 | ERROR")
        plain = message.get_body(("plain",)).get_content()
        html = message.get_body(("html",)).get_content()
        for _, label in daily_report_email.CHECKS.values():
            self.assertRegex(plain, rf"{label}: (?:OK|ERROR) - .+")
        self.assertIn("Backup: ERROR - At least one backup action failed", plain)
        self.assertTrue(plain.rstrip().endswith(daily_report_email.LOCAL_REPORT_URL))
        self.assertIn(f'href="{daily_report_email.LOCAL_REPORT_URL}"', html)

    def test_should_show_one_colored_bullet_per_row(self):
        message = daily_report_email.build_message(
            {**SUMMARY, "hap": "BLOCKED", "backup": "ERROR", "standard": "WARN", "hermes_update": "WARN",
             "applications": "SKIPPED"},
            IDENTITY,
            datetime(2026, 12, 5, tzinfo=timezone.utc),
        )
        html = message.get_body(("html",)).get_content()
        headers = re.findall(r"<th scope='col'>([^<]+)</th>", html)
        self.assertEqual(headers, ["Step IDs", "Function name", "Status", "Status explanation"])

        rows = re.findall(r"<tr><td\b.*?</tr>", html)
        self.assertEqual(len(rows), 11)
        expected = {
            "HAP Git sync": ("1.3.1 steps 1 and 7", "#c62828", "BLOCKED"),
            "Disk cleanup": ("1.3.1 step 2", "#15803d", "OK"),
            "Homebrew maintenance": ("hap-maintenance 1.6.5 step 1", "#15803d", "OK"),
            "Backup": ("1.3.1 step 3", "#c62828", "ERROR"),
            "Standard and venv check": ("1.3.1 step 5", "#b8860b", "WARN"),
            "Hermes update": ("1.3.1 step 6", "#b8860b", "WARN"),
            "Application cask audit": ("1.3.1 step 8", "#b8860b", "SKIPPED"),
        }
        colors = set()
        for row in rows:
            cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row)
            self.assertEqual(len(cells), 4)
            color, = re.findall(r"color:(#[0-9a-f]{6});", row)
            colors.add(color)
            self.assertEqual(unescape(re.sub(r"<[^>]+>", "", cells[2])), "\N{BLACK CIRCLE}")
            self.assertIn("font-size:26px", row)
            if cells[1] in expected:
                step, expected_color, status = expected.pop(cells[1])
                self.assertEqual(cells[0], step)
                self.assertEqual(color, expected_color)
                self.assertRegex(cells[3], rf"^<strong>{status}:</strong> .+")
        self.assertFalse(expected)
        self.assertEqual(len(colors), 3)

    def test_should_link_to_the_configured_web_dashboard(self):
        url = "https://reports.example.test/hap/status-report.html"
        message = daily_report_email.build_message(
            SUMMARY, IDENTITY, datetime(2026, 12, 5, tzinfo=timezone.utc), report_url=url
        )
        self.assertTrue(message.get_body(("plain",)).get_content().rstrip().endswith(url))
        self.assertIn(f'href="{url}"', message.get_body(("html",)).get_content())

    def test_should_give_actionable_error_and_blocked_explanations_in_both_formats(self):
        message = daily_report_email.build_message(
            {**SUMMARY, "hap": "BLOCKED", "backup": "ERROR"},
            IDENTITY, datetime(2026, 12, 5, tzinfo=timezone.utc),
        )
        for part in ("plain", "html"):
            content = message.get_body((part,)).get_content()
            self.assertIn("review the repository before the next sync", content)
            self.assertIn("backup cannot be considered complete", content)
            self.assertIn("backup dashboard and local cron summary", content)

    def test_should_reject_unsafe_dashboard_url(self):
        for url in ("javascript:alert(1)", "https://user:secret@reports.example.test/", "https://example.test/?key=value"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                daily_report_email.build_message(
                    SUMMARY, IDENTITY, datetime(2026, 12, 5, tzinfo=timezone.utc), report_url=url
                )

    def test_should_refuse_to_send_arbitrary_input(self):
        for summary in ({**SUMMARY, "recipient": "someone@example.test"}, {**SUMMARY, "backup": "raw log"}):
            with (
                self.subTest(summary=summary),
                patch("sys.argv", ["daily_report_email.py"]),
                patch("sys.stdin", io.StringIO(json.dumps(summary))),
                patch("sys.stderr", io.StringIO()),
                patch.object(daily_report_email.subprocess, "run") as run,
            ):
                self.assertEqual(daily_report_email.main(), 1)
                self.assertFalse(any("send" in call.args[0] for call in run.call_args_list))

    def test_should_report_send_failure_without_retrying(self):
        with (
            patch("sys.argv", ["daily_report_email.py"]),
            patch("sys.stdin", io.StringIO(json.dumps(SUMMARY))),
            patch("sys.stderr", io.StringIO()) as errors,
            patch.object(daily_report_email.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, IDENTITY),
                subprocess.TimeoutExpired(["himalaya", "message", "send"], 60),
            ]) as run,
        ):
            self.assertEqual(daily_report_email.main(), 1)
            self.assertEqual(run.call_count, 2)
            self.assertIn("not confirmed", errors.getvalue())
