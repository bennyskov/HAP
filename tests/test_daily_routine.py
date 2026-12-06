import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import daily_routine, status_report


class DailyGitTest(unittest.TestCase):
    def setUp(self) -> None:
        parent = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = parent / "HAP"
        self.remote = parent / "remote"
        self.repo.mkdir()
        self.enterContext(patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}))
        self.enterContext(patch.object(daily_routine, "ROOT", self.repo))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("remote", "add", "origin", str(self.remote))
        self.notes = self.repo / "notes.txt"
        self.notes.write_text("initial\n", encoding="utf-8")
        self.git("add", "notes.txt")
        self.git("commit", "-qm", "initial")
        self.git("push", "-qu", "origin", "main")
        self.initial = self.git("rev-parse", "HEAD")

    def git(self, *args: str) -> str:
        return daily_routine.git(self.repo, *args)

    def approve(self) -> None:
        self.git("config", "--local", daily_routine.APPROVAL_KEY,
                 f'{self.git("rev-parse", "HEAD")}:{self.git("write-tree")}')

    def sync(self) -> str:
        command = daily_routine.command

        def with_local_remote(args: list[str], *pos, **kwargs):
            if args[:3] == ["git", "remote", "get-url"]:
                return subprocess.CompletedProcess(args, 0, "https://github.com/bennyskov/HAP.git\n", "")
            return command(args, *pos, **kwargs)

        with patch.object(daily_routine, "command", side_effect=with_local_remote):
            return daily_routine.sync_git(self.repo, "Opening")

    def test_should_commit_and_push_the_reviewed_index_without_the_generated_report(self) -> None:
        self.notes.write_text("reviewed\n", encoding="utf-8")
        self.git("add", "notes.txt")
        self.approve()
        dashboard = self.repo / "www" / "status-report.html"
        dashboard.parent.mkdir()
        dashboard.write_text("not for publication\n", encoding="utf-8")

        self.assertEqual(self.sync(), "OK")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("--git-dir", str(self.remote), "rev-parse", "main"))
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "HEAD"), "notes.txt")
        self.assertIn("hap-daily-routine", self.git("log", "-1", "--format=%s"))

    def test_should_block_a_changed_index_and_leave_work_untouched(self) -> None:
        self.notes.write_text("reviewed\n", encoding="utf-8")
        self.git("add", "notes.txt")
        self.approve()
        self.notes.write_text("unreviewed\n", encoding="utf-8")
        self.git("add", "notes.txt")

        self.assertEqual(self.sync(), "BLOCKED")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)
        self.assertEqual(self.git("show", ":notes.txt"), "unreviewed")

    def test_should_block_a_dashboard_even_if_a_later_outgoing_commit_removed_it(self) -> None:
        dashboard = self.repo / "www" / "status-report.html"
        dashboard.parent.mkdir()
        dashboard.write_text("not for publication\n", encoding="utf-8")
        self.git("add", "www/status-report.html")
        self.git("commit", "-qm", "add report")
        self.git("rm", "-q", "www/status-report.html")
        self.git("commit", "-qm", "remove report")
        self.approve()

        self.assertEqual(self.sync(), "BLOCKED")
        self.assertEqual(self.git("--git-dir", str(self.remote), "rev-parse", "main"), self.initial)


class DailyRoutineTest(unittest.TestCase):
    def test_should_run_checks_and_send_one_status_only_email_after_backup_failure(self) -> None:
        steps = []
        sent = []

        def run(args: list[str], *, data: str | None = None, timeout: int = 20):
            if args[0] == "curl":
                steps.append("Ollama")
                return subprocess.CompletedProcess(args, 0, "", "")
            step = args[3] if args[2] == "-m" else args[2]
            steps.append(step)
            output = ""
            if step == "src.daily_backup":
                self.assertNotIn("--status-only", args)
                raise subprocess.CalledProcessError(
                    1, args, output="[ERROR] iCloud file backup\n  File copy error: private-path\n"
                )
            if step == "scripts/disk_cleanup.py":
                self.assertIn("--apply", args)
            if step == "src/status_report.py":
                output = "  [ WARN] macOS Applications\n"
            if step == "src.daily_report_email":
                sent.append(json.loads(data))
            return subprocess.CompletedProcess(args, 0, output, "")

        def sync(repo: Path, phase: str) -> str:
            steps.append(f"{phase} {repo.name}")
            return "BLOCKED" if repo.name == "HAP" else "OK"

        output = io.StringIO()
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(sys, "prefix", "/fake-venv"),
            patch.object(os, "geteuid", return_value=501),
            patch.object(daily_routine, "command", side_effect=run),
            patch.object(daily_routine, "sync_git", side_effect=sync),
            patch.object(daily_routine, "sweep_git", side_effect=lambda _: steps.append("sweep")),
            patch.object(daily_routine, "check_standard", side_effect=lambda _: steps.append("standard") or "OK"),
            patch.object(status_report, "get_hermes_section", return_value=status_report.Section("Hermes", "ok")),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(daily_routine.main(), 1)

        self.assertEqual(steps, [
            "Opening HAP", "Opening BUD", "Opening STRM", "scripts/disk_cleanup.py", "src.daily_backup",
            "sweep", "standard", "Ollama", "Closing BUD", "Closing STRM",
            "src/status_report.py", "src.daily_report_email",
        ])
        self.assertEqual(sent, [{
            "hap": "BLOCKED", "bud": "OK", "strm": "OK", "cleanup": "OK", "backup": "ERROR",
            "standard": "OK", "runtime": "OK", "dashboard": "WARN", "applications": "WARN",
        }])
        self.assertNotIn("private-path", output.getvalue())
