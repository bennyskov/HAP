import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from scripts import bitwarden_read_prod


class BitwardenProductionReadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.exports = {
            "HAP_BWS_PROD_PROJECT_ID": "00000000-0000-4000-8000-000000000001",
            "HAP_BWS_PROD_SECRET_ID": "00000000-0000-4000-8000-000000000002",
            "HAP_BWS_SERVER_URL": "https://vault.bitwarden.eu",
        }
        self.response = {
            "id": self.exports["HAP_BWS_PROD_SECRET_ID"],
            "projectId": self.exports["HAP_BWS_PROD_PROJECT_ID"],
            "key": "production-example",
            "value": "do-not-display",
        }

    def run_check(self):
        replies = [
            subprocess.CompletedProcess([], 0, "mock-production-token\n", ""),
            subprocess.CompletedProcess([], 0, json.dumps(self.response), ""),
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, self.exports, clear=True),
            patch.object(bitwarden_read_prod.sys, "platform", "darwin"),
            patch.object(bitwarden_read_prod.pwd, "getpwuid", return_value=SimpleNamespace(pw_name="bennyskov")),
            patch.object(type(bitwarden_read_prod.BWS_CLI), "is_file", return_value=True),
            patch.object(os, "access", return_value=True),
            patch.object(subprocess, "run", side_effect=replies) as run,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            code = bitwarden_read_prod.main()
        return code, stdout.getvalue(), stderr.getvalue(), run.call_args_list

    def test_should_read_selected_secret_without_exposing_production_value(self) -> None:
        code, stdout, stderr, commands = self.run_check()
        self.assertEqual((code, stdout, stderr), (
            0,
            "PASS: authenticated and read the selected production secret; identifiers matched.\n",
            "",
        ))
        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[1].kwargs["env"]["BWS_ACCESS_TOKEN"], "mock-production-token")
        self.assertNotIn("BWS_ACCESS_TOKEN_PROD", commands[1].kwargs["env"])
        self.assertNotIn("do-not-display", stdout + stderr)
        self.assertNotIn("production-example", stdout + stderr)

    def test_should_report_mismatched_identifiers_without_returning_values(self) -> None:
        self.response["projectId"] = "00000000-0000-4000-8000-000000000099"
        code, stdout, stderr, _ = self.run_check()
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn("projectId", stderr)
        self.assertNotIn("do-not-display", stderr)
        self.assertNotIn("production-example", stderr)
