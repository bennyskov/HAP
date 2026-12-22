import contextlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from src import venv_sync

REPO = Path("/nonexistent/BUD")


class FakePip:
    """Stand-in for venv_sync.run: pip list returns a scripted sequence, other calls are recorded."""

    def __init__(self, lists: list[dict[str, str]], check_fails: bool = False) -> None:
        self.lists = lists
        self.check_fails = check_fails
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], cwd: Path, timeout: float) -> str:
        self.calls.append(args[1:])
        if args[1:4] == ["-m", "pip", "list"]:
            versions = self.lists.pop(0)
            return json.dumps([{"name": name, "version": version} for name, version in versions.items()])
        if args[1:4] == ["-m", "pip", "check"] and self.check_fails:
            raise subprocess.CalledProcessError(1, args)
        return ""


class UpgradeTest(unittest.TestCase):
    def test_reports_changed_packages(self) -> None:
        fake = FakePip([{"pip": "26.1", "pytest": "9.1"}, {"pip": "26.3", "pytest": "9.2"}])
        with patch.object(venv_sync, "run", fake):
            self.assertEqual(venv_sync.upgrade(REPO), "upgraded 2 package(s)")
        self.assertIn(["-m", "pip", "install", "--quiet", "--upgrade", "pip", "-r", "requirements.txt"],
                      fake.calls)
        self.assertNotIn(["-m", "playwright", "install", "chromium"], fake.calls)

    def test_playwright_change_installs_chromium(self) -> None:
        fake = FakePip([{"Playwright": "1.60.0"}, {"Playwright": "1.66.1"}])
        with patch.object(venv_sync, "run", fake):
            venv_sync.upgrade(REPO)
        self.assertEqual(fake.calls[-1], ["-m", "playwright", "install", "chromium"])

    def test_failed_pip_check_restores_previous_versions(self) -> None:
        fake = FakePip([{"pytest": "9.1"}, {"pytest": "9.2", "newdep": "1.0"}], check_fails=True)
        with patch.object(venv_sync, "run", fake):
            result = venv_sync.upgrade(REPO)
        self.assertIn("rolled back", result)
        self.assertIn(["-m", "pip", "install", "--quiet", "pytest==9.1"], fake.calls)
        self.assertIn(["-m", "pip", "uninstall", "--quiet", "--yes", "newdep"], fake.calls)


class MainUpgradeTest(unittest.TestCase):
    def run_main(self, upgrade_result: str) -> tuple[int, str]:
        out = io.StringIO()
        with patch.object(venv_sync, "python_info", return_value=("3.15", "/py")), \
                patch.object(venv_sync, "check", return_value=[]), \
                patch.object(venv_sync, "upgrade", return_value=upgrade_result), \
                contextlib.redirect_stdout(out):
            code = venv_sync.main(["--upgrade", "BUD"])
        return code, out.getvalue()

    def test_upgrade_ok(self) -> None:
        code, out = self.run_main("upgraded 1 package(s)")
        self.assertEqual(code, 0)
        self.assertIn("Venv sync: BUD: OK - Python 3.15; upgraded 1 package(s)", out)

    def test_rollback_warns(self) -> None:
        code, out = self.run_main("upgrade rolled back (1 package(s)); pip check failed")
        self.assertEqual(code, 1)
        self.assertIn("Venv sync: BUD: WARN", out)

    def test_apply_and_upgrade_are_exclusive(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            venv_sync.main(["--apply", "--upgrade"])


if __name__ == "__main__":
    unittest.main()
