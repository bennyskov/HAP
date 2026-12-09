import copy
import json
import stat
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import outlook_cleanup


def _valid_config() -> dict:
    return {
        "version": 1,
        "max_scan_messages": 100,
        "max_moves_per_mailbox": 50,
        "protection": {
            "keep_unread": True,
            "keep_flagged": True,
            "keep_attachments": True,
            "sender_addresses": [],
            "sender_domains": [],
        },
        "mailboxes": [
            {
                "id": "me",
                "ortie_account": "benny",
                "enabled": True,
                "unattended_ok": False,
                "rules": [
                    {
                        "id": "r1",
                        "enabled": True,
                        "kind": "messages",
                        "source_folder": "DSV",
                        "destination_folder": "HAP Cleanup/DSV",
                        "match": {
                            "min_age_days": 365,
                            "match_all": True,
                            "sender_addresses": [],
                            "sender_domains": [],
                            "subject_contains": [],
                            "subject_not_contains": [],
                        },
                    }
                ],
            }
        ],
    }


class ValidateConfigTests(unittest.TestCase):
    def test_accepts_the_shipped_template(self) -> None:
        template = json.loads(
            (Path(__file__).resolve().parents[1] / "config" / "hap_outlook_cleanup.json")
            .read_text(encoding="utf-8")
        )
        outlook_cleanup.validate_config(template)  # must not raise

    def test_accepts_a_minimal_valid_config(self) -> None:
        outlook_cleanup.validate_config(_valid_config())  # must not raise

    def test_rejects_unknown_top_level_key(self) -> None:
        config = _valid_config()
        config["unexpected"] = True
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_duplicate_mailbox_id(self) -> None:
        config = _valid_config()
        config["mailboxes"].append(copy.deepcopy(config["mailboxes"][0]))
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_duplicate_rule_id(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"].append(copy.deepcopy(config["mailboxes"][0]["rules"][0]))
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_mailbox_without_ortie_account(self) -> None:
        config = _valid_config()
        del config["mailboxes"][0]["ortie_account"]
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_mailbox_without_unattended_ok(self) -> None:
        config = _valid_config()
        del config["mailboxes"][0]["unattended_ok"]
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_non_boolean_unattended_ok(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["unattended_ok"] = "true"
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_match_all_combined_with_a_filter(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["match"]["sender_domains"] = ["example.com"]
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_rule_with_no_positive_filter_and_match_all_false(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["match"]["match_all"] = False
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_destination_outside_hap_cleanup(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["destination_folder"] = "Archive/DSV"
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_multi_segment_top_level_source(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["source_folder"] = "DSV/Old"
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_accepts_inbox_subfolder_source(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["source_folder"] = "inbox/Receipts"
        outlook_cleanup.validate_config(config)  # must not raise

    def test_rejects_unknown_rule_kind(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["kind"] = "bogus"
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_accepts_an_empty_folders_rule(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"].append({
            "id": "consolidate-empty-folders", "enabled": True, "kind": "empty_folders",
            "source_folder": "*", "destination_folder": "HAP Cleanup",
            "delete_emptied_destination_subfolders": False,
        })
        outlook_cleanup.validate_config(config)  # must not raise

    def test_rejects_an_empty_folders_rule_without_delete_emptied_destination_subfolders(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"].append({
            "id": "consolidate-empty-folders", "enabled": True, "kind": "empty_folders",
            "source_folder": "*", "destination_folder": "HAP Cleanup",
        })
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_an_empty_folders_rule_with_a_match_object(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"].append({
            "id": "consolidate-empty-folders", "enabled": True, "kind": "empty_folders",
            "source_folder": "*", "destination_folder": "HAP Cleanup",
            "delete_emptied_destination_subfolders": False,
            "match": {
                "min_age_days": 1, "match_all": True,
                "sender_addresses": [], "sender_domains": [],
                "subject_contains": [], "subject_not_contains": [],
            },
        })
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_an_empty_folders_rule_with_a_named_source(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"].append({
            "id": "consolidate-empty-folders", "enabled": True, "kind": "empty_folders",
            "source_folder": "DSV", "destination_folder": "HAP Cleanup",
            "delete_emptied_destination_subfolders": False,
        })
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)

    def test_rejects_invalid_sender_address(self) -> None:
        config = _valid_config()
        config["mailboxes"][0]["rules"][0]["match"]["match_all"] = False
        config["mailboxes"][0]["rules"][0]["match"]["sender_addresses"] = ["not-an-address"]
        with self.assertRaises(outlook_cleanup.ConfigError):
            outlook_cleanup.validate_config(config)


class RuleMatchesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.run_time = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.match_all = {
            "min_age_days": 365, "match_all": True,
            "sender_addresses": [], "sender_domains": [],
            "subject_contains": [], "subject_not_contains": [],
        }

    def test_match_all_true_when_old_enough(self) -> None:
        message = {"receivedDateTime": "2025-01-01T00:00:00Z", "subject": "anything"}
        self.assertTrue(outlook_cleanup.rule_matches(message, self.match_all, self.run_time))

    def test_match_all_false_when_too_young(self) -> None:
        message = {"receivedDateTime": "2026-06-01T00:00:00Z", "subject": "anything"}
        self.assertFalse(outlook_cleanup.rule_matches(message, self.match_all, self.run_time))

    def test_subject_not_contains_excludes_even_under_match_all(self) -> None:
        match = {**self.match_all, "subject_not_contains": ["security"]}
        message = {"receivedDateTime": "2025-01-01T00:00:00Z", "subject": "Security alert"}
        self.assertFalse(outlook_cleanup.rule_matches(message, match, self.run_time))

    def test_sender_domain_match_when_match_all_false(self) -> None:
        match = {**self.match_all, "match_all": False, "sender_domains": ["news.example.com"]}
        message = {
            "receivedDateTime": "2025-01-01T00:00:00Z", "subject": "x",
            "from": {"emailAddress": {"address": "offers@news.example.com"}},
        }
        self.assertTrue(outlook_cleanup.rule_matches(message, match, self.run_time))

    def test_no_positive_hit_when_match_all_false(self) -> None:
        match = {**self.match_all, "match_all": False, "sender_domains": ["news.example.com"]}
        message = {
            "receivedDateTime": "2025-01-01T00:00:00Z", "subject": "x",
            "from": {"emailAddress": {"address": "someone@other.example.com"}},
        }
        self.assertFalse(outlook_cleanup.rule_matches(message, match, self.run_time))


class ProtectionReasonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.run_time = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.protection = {
            "keep_unread": True, "keep_flagged": True, "keep_attachments": True,
            "sender_addresses": [], "sender_domains": [],
        }
        self.clean_message = {
            "receivedDateTime": "2025-01-01T00:00:00Z",
            "isRead": True, "hasAttachments": False, "flag": {"flagStatus": "notFlagged"},
            "from": {"emailAddress": {"address": "someone@example.com"}},
        }

    def test_none_for_a_clean_old_read_message(self) -> None:
        self.assertIsNone(outlook_cleanup.protection_reason(self.clean_message, self.protection, self.run_time))

    def test_flags_unread(self) -> None:
        message = {**self.clean_message, "isRead": False}
        self.assertEqual(outlook_cleanup.protection_reason(message, self.protection, self.run_time), "unread")

    def test_flags_flagged(self) -> None:
        message = {**self.clean_message, "flag": {"flagStatus": "flagged"}}
        self.assertEqual(outlook_cleanup.protection_reason(message, self.protection, self.run_time), "flagged")

    def test_flags_attachments(self) -> None:
        message = {**self.clean_message, "hasAttachments": True}
        self.assertEqual(outlook_cleanup.protection_reason(message, self.protection, self.run_time), "has-attachments")

    def test_flags_protected_sender_domain(self) -> None:
        protection = {**self.protection, "sender_domains": ["example.com"]}
        self.assertEqual(
            outlook_cleanup.protection_reason(self.clean_message, protection, self.run_time),
            "protected-sender-domain",
        )

    def test_flags_future_received_date(self) -> None:
        message = {**self.clean_message, "receivedDateTime": "2027-01-01T00:00:00Z"}
        self.assertEqual(
            outlook_cleanup.protection_reason(message, self.protection, self.run_time),
            "missing-or-future-received-date",
        )


class FolderIndexTests(unittest.TestCase):
    def test_resolve_top_returns_the_unique_match(self) -> None:
        index = outlook_cleanup.FolderIndex(by_name={"dsv": [{"id": "f1", "displayName": "DSV"}]})
        self.assertEqual(index.resolve_top("DSV")["id"], "f1")

    def test_resolve_top_raises_when_ambiguous(self) -> None:
        index = outlook_cleanup.FolderIndex(by_name={"dsv": [{"id": "f1"}, {"id": "f2"}]})
        with self.assertRaises(outlook_cleanup.FolderError):
            index.resolve_top("DSV")

    def test_resolve_top_raises_when_missing(self) -> None:
        index = outlook_cleanup.FolderIndex()
        with self.assertRaises(outlook_cleanup.FolderError):
            index.resolve_top("Nope")

    def test_is_reserved_by_well_known_id_or_display_name(self) -> None:
        index = outlook_cleanup.FolderIndex(well_known_ids={"wk1"})
        self.assertTrue(index.is_reserved({"id": "wk1"}, "Drafts"))
        self.assertTrue(index.is_reserved({"id": "other"}, "Conversation History"))
        self.assertFalse(index.is_reserved({"id": "other"}, "DSV"))

    def test_is_reserved_by_inbox_id(self) -> None:
        index = outlook_cleanup.FolderIndex(inbox_id="inbox1")
        self.assertTrue(index.is_reserved({"id": "inbox1"}, "Inbox"))
        self.assertFalse(index.is_reserved({"id": "other"}, "Inbox"))


class ResolveMessageSourceFoldersTests(unittest.TestCase):
    def test_wildcard_returns_every_eligible_top_level_folder(self) -> None:
        inbox = {"id": "f1", "displayName": "Inbox"}
        dsv = {"id": "f2", "displayName": "DSV"}
        drafts = {"id": "wk1", "displayName": "Drafts"}
        hap_cleanup = {"id": "f3", "displayName": "HAP Cleanup"}
        index = outlook_cleanup.FolderIndex(folders=[inbox, dsv, drafts, hap_cleanup], well_known_ids={"wk1"})
        rule = {"source_folder": "*"}

        folders = outlook_cleanup.resolve_message_source_folders("token", index, rule, {"hap cleanup"})

        self.assertEqual({f["id"] for f in folders}, {"f1", "f2"})

    @patch("scripts.outlook_cleanup.resolve_source_folder")
    def test_named_source_resolves_to_exactly_one_folder(self, resolve_source) -> None:
        resolve_source.return_value = {"id": "f2", "displayName": "DSV"}
        index = outlook_cleanup.FolderIndex()
        rule = {"source_folder": "DSV"}

        folders = outlook_cleanup.resolve_message_source_folders("token", index, rule, set())

        self.assertEqual(folders, [{"id": "f2", "displayName": "DSV"}])
        resolve_source.assert_called_once_with("token", index, "DSV")


class EmptyFolderDiscoveryTests(unittest.TestCase):
    def test_is_empty_folder_requires_zero_items_and_zero_children(self) -> None:
        self.assertTrue(outlook_cleanup.is_empty_folder({"childFolderCount": 0, "totalItemCount": 0}))
        self.assertFalse(outlook_cleanup.is_empty_folder({"childFolderCount": 0, "totalItemCount": 1}))
        self.assertFalse(outlook_cleanup.is_empty_folder({"childFolderCount": 1, "totalItemCount": 0}))

    def test_finds_empty_top_level_folders_excluding_reserved_inbox_and_destinations(self) -> None:
        empty_leftover = {"id": "f1", "displayName": "OldProject", "childFolderCount": 0, "totalItemCount": 0}
        non_empty = {"id": "f2", "displayName": "Mjolner", "childFolderCount": 0, "totalItemCount": 5}
        reserved_drafts = {"id": "wk1", "displayName": "Drafts", "childFolderCount": 0, "totalItemCount": 0}
        inbox_folder = {"id": "inbox1", "displayName": "Inbox", "childFolderCount": 2, "totalItemCount": 0}
        hap_cleanup_itself = {"id": "dest1", "displayName": "HAP Cleanup", "childFolderCount": 0, "totalItemCount": 0}
        index = outlook_cleanup.FolderIndex(
            folders=[empty_leftover, non_empty, reserved_drafts, inbox_folder, hap_cleanup_itself],
            well_known_ids={"wk1"}, inbox_id="inbox1",
        )

        candidates = outlook_cleanup.find_empty_top_level_folders(index, {"hap cleanup"})

        self.assertEqual([f["id"] for f in candidates], ["f1"])

    def test_excludes_a_folder_literally_named_junk_even_without_a_well_known_id_match(self) -> None:
        # Regression: on a real mailbox, Graph's well-known "junkemail" path
        # resolved to a different, Danish-localized folder, while a
        # separate, non-well-known folder was literally named "Junk".
        empty_leftover = {"id": "f1", "displayName": "OldProject", "childFolderCount": 0, "totalItemCount": 0}
        stray_junk = {"id": "f2", "displayName": "Junk", "childFolderCount": 0, "totalItemCount": 0}
        index = outlook_cleanup.FolderIndex(folders=[empty_leftover, stray_junk])

        candidates = outlook_cleanup.find_empty_top_level_folders(index, set())

        self.assertEqual([f["id"] for f in candidates], ["f1"])

    def test_protected_destination_names_collects_every_path_segment(self) -> None:
        mailbox = {"rules": [
            {"destination_folder": "HAP Cleanup/DSV"},
            {"destination_folder": "HAP Cleanup/Hetzner"},
        ]}

        self.assertEqual(
            outlook_cleanup.protected_destination_names(mailbox),
            {"hap cleanup", "dsv", "hetzner"},
        )

    def test_find_emptied_source_folders_finds_only_protected_empty_folders(self) -> None:
        # Regression: once a "messages" rule has moved every message out of
        # its own named source folder ("zanox"), that top-level folder is
        # now empty, protected from being swept into HAP Cleanup (it would
        # collide with the already-existing HAP Cleanup/zanox), and so is
        # otherwise left behind as an orphaned empty shell forever.
        emptied_zanox = {"id": "f1", "displayName": "zanox", "childFolderCount": 0, "totalItemCount": 0}
        still_has_mail = {"id": "f2", "displayName": "Hetzner", "childFolderCount": 0, "totalItemCount": 5}
        hap_cleanup_root = {"id": "f3", "displayName": "HAP Cleanup", "childFolderCount": 0, "totalItemCount": 0}
        unrelated = {"id": "f4", "displayName": "POP", "childFolderCount": 0, "totalItemCount": 0}
        index = outlook_cleanup.FolderIndex(
            folders=[emptied_zanox, still_has_mail, hap_cleanup_root, unrelated],
        )
        protected = {"hap cleanup", "zanox", "hetzner"}

        candidates = outlook_cleanup.find_emptied_source_folders(index, protected, ever_had_content={"f1"})

        self.assertEqual([f["id"] for f in candidates], ["f1"])

    def test_find_emptied_source_folders_excludes_a_folder_never_observed_non_empty(self) -> None:
        # Regression: a destination-name-colliding folder that is empty but
        # was never recorded as having held content (e.g. created fresh
        # this same run) must not be treated as "emptied" and deleted -
        # Graph exposes no creation timestamp to otherwise tell these apart.
        fresh_folder = {"id": "f1", "displayName": "zanox", "childFolderCount": 0, "totalItemCount": 0}
        index = outlook_cleanup.FolderIndex(folders=[fresh_folder])
        protected = {"hap cleanup", "zanox"}

        candidates = outlook_cleanup.find_emptied_source_folders(index, protected, ever_had_content=set())

        self.assertEqual(candidates, [])

    def test_excludes_a_now_empty_folder_that_shares_a_destination_subfolder_name(self) -> None:
        # Regression: once a message rule has emptied the top-level "DSV"
        # folder it was cleaning, the empty_folders rule must not also move
        # that now-empty "DSV" folder - it would collide with the existing
        # "HAP Cleanup/DSV" that already holds the moved messages.
        now_empty_dsv = {"id": "f1", "displayName": "DSV", "childFolderCount": 0, "totalItemCount": 0}
        unrelated_empty = {"id": "f2", "displayName": "POP", "childFolderCount": 0, "totalItemCount": 0}
        index = outlook_cleanup.FolderIndex(folders=[now_empty_dsv, unrelated_empty])
        protected = {"hap cleanup", "dsv"}

        candidates = outlook_cleanup.find_empty_top_level_folders(index, protected)

        self.assertEqual([f["id"] for f in candidates], ["f2"])

    @patch("scripts.outlook_cleanup.urllib.request.urlopen")
    def test_move_folder_posts_destination_id(self, urlopen) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"id": "f1", "parentFolderId": "dest1"}).encode("utf-8")
        urlopen.return_value = response

        result = outlook_cleanup.move_folder("token", "f1", "dest1")

        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/mailFolders/f1/move"))
        self.assertEqual(json.loads(request.data), {"destinationId": "dest1"})
        self.assertEqual(result["parentFolderId"], "dest1")

    @patch("scripts.outlook_cleanup.urllib.request.urlopen")
    def test_delete_folder_sends_a_delete_request(self, urlopen) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b""  # 204 No Content
        urlopen.return_value = response

        outlook_cleanup.delete_folder("token", "f1")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "DELETE")
        self.assertTrue(request.full_url.endswith("/mailFolders/f1"))

    @patch("scripts.outlook_cleanup.record_folder_history")
    @patch("scripts.outlook_cleanup.list_child_folders")
    def test_find_empty_destination_children_filters_to_empty_ones_only(self, list_children, record_history) -> None:
        empty_child = {"id": "c1", "displayName": "DSV", "childFolderCount": 0, "totalItemCount": 0}
        non_empty_child = {"id": "c2", "displayName": "Hetzner", "childFolderCount": 0, "totalItemCount": 3}
        list_children.return_value = [empty_child, non_empty_child]

        candidates = outlook_cleanup.find_empty_destination_children(
            "token", "dst1", "me", ever_had_content={"c1"},
        )

        self.assertEqual([f["id"] for f in candidates], ["c1"])
        list_children.assert_called_once_with("token", "dst1")
        record_history.assert_called_once_with("me", [empty_child, non_empty_child])

    @patch("scripts.outlook_cleanup.record_folder_history")
    @patch("scripts.outlook_cleanup.list_child_folders")
    def test_find_empty_destination_children_excludes_a_folder_never_observed_non_empty(
        self, list_children, record_history,
    ) -> None:
        # Regression: a destination child that is empty but was never
        # recorded as having held content (e.g. just created this run by
        # ensure_destination_folder) must not be deleted.
        fresh_child = {"id": "c1", "displayName": "5yearsOld", "childFolderCount": 0, "totalItemCount": 0}
        list_children.return_value = [fresh_child]

        candidates = outlook_cleanup.find_empty_destination_children(
            "token", "dst1", "me", ever_had_content=set(),
        )

        self.assertEqual(candidates, [])


class EnsureDestinationFolderTests(unittest.TestCase):
    @patch("scripts.outlook_cleanup.create_child_folder")
    @patch("scripts.outlook_cleanup.create_top_level_folder")
    @patch("scripts.outlook_cleanup.fetch_child_folders")
    def test_creates_missing_top_and_child_folders(self, fetch_children, create_top, create_child) -> None:
        index = outlook_cleanup.FolderIndex()
        create_top.return_value = {"id": "top1", "displayName": "HAP Cleanup"}
        fetch_children.return_value = {}
        create_child.return_value = {"id": "child1", "displayName": "DSV"}

        folder, created = outlook_cleanup.ensure_destination_folder("token", index, "HAP Cleanup/DSV")

        self.assertEqual(folder["id"], "child1")
        self.assertEqual(created, ["HAP Cleanup", "HAP Cleanup/DSV"])
        create_top.assert_called_once_with("token", "HAP Cleanup")
        create_child.assert_called_once_with("token", "top1", "DSV")
        self.assertEqual(index.by_name["hap cleanup"], [{"id": "top1", "displayName": "HAP Cleanup"}])

    @patch("scripts.outlook_cleanup.create_child_folder")
    @patch("scripts.outlook_cleanup.create_top_level_folder")
    @patch("scripts.outlook_cleanup.fetch_child_folders")
    def test_reuses_existing_folders_without_creating(self, fetch_children, create_top, create_child) -> None:
        index = outlook_cleanup.FolderIndex(by_name={"hap cleanup": [{"id": "top1"}]})
        fetch_children.return_value = {"dsv": [{"id": "child1"}]}

        folder, created = outlook_cleanup.ensure_destination_folder("token", index, "HAP Cleanup/DSV")

        self.assertEqual(folder["id"], "child1")
        self.assertEqual(created, [])
        create_top.assert_not_called()
        create_child.assert_not_called()

    @patch("scripts.outlook_cleanup.create_top_level_folder")
    def test_refuses_to_create_when_top_name_is_ambiguous(self, create_top) -> None:
        index = outlook_cleanup.FolderIndex(by_name={"hap cleanup": [{"id": "top1"}, {"id": "top2"}]})

        with self.assertRaises(outlook_cleanup.FolderError):
            outlook_cleanup.ensure_destination_folder("token", index, "HAP Cleanup/DSV")
        create_top.assert_not_called()


class ConfigureCommandTests(unittest.TestCase):
    def test_creates_private_file_from_template_with_owner_only_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "nested" / "config.local.json"
            outlook_cleanup.configure(config_path)
            self.assertTrue(config_path.is_file())
            self.assertEqual(stat.S_IMODE(config_path.stat().st_mode), 0o600)
            outlook_cleanup.load_config(config_path)  # must still validate

    def test_never_overwrites_an_existing_private_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.local.json"
            config_path.write_text(json.dumps(_valid_config()), encoding="utf-8")
            config_path.chmod(0o600)
            original = config_path.read_text(encoding="utf-8")
            outlook_cleanup.configure(config_path)
            self.assertEqual(config_path.read_text(encoding="utf-8"), original)


class OrtieTokenTests(unittest.TestCase):
    @patch("scripts.outlook_cleanup.subprocess.run")
    def test_returns_the_stripped_token_on_success(self, run) -> None:
        run.return_value = MagicMock(stdout="  abc123\n", returncode=0)
        self.assertEqual(outlook_cleanup.ortie_token("benny"), "abc123")

    @patch("scripts.outlook_cleanup.subprocess.run", side_effect=FileNotFoundError())
    def test_raises_graph_error_when_ortie_binary_is_missing(self, run) -> None:
        with self.assertRaises(outlook_cleanup.GraphError):
            outlook_cleanup.ortie_token("benny")

    @patch("scripts.outlook_cleanup.subprocess.run")
    def test_raises_graph_error_on_empty_token(self, run) -> None:
        run.return_value = MagicMock(stdout="   \n", returncode=0)
        with self.assertRaises(outlook_cleanup.GraphError):
            outlook_cleanup.ortie_token("benny")


class GraphIOTests(unittest.TestCase):
    @patch("scripts.outlook_cleanup.urllib.request.urlopen")
    def test_graph_get_all_follows_pagination(self, urlopen) -> None:
        page1 = MagicMock()
        page1.__enter__.return_value = page1
        page1.read.return_value = json.dumps({
            "value": [{"id": "1"}, {"id": "2"}],
            "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/messages?$skip=2",
        }).encode("utf-8")
        page2 = MagicMock()
        page2.__enter__.return_value = page2
        page2.read.return_value = json.dumps({"value": [{"id": "3"}]}).encode("utf-8")
        urlopen.side_effect = [page1, page2]

        results = outlook_cleanup.graph_get_all("token", "/me/messages", {"$top": "2"}, cap=10)
        self.assertEqual([r["id"] for r in results], ["1", "2", "3"])

    @patch("scripts.outlook_cleanup.urllib.request.urlopen")
    def test_graph_get_all_raises_when_cap_exceeded(self, urlopen) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            {"value": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}
        ).encode("utf-8")
        urlopen.return_value = response

        with self.assertRaises(outlook_cleanup.GraphError):
            outlook_cleanup.graph_get_all("token", "/me/messages", {}, cap=2)

    @patch("scripts.outlook_cleanup.urllib.request.urlopen")
    def test_move_message_url_encodes_id_and_sends_destination(self, urlopen) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"id": "moved-1", "parentFolderId": "dest-1"}).encode("utf-8")
        urlopen.return_value = response

        result = outlook_cleanup.move_message("token", "abc/def", "dest-1")

        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/abc%2Fdef/move"))
        self.assertEqual(json.loads(request.data), {"destinationId": "dest-1"})
        self.assertEqual(result["parentFolderId"], "dest-1")


class MoveRuleGroupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.run_time = datetime(2026, 12, 8, tzinfo=timezone.utc)
        self.mailbox = {
            "id": "me",
            "_protection": {
                "keep_unread": True, "keep_flagged": True, "keep_attachments": True,
                "sender_addresses": [], "sender_domains": [],
            },
        }
        self.rule = {
            "id": "r1", "kind": "messages", "source_folder": "DSV", "destination_folder": "HAP Cleanup/DSV",
            "match": {
                "min_age_days": 365, "match_all": True,
                "sender_addresses": [], "sender_domains": [],
                "subject_contains": [], "subject_not_contains": [],
            },
        }
        self.mailbox["rules"] = [self.rule]
        self.config = {"max_scan_messages": 100, "max_moves_per_mailbox": 10}
        self.old_message = {
            "id": "m1", "parentFolderId": "src1", "receivedDateTime": "2025-01-01T00:00:00Z",
            "isRead": True, "hasAttachments": False, "flag": {"flagStatus": "notFlagged"},
            "from": {"emailAddress": {"address": "a@example.com"}},
        }
        # record/load_folder_history do real file I/O and need a populated
        # FolderIndex; stub them out for every test here except the ones
        # that specifically exercise the "ever had content" gate below.
        self.record_history_patcher = patch("scripts.outlook_cleanup.record_folder_history")
        self.record_history_patcher.start()
        self.addCleanup(self.record_history_patcher.stop)
        self.load_history_patcher = patch("scripts.outlook_cleanup.load_folder_history", return_value=set())
        self.load_history_patcher.start()
        self.addCleanup(self.load_history_patcher.stop)

    @patch("scripts.outlook_cleanup.move_message")
    @patch("scripts.outlook_cleanup.refetch_message")
    @patch("scripts.outlook_cleanup.list_messages")
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.resolve_source_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_moves_matching_messages_and_records_an_audit_entry(
        self, build_index, resolve_source, ensure_dest, list_msgs, refetch, move,
    ) -> None:
        build_index.return_value = object()
        resolve_source.return_value = {"id": "src1"}
        ensure_dest.return_value = ({"id": "dst1"}, [])
        list_msgs.return_value = [self.old_message]
        refetch.return_value = self.old_message
        move.return_value = {"id": "m1-moved", "parentFolderId": "dst1"}

        outcome = outlook_cleanup.move_rule_group("token", self.mailbox, self.rule, self.config, self.run_time)

        self.assertEqual((outcome.moved, outcome.skipped, outcome.failed, outcome.uncertain), (1, 0, 0, 0))
        self.assertEqual(len(outcome.audit_records), 1)
        record = outcome.audit_records[0]
        self.assertEqual(record["mailbox_id"], "me")
        self.assertEqual(record["rule_id"], "r1")
        self.assertEqual(record["original_message_id"], "m1")
        self.assertEqual(record["moved_message_id"], "m1-moved")

    @patch("scripts.outlook_cleanup.move_message")
    @patch("scripts.outlook_cleanup.refetch_message")
    @patch("scripts.outlook_cleanup.list_messages")
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_wildcard_source_scans_every_eligible_folder_and_moves_matches(
        self, build_index, ensure_dest, list_msgs, refetch, move,
    ) -> None:
        inbox = {"id": "finbox", "displayName": "Inbox"}
        receipts = {"id": "frec", "displayName": "Receipts"}
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[inbox, receipts])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        message_in_inbox = {**self.old_message, "id": "m-inbox", "parentFolderId": "finbox"}
        message_in_receipts = {**self.old_message, "id": "m-rec", "parentFolderId": "frec"}
        list_msgs.side_effect = [[message_in_inbox], [message_in_receipts]]
        refetch.side_effect = [message_in_inbox, message_in_receipts]
        move.side_effect = [
            {"id": "m-inbox-moved", "parentFolderId": "dst1"},
            {"id": "m-rec-moved", "parentFolderId": "dst1"},
        ]
        rule = {**self.rule, "source_folder": "*"}
        mailbox = {**self.mailbox, "rules": [rule]}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.moved, outcome.skipped, outcome.failed), (2, 0, 0))
        list_msgs.assert_any_call("token", "finbox", self.config["max_scan_messages"])
        list_msgs.assert_any_call("token", "frec", self.config["max_scan_messages"])

    @patch("scripts.outlook_cleanup.list_messages")
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.resolve_source_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_raises_when_matches_exceed_the_per_mailbox_cap(
        self, build_index, resolve_source, ensure_dest, list_msgs,
    ) -> None:
        build_index.return_value = object()
        resolve_source.return_value = {"id": "src1"}
        ensure_dest.return_value = ({"id": "dst1"}, [])
        list_msgs.return_value = [dict(self.old_message, id=f"m{i}") for i in range(3)]
        config = {**self.config, "max_moves_per_mailbox": 2}

        with self.assertRaises(outlook_cleanup.GraphError):
            outlook_cleanup.move_rule_group("token", self.mailbox, self.rule, config, self.run_time)

    @patch("scripts.outlook_cleanup.move_folder")
    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders")
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_moves_empty_folders_and_records_an_audit_entry(
        self, build_index, ensure_dest, find_empty, refetch_folder, move_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        empty_folder = {"id": "f1", "displayName": "OldProject", "childFolderCount": 0, "totalItemCount": 0}
        find_empty.return_value = [empty_folder]
        refetch_folder.return_value = {**empty_folder, "parentFolderId": "root1"}
        move_folder.return_value = {"id": "f1-moved", "parentFolderId": "dst1"}
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": False}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.moved, outcome.skipped, outcome.failed, outcome.uncertain), (1, 0, 0, 0))
        record = outcome.audit_records[0]
        self.assertEqual(record["kind"], "empty_folders")
        self.assertEqual(record["action"], "moved")
        self.assertEqual(record["folder_name"], "OldProject")
        self.assertEqual(record["original_folder_id"], "f1")
        self.assertEqual(record["moved_folder_id"], "f1-moved")

    @patch("scripts.outlook_cleanup.move_folder")
    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders")
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_skips_a_folder_that_is_no_longer_empty_on_reverify(
        self, build_index, ensure_dest, find_empty, refetch_folder, move_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        empty_folder = {"id": "f1", "displayName": "OldProject", "childFolderCount": 0, "totalItemCount": 0}
        find_empty.return_value = [empty_folder]
        refetch_folder.return_value = {**empty_folder, "totalItemCount": 1, "parentFolderId": "root1"}
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": False}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.moved, outcome.skipped), (0, 1))
        move_folder.assert_not_called()

    @patch("scripts.outlook_cleanup.delete_folder")
    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_emptied_source_folders", return_value=[])
    @patch("scripts.outlook_cleanup.find_empty_destination_children")
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders", return_value=[])
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_deletes_an_emptied_destination_subfolder_and_records_an_audit_entry(
        self, build_index, ensure_dest, find_empty_top, find_empty_dest, find_emptied_src, refetch_folder,
        delete_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        emptied_dsv = {"id": "f1", "displayName": "DSV", "childFolderCount": 0, "totalItemCount": 0}
        find_empty_dest.return_value = [emptied_dsv]
        refetch_folder.return_value = {**emptied_dsv, "parentFolderId": "dst1"}
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": True}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.deleted, outcome.skipped, outcome.failed), (1, 0, 0))
        delete_folder.assert_called_once_with("token", "f1")
        record = outcome.audit_records[0]
        self.assertEqual(record["action"], "deleted")
        self.assertEqual(record["folder_name"], "DSV")
        self.assertEqual(record["original_folder_id"], "f1")
        self.assertNotIn("moved_folder_id", record)

    @patch("scripts.outlook_cleanup.delete_folder")
    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_empty_destination_children")
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders", return_value=[])
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_does_not_delete_destination_subfolders_when_flag_is_false(
        self, build_index, ensure_dest, find_empty_top, find_empty_dest, refetch_folder, delete_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": False}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual(outcome.deleted, 0)
        find_empty_dest.assert_not_called()
        delete_folder.assert_not_called()

    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_emptied_source_folders", return_value=[])
    @patch("scripts.outlook_cleanup.find_empty_destination_children")
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders", return_value=[])
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_skips_a_destination_subfolder_that_is_no_longer_empty_on_reverify(
        self, build_index, ensure_dest, find_empty_top, find_empty_dest, find_emptied_src, refetch_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        emptied_dsv = {"id": "f1", "displayName": "DSV", "childFolderCount": 0, "totalItemCount": 0}
        find_empty_dest.return_value = [emptied_dsv]
        refetch_folder.return_value = {**emptied_dsv, "totalItemCount": 1, "parentFolderId": "dst1"}
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": True}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.deleted, outcome.skipped), (0, 1))

    @patch("scripts.outlook_cleanup.delete_folder")
    @patch("scripts.outlook_cleanup.refetch_folder")
    @patch("scripts.outlook_cleanup.find_emptied_source_folders")
    @patch("scripts.outlook_cleanup.find_empty_destination_children", return_value=[])
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders", return_value=[])
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_deletes_an_emptied_source_folder_and_records_its_origin(
        self, build_index, ensure_dest, find_empty_top, find_empty_dest, find_emptied_src, refetch_folder,
        delete_folder,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        emptied_zanox = {"id": "f1", "displayName": "zanox", "childFolderCount": 0, "totalItemCount": 0}
        find_emptied_src.return_value = [emptied_zanox]
        refetch_folder.return_value = {**emptied_zanox, "parentFolderId": "root1"}
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": True}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual((outcome.deleted, outcome.skipped, outcome.failed), (1, 0, 0))
        delete_folder.assert_called_once_with("token", "f1")
        record = outcome.audit_records[0]
        self.assertEqual(record["origin"], "emptied_source")
        self.assertEqual(record["folder_name"], "zanox")

    @patch("scripts.outlook_cleanup.find_emptied_source_folders")
    @patch("scripts.outlook_cleanup.find_empty_destination_children", return_value=[])
    @patch("scripts.outlook_cleanup.find_empty_top_level_folders", return_value=[])
    @patch("scripts.outlook_cleanup.ensure_destination_folder")
    @patch("scripts.outlook_cleanup.build_folder_index")
    def test_does_not_check_emptied_source_folders_when_flag_is_false(
        self, build_index, ensure_dest, find_empty_top, find_empty_dest, find_emptied_src,
    ) -> None:
        build_index.return_value = outlook_cleanup.FolderIndex(folders=[])
        ensure_dest.return_value = ({"id": "dst1"}, [])
        mailbox = {**self.mailbox, "rules": []}
        rule = {"id": "r2", "kind": "empty_folders", "source_folder": "*", "destination_folder": "HAP Cleanup",
                "delete_emptied_destination_subfolders": False}

        outcome = outlook_cleanup.move_rule_group("token", mailbox, rule, self.config, self.run_time)

        self.assertEqual(outcome.deleted, 0)
        find_emptied_src.assert_not_called()


class AuditLogTests(unittest.TestCase):
    def test_appends_jsonl_records_with_a_sanitized_filename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                outlook_cleanup.append_audit_log("me@example.com", [{"a": 1}])
                outlook_cleanup.append_audit_log("me@example.com", [{"a": 2}])
            lines = (Path(tmp) / "me_example.com.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(line) for line in lines], [{"a": 1}, {"a": 2}])

    def test_does_nothing_for_empty_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                outlook_cleanup.append_audit_log("me", [])
            self.assertEqual(list(Path(tmp).iterdir()), [])


class FolderHistoryTests(unittest.TestCase):
    # Regression for a live bug: a destination folder freshly created by
    # ensure_destination_folder (e.g. "HAP Cleanup/5yearsOld") was
    # immediately flagged for deletion by the empty_folders rule in the
    # same run, because Graph's mailFolder resource exposes no creation
    # timestamp - there is no API way to distinguish "just created, never
    # used" from "used, then emptied" from folder state alone. This
    # persistent per-mailbox history of folder IDs ever observed non-empty
    # is the only way to tell them apart across separate process runs.
    def test_load_returns_an_empty_set_when_no_history_file_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                self.assertEqual(outlook_cleanup.load_folder_history("me"), set())

    def test_record_then_load_round_trips_only_non_empty_folder_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                folders = [
                    {"id": "f1", "totalItemCount": 3},
                    {"id": "f2", "totalItemCount": 0},
                ]
                outlook_cleanup.record_folder_history("me", folders)

                self.assertEqual(outlook_cleanup.load_folder_history("me"), {"f1"})

    def test_record_accumulates_across_separate_runs_and_mailboxes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                outlook_cleanup.record_folder_history("me", [{"id": "f1", "totalItemCount": 3}])
                outlook_cleanup.record_folder_history("me", [{"id": "f2", "totalItemCount": 5}])
                outlook_cleanup.record_folder_history("other", [{"id": "f1", "totalItemCount": 9}])

                self.assertEqual(outlook_cleanup.load_folder_history("me"), {"f1", "f2"})
                self.assertEqual(outlook_cleanup.load_folder_history("other"), {"f1"})

    def test_does_not_rewrite_the_file_when_nothing_new_is_non_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(outlook_cleanup, "AUDIT_LOG_DIR", Path(tmp)):
                outlook_cleanup.record_folder_history("me", [{"id": "f1", "totalItemCount": 3}])
                path = outlook_cleanup._folder_history_path("me")
                before = path.stat().st_mtime_ns

                outlook_cleanup.record_folder_history("me", [{"id": "f1", "totalItemCount": 3}])

                self.assertEqual(path.stat().st_mtime_ns, before)


class ScheduledCommandTests(unittest.TestCase):
    @patch("scripts.outlook_cleanup.move_rule_group")
    @patch("scripts.outlook_cleanup.ortie_token")
    @patch("scripts.outlook_cleanup.load_config")
    def test_skips_a_mailbox_without_unattended_ok(self, load_cfg, token, move_group) -> None:
        load_cfg.return_value = _valid_config()  # unattended_ok is False
        args = MagicMock(config=Path("irrelevant"))

        result = outlook_cleanup.cmd_scheduled(args)

        self.assertEqual(result, 0)
        token.assert_not_called()
        move_group.assert_not_called()

    @patch("scripts.outlook_cleanup.append_audit_log")
    @patch("scripts.outlook_cleanup.move_rule_group")
    @patch("scripts.outlook_cleanup.ortie_token", return_value="token")
    @patch("scripts.outlook_cleanup.load_config")
    def test_moves_and_logs_for_a_mailbox_with_unattended_ok(
        self, load_cfg, token, move_group, audit,
    ) -> None:
        config = _valid_config()
        config["mailboxes"][0]["unattended_ok"] = True
        load_cfg.return_value = config
        move_group.return_value = outlook_cleanup.MoveOutcome(
            created_paths=[], moved=1, audit_records=[{"x": 1}],
        )
        args = MagicMock(config=Path("irrelevant"))

        result = outlook_cleanup.cmd_scheduled(args)

        self.assertEqual(result, 0)
        move_group.assert_called_once()
        audit.assert_called_once_with("me", [{"x": 1}])


if __name__ == "__main__":
    unittest.main()
