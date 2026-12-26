import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import call, patch

from src.daily_backup import archive_backup, main, time_machine
from src.status_report import Section, STATUS_ERROR, STATUS_OK, STATUS_WARN, render_html


class ArchiveTests(unittest.TestCase):
    def test_should_incrementally_copy_tree_without_deleting_old_entries_or_zips(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume = root / "source", root / "volume"
            source.mkdir()
            volume.mkdir()
            (source / ".skip").write_text("excluded")
            excluded_names = (
                ".Trashes", ".TemporaryItems", ".DocumentRevisions-V100", ".Spotlight-V100", ".fseventsd",
                "This is the new permanent path for photos",
                "This is the new permanent path for photos (backup)",
            )
            for name in excluded_names:
                excluded = source / name
                excluded.mkdir()
                os.mkfifo(excluded / "must-not-be-visited")
            (source / ".hidden").mkdir()
            (source / ".hidden" / ".nested").write_text("included")
            (source / ".hidden" / ".Trashes").mkdir()
            (source / "empty").mkdir()
            (source / "file").write_text("first")
            destination = volume / "archives"
            previous_zip = volume / "old.zip"
            previous_zip.write_bytes(b"retain")
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                first = archive_backup(source, destination, volume)
                (destination / "keep").write_text("retained")
                second = archive_backup(source, destination, volume)
                (source / "file").write_text("changed")
                third = archive_backup(source, destination, volume)
            self.assertEqual([first.status, second.status, third.status], [STATUS_OK] * 3)
            self.assertEqual({row.label: row.value for row in second.rows}["Copied entries"], "0")
            self.assertEqual({row.label: row.value for row in third.rows}["Copied entries"], "1")
            self.assertEqual((destination / "file").read_text(), "changed")
            self.assertEqual((destination / ".hidden" / ".nested").read_text(), "included")
            self.assertTrue((destination / ".hidden" / ".Trashes").is_dir())
            self.assertTrue((destination / "empty").is_dir())
            self.assertFalse((destination / ".skip").exists())
            for name in excluded_names:
                self.assertFalse((destination / name).exists())
            self.assertEqual((destination / "keep").read_text(), "retained")
            self.assertEqual(previous_zip.read_bytes(), b"retain")

    def test_should_preserve_symlinks_without_following_them(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume = root / "source", root / "volume"
            source.mkdir()
            volume.mkdir()
            outside = root / "outside"
            outside.mkdir()
            (outside / "private").write_text("outside")
            (source / "directory-link").symlink_to(outside, target_is_directory=True)
            (source / "file-link").symlink_to(outside / "private")
            destination = volume / "archives"
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                result = archive_backup(source, destination, volume)
            self.assertEqual(result.status, STATUS_OK)
            for name, target in (("directory-link", outside), ("file-link", outside / "private")):
                self.assertTrue((destination / name).is_symlink())
                self.assertEqual(os.readlink(destination / name), str(target))
            (source / "file-link").unlink()
            (source / "file-link").symlink_to(outside / "new")
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                result = archive_backup(source, destination, volume)
            self.assertEqual(result.status, STATUS_OK)
            self.assertEqual(os.readlink(destination / "file-link"), str(outside / "new"))

    def test_should_report_special_files_without_deleting_previous_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume = root / "source", root / "volume"
            source.mkdir()
            volume.mkdir()
            destination = volume / "archives"
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                self.assertEqual(archive_backup(source, destination, volume).status, STATUS_OK)
                (destination / "previous").write_text("keep")
                os.mkfifo(source / "pipe")
                self.assertEqual(archive_backup(source, destination, volume).status, STATUS_ERROR)
            self.assertEqual((destination / "previous").read_text(), "keep")

    def test_should_reject_symlinked_destination_parent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume, outside = root / "source", root / "volume", root / "outside"
            source.mkdir()
            volume.mkdir()
            outside.mkdir()
            (source / "folder").mkdir()
            (source / "folder" / "file").write_text("secret")
            destination = volume / "copy"
            destination.mkdir()
            (destination / "folder").symlink_to(outside, target_is_directory=True)
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                result = archive_backup(source, destination, volume)
            self.assertEqual(result.status, STATUS_ERROR)
            self.assertFalse((outside / "file").exists())

    def test_should_keep_previous_file_if_replacement_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume = root / "source", root / "volume"
            source.mkdir()
            volume.mkdir()
            destination = volume / "copy"
            (source / "file").write_text("original")
            with patch("src.daily_backup.os.path.ismount", return_value=True):
                self.assertEqual(archive_backup(source, destination, volume).status, STATUS_OK)
                (source / "file").write_text("changed")
                with patch("src.daily_backup.os.replace", side_effect=OSError("disk error")):
                    result = archive_backup(source, destination, volume)
            self.assertEqual(result.status, STATUS_ERROR)
            self.assertEqual((destination / "file").read_text(), "original")

    def test_should_not_create_archive_when_volume_is_unmounted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, volume = root / "source", root / "volume"
            source.mkdir()
            volume.mkdir()
            destination = volume / "archives"
            with patch("src.daily_backup.os.path.ismount", return_value=False):
                result = archive_backup(source, destination, volume)
            self.assertEqual((result.status, destination.exists()), (STATUS_ERROR, False))


class TimeMachineTests(unittest.TestCase):
    def test_should_check_destination_running_state_and_recent_backup_without_starting(self) -> None:
        latest = datetime.now().strftime("/backup/%Y-%m-%d-%H%M%S.backup")
        with patch("src.daily_backup._tmutil", side_effect=[
            "destination", "Running = 1; BackupPhase = Copying;", latest,
        ]) as command:
            result = time_machine()
        self.assertEqual(command.call_args_list, [call("destinationinfo"), call("status"), call("latestbackup")])
        self.assertEqual(result.status, STATUS_WARN)
        self.assertTrue(any(row.label == "Current state" and "Running" in row.value for row in result.rows))

    def test_should_report_destination_failure_and_still_check_status(self) -> None:
        with patch("src.daily_backup._tmutil", side_effect=[
            RuntimeError("not authorized"), "Running = 0;", "/Volumes/backup/previous",
        ]) as command:
            result = time_machine()
        self.assertEqual((result.status, command.call_count), (STATUS_ERROR, 3))

    def test_should_reject_unknown_status(self) -> None:
        with patch("src.daily_backup._tmutil", side_effect=["destination", "unknown output", RuntimeError("no backup")]) as command:
            result = time_machine()
        self.assertEqual(command.call_args_list, [call("destinationinfo"), call("status"), call("latestbackup")])
        self.assertEqual(result.status, STATUS_ERROR)

    def test_should_warn_when_latest_backup_is_old_or_unparseable(self) -> None:
        old = (datetime.now() - timedelta(days=3)).strftime("/backup/%Y-%m-%d-%H%M%S.backup")
        for latest in (old, "/backup/unknown"):
            with self.subTest(latest=latest), patch(
                "src.daily_backup._tmutil", side_effect=["destination", "Running = 0;", latest]
            ):
                self.assertEqual(time_machine().status, STATUS_WARN)

    def test_should_verify_an_accessible_sample_in_latest_backup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo = root / "repo"
            latest = root / datetime.now().strftime("%Y-%m-%d-%H%M%S.backup")
            sample = latest / repo.relative_to("/") / "src" / "status_report.py"
            sample.parent.mkdir(parents=True)
            sample.write_text("sample")
            with patch("src.daily_backup.REPO_ROOT", repo), patch(
                "src.daily_backup._tmutil", side_effect=["destination", "Running = 0;", str(latest), ""]
            ) as command:
                result = time_machine()
            self.assertEqual(result.status, STATUS_OK)
            self.assertEqual(command.call_args_list[-1], call("verifychecksums", str(sample)))
            self.assertEqual({row.label: row.value for row in result.rows}["Sample file verification"], "Checksum verified")

    def test_should_warn_when_sample_checksum_verification_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo = root / "repo"
            latest = root / datetime.now().strftime("%Y-%m-%d-%H%M%S.backup")
            sample = latest / repo.relative_to("/") / "src" / "status_report.py"
            sample.parent.mkdir(parents=True)
            sample.write_text("sample")
            with patch("src.daily_backup.REPO_ROOT", repo), patch(
                "src.daily_backup._tmutil",
                side_effect=["destination", "Running = 0;", str(latest), RuntimeError("checksum failed")],
            ):
                result = time_machine()
            self.assertEqual(result.status, STATUS_WARN)
            self.assertTrue(any("checksum failed" in row.value for row in result.rows))

    def test_should_surface_actual_command_failure(self) -> None:
        failure = subprocess.CompletedProcess(["tmutil"], 1, "", "not authorized")
        with patch("src.daily_backup.subprocess.run", return_value=failure) as command:
            result = time_machine()
        self.assertEqual(result.status, STATUS_ERROR)
        self.assertEqual(command.call_args_list[0].args[0], ["/usr/bin/tmutil", "destinationinfo"])


class BackupDashboardTests(unittest.TestCase):
    def test_should_write_default_backup_dashboard_under_www(self) -> None:
        output = Path(__file__).resolve().parent.parent / "www" / "status_report_backup.html"
        with (
            patch("src.daily_backup.sys.platform", "darwin"),
            patch("src.daily_backup.os.geteuid", return_value=501),
            patch("src.daily_backup.time_machine", return_value=Section("Time Machine", STATUS_WARN)),
            patch.object(Path, "mkdir", autospec=True) as mkdir,
            patch.object(Path, "write_text", autospec=True) as write_text,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            result = main(["--status-only"])

        self.assertEqual(result, 0)
        mkdir.assert_called_once_with(output.parent, parents=True, exist_ok=True)
        self.assertEqual(write_text.call_args.args[0], output)
        self.assertIn("HAP Daily Backup Status", write_text.call_args.args[1])
        self.assertEqual(write_text.call_args.kwargs, {"encoding": "utf-8"})

    def test_should_generate_error_dashboard_and_continue_archive_after_time_machine_failure(self) -> None:
        failure = Section("Time Machine", STATUS_OK)
        failure.add("Manual start", "<denied>", STATUS_ERROR, "Not authorized")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "status_report_backup.html"
            with patch("src.daily_backup.sys.platform", "darwin"), \
                    patch("src.daily_backup.time_machine", return_value=failure) as tm, \
                    patch("src.daily_backup.archive_backup", return_value=Section("Archive", STATUS_OK)) as archive, \
                    contextlib.redirect_stdout(io.StringIO()):
                result = main(["--output", str(output)])
            dashboard = output.read_text()
        self.assertEqual(result, 1)
        tm.assert_called_once_with()
        archive.assert_called_once()
        self.assertIn("HAP Daily Backup Status", dashboard)
        self.assertIn("&lt;denied&gt;", dashboard)
        self.assertIn("ERROR", dashboard)

    def test_should_keep_existing_workspace_dashboard_defaults(self) -> None:
        dashboard = render_html([Section("Example", STATUS_OK)])
        self.assertIn("<title>HAP Status Report</title>", dashboard)
        self.assertIn("<h1>HAP Workspace Status</h1>", dashboard)

    def test_should_report_archive_failure_after_writing_dashboard(self) -> None:
        archive_failure = Section("Archive", STATUS_ERROR)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.html"
            with patch("src.daily_backup.sys.platform", "darwin"), \
                    patch("src.daily_backup.os.geteuid", return_value=501), \
                    patch("src.daily_backup.time_machine", return_value=Section("Time Machine", STATUS_OK)), \
                    patch("src.daily_backup.archive_backup", return_value=archive_failure), \
                    contextlib.redirect_stdout(io.StringIO()):
                result = main(["--output", str(output)])
            self.assertTrue(output.is_file())
        self.assertEqual(result, 1)

    def test_should_succeed_after_successful_archive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.html"
            with patch("src.daily_backup.sys.platform", "darwin"), \
                    patch("src.daily_backup.os.geteuid", return_value=501), \
                    patch("src.daily_backup.time_machine", return_value=Section("Time Machine", STATUS_WARN)), \
                    patch("src.daily_backup.archive_backup", return_value=Section("Archive", STATUS_OK)), \
                    contextlib.redirect_stdout(io.StringIO()):
                result = main(["--output", str(output)])
        self.assertEqual(result, 0)

    def test_should_not_start_or_copy_when_cli_requests_status_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "status_report_backup.html"
            with patch("src.daily_backup.sys.platform", "darwin"), \
                    patch("src.daily_backup.time_machine", return_value=Section("Time Machine", STATUS_WARN)) as tm, \
                    patch("src.daily_backup.archive_backup") as archive, \
                    contextlib.redirect_stdout(io.StringIO()):
                result = main(["--status-only", "--output", str(output)])
            self.assertTrue(output.is_file())
        self.assertEqual(result, 0)
        tm.assert_called_once_with()
        archive.assert_not_called()


if __name__ == "__main__":
    unittest.main()
