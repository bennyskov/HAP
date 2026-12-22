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

    def test_should_block_a_staged_software_audit(self) -> None:
        report = self.repo / "www" / "mac-software-audit.html"
        report.parent.mkdir()
        report.write_text("private inventory\n", encoding="utf-8")
        self.git("add", "www/mac-software-audit.html")
        self.approve()

        self.assertEqual(self.sync(), "BLOCKED")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)


class DailyRoutineTest(unittest.TestCase):
    def test_should_mark_dashboard_error_when_software_audit_fails(self) -> None:
        sent = []

        def step(label, args, **kwargs):
            if label == "Mac software audit":
                return "ERROR", {}
            if label == "Workspace dashboard":
                return "OK", {"macOS Applications": "OK"}
            if label == "Daily report email":
                sent.append(json.loads(kwargs["data"]))
            return "OK", {}

        with (patch.object(sys, "platform", "darwin"),
              patch.object(sys, "prefix", "/fake-venv"),
              patch.object(os, "geteuid", return_value=501),
              patch.object(daily_routine, "run_step", side_effect=step),
              patch.object(daily_routine, "sync_git", return_value="OK"),
              patch.object(daily_routine, "sweep_git"),
              patch.object(daily_routine, "check_standard", return_value="OK"),
              patch.object(daily_routine, "maintain_homebrew", return_value=("OK", "complete")),
              patch.object(daily_routine, "check_hermes_update", return_value="OK"),
              patch.object(status_report, "get_hermes_section", return_value=status_report.Section("Hermes", "ok")),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(daily_routine.main(), 1)
        self.assertEqual(sent[0]["dashboard"], "ERROR")

    def test_should_run_checks_and_send_one_status_only_email_after_backup_failure(self) -> None:
        steps = []
        sent = []

        def run(args: list[str], *, data: str | None = None, timeout: float = 20, env=None):
            if args[0] == "curl":
                steps.append("Ollama")
                return subprocess.CompletedProcess(args, 0, "", "")
            if args[0] == "hermes":
                self.assertEqual(args, ["hermes", "update", "--check"])
                steps.append("hermes update check")
                return subprocess.CompletedProcess(
                    args, 0, "\u2192 Update channel: stable\n"
                    "\u2192 Selected release available: stable v1.0.9 (abc123)\n", "")
            if args[0] == "brew":
                steps.append(f"brew {args[1]}")
                self.assertEqual(env["HOMEBREW_NO_SUDO"], "1")
                self.assertEqual(env["HOMEBREW_NO_AUTO_UPDATE"], "1")
                if args[1] == "info":
                    payload = {"formulae": [
                        {"name": "node", "full_name": "node", "tap": "homebrew/core"},
                        {"name": "external", "full_name": "other/tools/external", "tap": "other/tools"},
                    ], "casks": [{"token": "claude", "full_token": "claude", "tap": "homebrew/cask"}]}
                elif args[1] == "outdated":
                    payload = {"formulae": [
                        {"name": "node", "pinned": False}, {"name": "other/tools/external", "pinned": False},
                    ], "casks": [{"name": "claude", "pinned": False}]}
                elif args[2] == "--formula":
                    self.assertEqual(args[3:], ["homebrew/core/node"])
                    raise subprocess.CalledProcessError(1, args)
                else:
                    self.assertEqual(args[3:], ["homebrew/cask/claude"])
                    payload = {}
                return subprocess.CompletedProcess(args, 0, json.dumps(payload), "")
            step = args[3] if args[2] == "-m" else args[2]
            steps.append(step)
            output = ""
            if step == "src.daily_backup":
                self.assertNotIn("--status-only", args)
                raise subprocess.CalledProcessError(
                    1, args, output="[ERROR] Backup shared copy\n  File copy error: private-path\n"
                    "  Copy error: [Errno 1] Operation not permitted: '/Volumes/x/private-path' "
                    "(Backup shared copy is incomplete)\n"
                )
            if step == "scripts/disk_cleanup.py":
                self.assertIn("--apply", args)
            if step == "src/status_report.py":
                self.assertIn("--homebrew-maintenance-status", args)
                self.assertIn("ERROR", args)
                self.assertIn("--homebrew-maintenance-summary", args)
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
            "Opening HAP", "Opening BUD", "Opening STRM", "scripts/disk_cleanup.py",
            "brew info", "brew outdated", "brew upgrade", "brew upgrade", "src.daily_backup",
            "sweep", "standard", "Ollama", "hermes update check", "Closing BUD", "Closing STRM",
            "src.mac_software_audit", "src/status_report.py", "src.daily_report_email",
        ])
        self.assertEqual(sent, [{
            "hap": "BLOCKED", "bud": "OK", "strm": "OK", "cleanup": "OK",
            "maintenance": "ERROR", "backup": "ERROR",
            "standard": "OK", "runtime": "OK", "hermes_update": "WARN", "dashboard": "WARN", "applications": "WARN",
        }])
        self.assertNotIn("private-path", output.getvalue())
        self.assertIn("Hermes update: WARN - stable v1.0.9 (abc123) is available; run `hermes update`",
                      output.getvalue())
        self.assertIn("  Copy error: [Errno 1] Operation not permitted: <path> (Backup shared copy is incomplete)",
                      output.getvalue())

    def test_should_redact_paths_but_keep_the_reason(self) -> None:
        self.assertEqual(
            daily_routine.redact_paths(
                'Copy error: [Errno 13] Permission denied: "/Volumes/a b/c" (incomplete)'),
            "Copy error: [Errno 13] Permission denied: <path> (incomplete)")
        self.assertEqual(daily_routine.redact_paths("Copy error: Both backup volumes must be mounted"),
                         "Copy error: Both backup volumes must be mounted")
        self.assertEqual(daily_routine.redact_paths("Copy error: changed during copy: /Volumes/x/y.txt"),
                         "Copy error: changed during copy: <path>")

    def test_should_report_the_hermes_update_check_without_installing(self) -> None:
        cases = {
            "\u2192 Update channel: stable\n\u2713 Up to date with the latest release (stable v1.0.8).\n": "OK",
            "\u2192 Update channel: stable\n\u2713 No newer release: stable v1.0.8.\n": "OK",
            "\u2192 Holding at this build: stable v1.0.7 predates the gateway runtime.\n": "OK",
            "\u2192 Selected release available: stable v1.0.9\n  Run `hermes update` to install it.\n": "WARN",
            "\u2717 Could not resolve the stable source channel: offline\n": "WARN",
        }
        for stdout, expected in cases.items():
            with self.subTest(stdout=stdout):
                result = subprocess.CompletedProcess(["hermes"], 0, stdout, "")
                with (patch.object(daily_routine, "command", return_value=result) as run,
                      contextlib.redirect_stdout(io.StringIO())):
                    self.assertEqual(daily_routine.check_hermes_update(), expected)
                run.assert_called_once_with(["hermes", "update", "--check"], timeout=120)
        failure = subprocess.CalledProcessError(1, ["hermes"])
        with (patch.object(daily_routine, "command", side_effect=failure),
              contextlib.redirect_stdout(io.StringIO()) as output):
            self.assertEqual(daily_routine.check_hermes_update(), "WARN")
        self.assertIn("Hermes update: WARN - the update check failed (CalledProcessError)", output.getvalue())
