import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from scripts import bitwarden_read_test


class BitwardenReadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.exports = {
            "HAP_BWS_TEST_PROJECT_ID": "00000000-0000-4000-8000-000000000001",
            "HAP_BWS_TEST_SECRET_ID": "00000000-0000-4000-8000-000000000002",
            "HAP_BWS_SERVER_URL": "https://vault.bitwarden.eu",
            "OPENAI_API_KEY": "mock-unrelated-key",
        }
        self.response = {
            "id": self.exports["HAP_BWS_TEST_SECRET_ID"],
            "projectId": self.exports["HAP_BWS_TEST_PROJECT_ID"],
            "key": "HAP_READ_TEST",
            "value": "bitwsecret",
        }

    def run_check(self):
        replies = [
            subprocess.CompletedProcess([], 0, "mock-bws-token\n", ""),
            subprocess.CompletedProcess([], 0, json.dumps(self.response), ""),
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, self.exports, clear=True),
            patch.object(bitwarden_read_test.sys, "platform", "darwin"),
            patch.object(bitwarden_read_test.pwd, "getpwuid", return_value=SimpleNamespace(pw_name="bennyskov")),
            patch.object(type(bitwarden_read_test.BWS_CLI), "is_file", return_value=True),
            patch.object(os, "access", return_value=True),
            patch.object(subprocess, "run", side_effect=replies) as run,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            code = bitwarden_read_test.main()
        return code, stdout.getvalue(), stderr.getvalue(), run.call_args_list

    def test_exported_settings_select_one_read_without_forwarding_other_keys(self) -> None:
        code, stdout, stderr, commands = self.run_check()
        self.assertEqual((code, stdout, stderr), (
            0, "PASS: authenticated and decrypted the approved test secret.\n", "",
        ))
        self.assertEqual(len(commands), 2)
        command = commands[1]
        self.assertEqual(command.args[0][1:], [
            "secret", "get", self.exports["HAP_BWS_TEST_SECRET_ID"],
            "--output", "json", "--server-url", self.exports["HAP_BWS_SERVER_URL"],
        ])
        self.assertEqual(command.kwargs["env"], {
            "HOME": str(bitwarden_read_test.HOME),
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "BWS_ACCESS_TOKEN": "mock-bws-token",
        })
        self.assertNotIn("BWS_ACCESS_TOKEN", commands[0].kwargs["env"])

    def test_invalid_exports_stop_before_keychain_access(self) -> None:
        cases = (
            ("HAP_BWS_SERVER_URL", "https://invalid.example", "HAP_BWS_SERVER_URL"),
            ("HAP_BWS_TEST_SECRET_ID", "", "HAP_BWS_TEST_SECRET_ID"),
        )
        for name, value, message in cases:
            with self.subTest(export=name):
                with patch.dict(self.exports, {name: value}):
                    code, stdout, stderr, commands = self.run_check()
                self.assertEqual((code, stdout, commands), (1, "", []))
                self.assertIn(message, stderr)

    def test_marker_mismatch_reports_error_without_returned_value(self) -> None:
        self.response["value"] = "unexpected-mock-marker"
        code, stdout, stderr, _ = self.run_check()
        self.assertEqual((code, stdout, stderr), (
            1, "", "ERROR: Response did not match the approved test secret; no values displayed.\n",
        ))
