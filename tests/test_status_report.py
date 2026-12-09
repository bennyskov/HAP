import contextlib
import io
import json
import plistlib
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import Mock, patch

from src import status_report


ROOT = Path(__file__).resolve().parent.parent


class LinkCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href is not None:
                self.links.add(href)


def links_in(path: Path) -> set[str]:
    parser = LinkCollector()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.links


class StatusReportPathsTest(unittest.TestCase):
    def test_should_write_default_report_under_www(self) -> None:
        sections = [status_report.Section("Test status", status_report.STATUS_OK)]
        with (
            patch.object(sys, "argv", ["status_report.py"]),
            patch.object(status_report, "build_sections", return_value=sections),
            patch.object(Path, "mkdir", autospec=True) as mkdir,
            patch.object(Path, "write_text", autospec=True) as write_text,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            result = status_report.main()

        self.assertEqual(result, 0)
        mkdir.assert_called_once_with(ROOT / "www", parents=True, exist_ok=True)
        self.assertEqual(write_text.call_args.args[0], ROOT / "www" / "status-report.html")
        self.assertIn("HAP Workspace Status", write_text.call_args.args[1])
        self.assertIn('href="mac-software-audit.html"', write_text.call_args.args[1])
        self.assertEqual(write_text.call_args.kwargs, {"encoding": "utf-8"})

    def test_should_allow_an_explicit_output_path(self) -> None:
        sections = [status_report.Section("Test status", status_report.STATUS_OK)]
        sections[0].add(
            "Pre-backup maintenance", "No daily result available.",
            status_report.STATUS_WARN,
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "nested" / "custom.html"
            summary = "Upgraded 5 package(s); 1 update deferred."
            build_sections = Mock(return_value=sections)
            stdout = io.StringIO()
            with (
                patch.object(sys, "argv", [
                    "status_report.py", "--output", str(output),
                    "--homebrew-maintenance-status", "WARN",
                    "--homebrew-maintenance-summary", summary,
                ]),
                patch.object(status_report, "build_sections", build_sections),
                contextlib.redirect_stdout(stdout),
            ):
                result = status_report.main()

            self.assertEqual(result, 0)
            self.assertIn("HAP Workspace Status", output.read_text(encoding="utf-8"))
            self.assertIn("Pre-backup maintenance: No daily result available.", stdout.getvalue())
            self.assertNotIn("()", stdout.getvalue())
            build_sections.assert_called_once_with(
                output, maintenance_status="WARN", maintenance_summary=summary
            )

    def test_should_include_pre_backup_maintenance_result_in_homebrew_section(self) -> None:
        responses = [
            subprocess.CompletedProcess(["brew"], 0, "Homebrew 5.0.0\n"),
            subprocess.CompletedProcess(["brew"], 0, ""),
            subprocess.CompletedProcess(["brew"], 0, ""),
            subprocess.CompletedProcess(["brew"], 0, "node\n"),
        ]
        with patch.object(status_report, "run", side_effect=responses):
            section = status_report.get_brew_section(
                "WARN", "Upgraded 5 package(s); 1 update deferred."
            )

        row = next(row for row in section.rows if row.label == "Pre-backup maintenance")
        self.assertEqual(row.status, status_report.STATUS_WARN)
        self.assertEqual(row.value, "Upgraded 5 package(s); 1 update deferred.")
        rendered = status_report.render_html([section])
        self.assertIn("Pre-backup maintenance", rendered)
        self.assertIn("Upgraded 5 package(s); 1 update deferred.", rendered)
        self.assertNotIn("WARN: </span>", rendered)
        self.assertNotIn("()", rendered)

    def test_should_not_count_its_own_output_as_an_uncommitted_change(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "HAP"
            output = repo / "www" / "custom-report.html"
            source = repo / "notes.txt"
            output.parent.mkdir(parents=True)
            repo.mkdir(exist_ok=True)
            source.write_text("before\n", encoding="utf-8")
            output.write_text("before\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "add", "."],
                check=True,
            )
            subprocess.run(
                [
                    "git", "-C", str(repo), "-c", "user.name=Test",
                    "-c", "user.email=test@example.com", "commit", "-qm", "initial",
                ],
                check=True,
            )
            source.write_text("changed\n", encoding="utf-8")
            output.write_text("generated again\n", encoding="utf-8")

            with (
                patch.object(status_report, "PROJECTS_DIR", Path(directory)),
                patch.object(status_report, "TRACKED_REPOS", ["HAP"]),
            ):
                section = status_report.get_git_section(output)

        self.assertEqual(section.status, status_report.STATUS_WARN)
        self.assertEqual(section.rows[0].value, "main — 1 changed file(s) (no remote tracking)")
        self.assertEqual(section.rows[0].reason, "uncommitted changes")

    def test_should_link_home_and_architecture_to_their_new_locations(self) -> None:
        home_links = links_in(ROOT / "www" / "index.html")
        architecture_links = links_in(ROOT / "www" / "architecture.html")

        self.assertTrue({
            "architecture.html",
            "status-report.html",
            "status_report_backup.html",
            "mac-software-audit.html",
        }.issubset(home_links))
        self.assertTrue({
            "index.html",
            "architecture.html",
            "status-report.html",
            "status_report_backup.html",
        }.issubset(architecture_links))


class ApplicationsAuditTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory) / "Applications"
        self.root.mkdir()
        self.enterContext(patch.object(status_report, "APPLICATIONS_DIR", self.root))
        self.enterContext(patch.object(status_report.platform, "system", return_value="Darwin"))

    def app(self, name: str, version: str = "1.0", *, app_store: bool = False) -> Path:
        path = self.root / name
        contents = path / "Contents"
        contents.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))
        if app_store:
            receipt = contents / "_MASReceipt" / "receipt"
            receipt.parent.mkdir()
            receipt.touch()
        return path

    def audit(self, installed: list[dict], catalog: list[dict] | None) -> status_report.Section:
        brew = subprocess.CompletedProcess(["brew"], 0, json.dumps({"casks": installed}))
        curl = subprocess.CompletedProcess(["curl"], 0, json.dumps(catalog)) if catalog is not None else None
        with patch.object(status_report, "run", side_effect=[brew, curl]):
            return status_report.get_applications_section()

    def test_should_flag_registered_apps_that_are_missing_or_do_not_match(self) -> None:
        paths = {
            "appcleaner": self.app("AppCleaner.app", "3.7.0"),
            "bitwarden": self.app("Bitwarden.app", "2026.10.4", app_store=True),
            "different": self.app("Different.app", "1.2"),
            "missing": self.root / "Missing.app",
        }
        versions = {"appcleaner": "3.7", "bitwarden": "2026.11.0", "different": "1.0", "missing": "1.0"}
        installed = [{
            "token": token,
            "installed": versions[token],
            "artifacts": [{"app": [path.name], "target": str(path)}],
        } for token, path in paths.items()]

        section = self.audit(installed, installed)
        rows = {row.label: row for row in section.rows}
        self.assertEqual(rows["AppCleaner.app"].status, status_report.STATUS_OK)
        self.assertIn("App Store edition", rows["Bitwarden.app"].reason)
        self.assertIn("cask 2026.11.0, app 2026.10.4", rows["Bitwarden.app"].value)
        self.assertEqual(rows["Different.app"].status, status_report.STATUS_WARN)
        self.assertEqual(rows["Missing.app"].status, status_report.STATUS_ERROR)

    def test_should_distinguish_candidates_store_editions_and_vendor_installers(self) -> None:
        self.app("Gemini.app")
        self.app("Gemini.app/Contents/Nested Helper.app")
        self.app("CapCut.app", app_store=True)
        self.app("RealVNC/RealVNC Server.app")
        self.app("Other.app")
        vendor = {"token": "realvnc-connect", "name": ["RealVNC Connect"], "artifacts": [{"pkg": ["RealVNC.pkg"]}]}
        catalog = [
            {"token": "gemini", "artifacts": [{"app": ["Gemini 2.app"]}]},
            {"token": "google-gemini", "artifacts": [{"app": ["Gemini.app"]}]},
            {"token": "capcut", "artifacts": [{"app": ["CapCut.app"]}]},
            vendor,
        ]

        section = self.audit([vendor], catalog)
        rows = {row.label: row for row in section.rows}
        self.assertEqual(rows["Gemini.app"].value, "Cask available: google-gemini")
        self.assertEqual(rows["CapCut.app"].value, "App Store; cask alternative: capcut")
        self.assertIn("Vendor installer cask registered: realvnc-connect", rows["RealVNC/RealVNC Server.app"].value)
        self.assertEqual(rows["Other.app"].value, "No public cask match")
        self.assertFalse(any("Nested Helper" in label for label in rows))
        self.assertIn("1 app bundle(s)", rows["Cask coverage"].value)
        self.assertIn("Cask available: google-gemini", status_report.render_html([section]))

    def test_should_show_an_unavailable_or_invalid_catalog_without_claiming_no_matches(self) -> None:
        self.app("Unknown.app")
        for catalog in (None, [{"token": "invalid", "artifacts": [{"app": []}]}]):
            with self.subTest(catalog=catalog):
                section = self.audit([], catalog)
                rows = {row.label: row for row in section.rows}
                self.assertEqual(rows["Public cask catalog"].status, status_report.STATUS_WARN)
                self.assertEqual(rows["Unknown.app"].value, "Cask availability unknown")


class WebGitIgnoreTest(unittest.TestCase):
    def test_should_leave_www_content_visible_without_changing_other_ignores(self) -> None:
        web_paths = [
            "www/index.html",
            "www/architecture.html",
            "www/status-report.html",
            "www/status_report_backup.html",
            "www/nested/snapshot.log",
            "www/nested/snapshot.tmp",
            "www/logs/summary.html",
            "www/nested/venv/example",
            "www/nested/.env",
            "www/credentials/example.key",
        ]
        outside_paths = ["web-ignore-probe.log", "web-ignore-probe.tmp"]
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "--stdin"],
            cwd=ROOT,
            input="\n".join(web_paths + outside_paths) + "\n",
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(result.stdout.splitlines()), set(outside_paths))


if __name__ == "__main__":
    unittest.main()
