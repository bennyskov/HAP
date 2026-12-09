import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import mac_software_audit as audit


class SoftwareAuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = {
            "schema": 1, "build": "A1",
            "sources": {"Applications": ["Browser.app", "<Other>.app"],
                        "Homebrew formulae": ["tool 2.0", "new 1.0"]},
            "errors": {}, "updates": [], "clues": [],
        }

    def test_should_compare_same_build_without_treating_upgrades_as_new_packages(self) -> None:
        baseline = {
            "schema": 1, "build": "A1", "errors": {},
            "sources": {"Applications": ["Browser.app"], "Homebrew formulae": ["tool 1.0"]},
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "baseline.json"
            path.write_text(json.dumps(baseline), encoding="utf-8")
            loaded, note = audit.load_baseline(path, self.snapshot)
        report = audit.render(self.snapshot, loaded, note)
        self.assertIn("tool 2.0 <small>— in baseline", report)
        self.assertIn("new 1.0 <small>— not in baseline", report)
        self.assertIn("&lt;Other&gt;.app <small>— not in baseline", report)

    def test_should_refuse_mismatched_or_invalid_baselines(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "baseline.json"
            path.write_text(json.dumps({"schema": 1, "build": "B1", "sources": {}, "errors": {}}))
            self.assertIsNone(audit.load_baseline(path, self.snapshot)[0])
            path.write_text("invalid json")
            self.assertIsNone(audit.load_baseline(path, self.snapshot)[0])
            path.unlink()
            self.assertIn("No fresh-install baseline", audit.load_baseline(path, self.snapshot)[1])

    def test_should_not_compare_failed_or_missing_baseline_sources(self) -> None:
        baseline = {"sources": {"Applications": []}, "errors": {"Applications": "unavailable"}}
        report = audit.render(self.snapshot, baseline, "partial baseline")
        self.assertEqual(report.count("comparison unavailable"), 2)
        self.assertNotIn("not in baseline", report)

    def test_should_not_overwrite_snapshot_and_should_report_incomplete_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "baseline.json"
            path.write_text("keep")
            with (patch.object(sys, "argv", ["audit", "--snapshot", str(path)]),
                  patch.object(audit, "collect", return_value=self.snapshot),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(audit.main(), 1)
            self.assertEqual(path.read_text(), "keep")
            path.unlink()
            self.snapshot["errors"]["Applications"] = "denied"
            with (patch.object(sys, "argv", ["audit", "--snapshot", str(path)]),
                  patch.object(audit, "collect", return_value=self.snapshot),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(audit.main(), 1)
            self.assertFalse(path.exists())

    def test_should_write_private_report_and_fail_on_probe_errors(self) -> None:
        self.snapshot["errors"]["Applications"] = "unavailable"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.html"
            with (patch.object(sys, "argv", ["audit", "--output", str(output),
                                              "--baseline", str(Path(directory) / "missing")]),
                  patch.object(audit, "collect", return_value=self.snapshot),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(audit.main(), 1)
            self.assertIn("Applications: unavailable", output.read_text())
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)

    def test_should_replace_a_report_symlink_without_modifying_its_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "existing"
            target.write_text("unchanged")
            output = root / "report.html"
            output.symlink_to(target)
            with (patch.object(sys, "argv", ["audit", "--output", str(output),
                                              "--baseline", str(root / "missing")]),
                  patch.object(audit, "collect", return_value=self.snapshot),
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(audit.main(), 0)
            self.assertEqual(target.read_text(), "unchanged")
            self.assertFalse(output.is_symlink())

    def test_should_not_descend_into_application_bundles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Example.app" / "Contents" / "Helper.app").mkdir(parents=True)
            (root / "Vendor" / "Other.app").mkdir(parents=True)
            self.assertEqual(audit.applications(root), ["Example.app", "Vendor/Other.app"])


if __name__ == "__main__":
    unittest.main()
