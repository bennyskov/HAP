"""Execute the hap-outlook-cleanup skill against real Outlook mailboxes.

Pipeline: ortie (OAuth token broker, macOS Keychain) -> Microsoft Graph API,
the same pattern STRM's scripts/viaplay_code.py already uses for this
workspace. No third-party dependencies; stdlib only.

Config: config/hap_outlook_cleanup.local.json (git-ignored; real mailbox
IDs and filters). The tracked template is config/hap_outlook_cleanup.json.
See config/hap_outlook_cleanup.md and .github/skills/hap-outlook-cleanup/
SKILL.md for the full contract this file implements.

Safety: this module never deletes mail. Two ways to move messages exist,
both re-verifying every message immediately before it moves:

- `apply-group` - interactive, per-group, needs a prior live approval
  (`--yes` is only ever passed by an agent that already obtained it).
- `scheduled` - unattended, for a cron job; only acts on a mailbox whose
  *owner has explicitly set* `unattended_ok: true` in their own private
  config (a one-time, deliberate policy decision - never set by this
  script or by an agent on the user's behalf). Every move is still capped
  by `max_moves_per_mailbox` and logged to logs/outlook_cleanup/ for audit.

Usage:
    outlook_cleanup.py configure
    outlook_cleanup.py preview [--config PATH] [--run-time ISO8601]
    outlook_cleanup.py apply-group --mailbox ID --rule RULE_ID \
        --run-time ISO8601 --yes [--config PATH]
    outlook_cleanup.py scheduled [--config PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = PROJECT_ROOT / "config" / "hap_outlook_cleanup.json"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "hap_outlook_cleanup.local.json"
AUDIT_LOG_DIR = PROJECT_ROOT / "logs" / "outlook_cleanup"

DEFAULT_ORTIE_BIN = "/Users/bennyskov/.local/bin/ortie"
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
MESSAGE_SELECT = "id,parentFolderId,receivedDateTime,isRead,hasAttachments,flag,from"

# Graph well-known folder names addressable directly as /me/mailFolders/{name}.
# "inbox" is deliberately excluded - it is the one well-known folder allowed as a source.
RESERVED_WELL_KNOWN_NAMES = (
    "drafts", "sentitems", "deleteditems", "junkemail", "outbox", "archive",
)
# Other system folders that do not have a simple well-known Graph path,
# matched by display name as a fallback (see SKILL.md 1.3 step 3). Also
# repeats the plain English names of the well-known folders above as a
# defense-in-depth fallback: on this very mailbox, Graph's "junkemail"
# well-known path resolved to a Danish-localized "Uønsket mail" folder,
# while a separate, non-well-known folder was literally named "Junk" -
# the well-known-id check alone would have missed it.
RESERVED_DISPLAY_NAMES = {
    "conversation history", "clutter", "rss feeds", "sync issues",
    "conversation action settings", "quick step settings", "yammer root",
    "recoverable items", "purges", "journal",
    "drafts", "sent items", "deleted items", "junk email", "junk",
    "outbox", "archive",
}

ADDRESS_RE = re.compile(r"^[^\s@]+@[^\s@]+$")
DOMAIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


class ConfigError(Exception):
    """The configuration file failed validation."""


class GraphError(Exception):
    """A Microsoft Graph call failed."""


class FolderError(Exception):
    """A configured folder could not be resolved safely."""


# ───────────────────────────── configuration ─────────────────────────────

def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _nonempty_str_list(value: object, location: str, pattern: "re.Pattern[str] | None" = None) -> list[str]:
    _require(isinstance(value, list), f"{location} must be an array")
    for item in value:
        _require(isinstance(item, str) and item.strip(), f"{location} entries must be nonempty strings")
        if pattern is not None:
            _require(bool(pattern.fullmatch(item.strip())), f"{location} entry {item!r} is not valid")
    return value  # type: ignore[return-value]


def split_folder_path(path: object, location: str) -> list[str]:
    _require(isinstance(path, str) and path.strip(), f"{location} must be a nonempty string")
    segments = path.split("/")
    _require(
        all(seg.strip() and seg not in (".", "..") for seg in segments),
        f"{location} must not contain empty, '.' or '..' segments",
    )
    return segments


def validate_match(match: object, location: str) -> None:
    _require(isinstance(match, dict), f"{location} must be an object")
    expected = {"min_age_days", "match_all", "sender_addresses", "sender_domains",
                "subject_contains", "subject_not_contains"}
    _require(set(match) == expected, f"{location} has unexpected or missing keys")
    _require(isinstance(match["min_age_days"], int) and not isinstance(match["min_age_days"], bool)
              and 1 <= match["min_age_days"] <= 3650, f"{location}.min_age_days must be 1..3650")
    _require(isinstance(match["match_all"], bool), f"{location}.match_all must be a boolean")
    addrs = _nonempty_str_list(match["sender_addresses"], f"{location}.sender_addresses", ADDRESS_RE)
    domains = _nonempty_str_list(match["sender_domains"], f"{location}.sender_domains", DOMAIN_RE)
    subjects = _nonempty_str_list(match["subject_contains"], f"{location}.subject_contains")
    _nonempty_str_list(match["subject_not_contains"], f"{location}.subject_not_contains")
    if match["match_all"]:
        _require(not addrs and not domains and not subjects,
                  f"{location}: match_all cannot combine with sender/subject filters")
    else:
        _require(addrs or domains or subjects,
                  f"{location} needs at least one positive filter, or match_all: true")


def validate_config(config: object) -> None:
    _require(isinstance(config, dict), "config must be a JSON object")
    top_keys = {"version", "max_scan_messages", "max_moves_per_mailbox", "protection", "mailboxes"}
    _require(set(config) == top_keys, "config has unexpected or missing top-level keys")
    _require(config["version"] == 1, "config.version must be 1")
    _require(isinstance(config["max_scan_messages"], int) and 1 <= config["max_scan_messages"] <= 10000,
              "max_scan_messages must be 1..10000")
    _require(isinstance(config["max_moves_per_mailbox"], int)
              and 1 <= config["max_moves_per_mailbox"] <= min(500, config["max_scan_messages"]),
              "max_moves_per_mailbox must be 1..500 and <= max_scan_messages")

    protection = config["protection"]
    _require(isinstance(protection, dict), "protection must be an object")
    _require(set(protection) == {"keep_unread", "keep_flagged", "keep_attachments",
                                  "sender_addresses", "sender_domains"}, "protection has unexpected keys")
    for key in ("keep_unread", "keep_flagged", "keep_attachments"):
        _require(isinstance(protection[key], bool), f"protection.{key} must be a boolean")
    _nonempty_str_list(protection["sender_addresses"], "protection.sender_addresses", ADDRESS_RE)
    _nonempty_str_list(protection["sender_domains"], "protection.sender_domains", DOMAIN_RE)

    _require(isinstance(config["mailboxes"], list), "mailboxes must be an array")
    seen_mailbox_ids: set[str] = set()
    for i, mailbox in enumerate(config["mailboxes"]):
        loc = f"mailboxes[{i}]"
        _require(isinstance(mailbox, dict), f"{loc} must be an object")
        _require(set(mailbox) == {"id", "ortie_account", "enabled", "unattended_ok", "rules"}, f"{loc} has unexpected keys")
        _require(isinstance(mailbox["id"], str) and mailbox["id"].strip(), f"{loc}.id must be a nonempty string")
        key = mailbox["id"].strip().casefold()
        _require(key not in seen_mailbox_ids, f"{loc}.id is a duplicate mailbox id")
        seen_mailbox_ids.add(key)
        _require(isinstance(mailbox["ortie_account"], str) and mailbox["ortie_account"].strip(),
                  f"{loc}.ortie_account must be a nonempty string")
        _require(isinstance(mailbox["enabled"], bool), f"{loc}.enabled must be a boolean")
        _require(isinstance(mailbox["unattended_ok"], bool), f"{loc}.unattended_ok must be a boolean")
        _require(isinstance(mailbox["rules"], list), f"{loc}.rules must be an array")

        seen_rule_ids: set[str] = set()
        for j, rule in enumerate(mailbox["rules"]):
            rloc = f"{loc}.rules[{j}]"
            _require(isinstance(rule, dict), f"{rloc} must be an object")
            _require(isinstance(rule.get("id"), str) and rule["id"].strip(), f"{rloc}.id must be a nonempty string")
            _require(rule["id"] not in seen_rule_ids, f"{rloc}.id is a duplicate rule id")
            seen_rule_ids.add(rule["id"])
            _require(rule.get("kind") in ("messages", "empty_folders"),
                      f"{rloc}.kind must be 'messages' or 'empty_folders'")
            _require(isinstance(rule.get("enabled"), bool), f"{rloc}.enabled must be a boolean")

            dest_segments = split_folder_path(rule.get("destination_folder"), f"{rloc}.destination_folder")
            _require(dest_segments[0].strip().casefold() == "hap cleanup",
                      f"{rloc}.destination_folder must start with 'HAP Cleanup'")

            if rule["kind"] == "messages":
                _require(set(rule) == {"id", "enabled", "kind", "source_folder", "destination_folder", "match"},
                          f"{rloc} has unexpected or missing keys for kind 'messages'")
                source_segments = split_folder_path(rule["source_folder"], f"{rloc}.source_folder")
                if source_segments[0].strip().casefold() != "inbox":
                    _require(len(source_segments) == 1,
                              f"{rloc}.source_folder must be 'inbox', 'inbox/<subfolder>', or one top-level name")
                _require(len(dest_segments) >= 2,
                          f"{rloc}.destination_folder must be a subfolder under 'HAP Cleanup/' for kind 'messages'")
                validate_match(rule["match"], f"{rloc}.match")
            else:  # empty_folders
                _require(set(rule) == {"id", "enabled", "kind", "source_folder", "destination_folder",
                                        "delete_emptied_destination_subfolders"},
                          f"{rloc} has unexpected or missing keys for kind 'empty_folders' (no 'match')")
                _require(rule["source_folder"] == "*",
                          f"{rloc}.source_folder must be '*' for kind 'empty_folders' "
                          f"(scans every top-level folder; nested scopes are not yet supported)")
                _require(isinstance(rule["delete_emptied_destination_subfolders"], bool),
                          f"{rloc}.delete_emptied_destination_subfolders must be a boolean")


def load_config(path: Path) -> dict:
    _require(path.is_file(), f"{path} does not exist")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON: {exc}") from None
    validate_config(config)
    return config


def configure(config_path: Path) -> int:
    if config_path.exists():
        print(f"Existing configuration preserved at {config_path}.")
    else:
        _require(TEMPLATE_PATH.is_file(), f"template {TEMPLATE_PATH} is missing")
        config_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEMPLATE_PATH, config_path)
        config_path.chmod(0o600)
        print(f"Created {config_path} from the template. Edit it, then run 'preview'.")
    load_config(config_path)  # validate whichever file is now in place
    return 0


# ─────────────────────────── Microsoft Graph I/O ──────────────────────────

def ortie_token(account: str, ortie_bin: str = DEFAULT_ORTIE_BIN) -> str:
    try:
        result = subprocess.run(
            [ortie_bin, "token", "show", "-a", account, "--auto-refresh"],
            capture_output=True, text=True, timeout=30, check=True,
        )
    except FileNotFoundError:
        raise GraphError(f"'ortie' was not found at {ortie_bin}.") from None
    except subprocess.CalledProcessError as exc:
        raise GraphError(f"ortie could not provide a token for account {account!r}.") from exc
    token = result.stdout.strip()
    if not token:
        raise GraphError(f"ortie returned an empty token for account {account!r}.")
    return token


def graph_request(token: str, method: str, path: str, params: dict | None = None,
                   json_body: dict | None = None, timeout: int = 30) -> dict:
    url = f"{GRAPH_BASE}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(json_body).encode("utf-8") if json_body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise GraphError(f"Graph {method} {path} failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise GraphError(f"Graph {method} {path} failed: {exc}") from exc


def graph_get_all(token: str, path: str, params: dict, cap: int) -> list[dict]:
    results: list[dict] = []
    url = f"{GRAPH_BASE}{path}?" + urllib.parse.urlencode(params)
    while url:
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise GraphError(f"Graph GET {path} failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise GraphError(f"Graph GET {path} failed: {exc}") from exc
        results.extend(data.get("value", []))
        if len(results) > cap:
            raise GraphError(f"{path} exceeded the configured scan cap ({cap}); scan stopped, nothing listed.")
        url = data.get("@odata.nextLink")
    return results


@dataclass
class FolderIndex:
    """Top-level folders in a mailbox, grouped by case-folded display name."""
    by_name: dict[str, list[dict]] = field(default_factory=dict)
    well_known_ids: set[str] = field(default_factory=set)
    folders: list[dict] = field(default_factory=list)
    inbox_id: str | None = None

    def resolve_top(self, name: str) -> dict:
        candidates = self.by_name.get(name.strip().casefold(), [])
        if not candidates:
            raise FolderError(f"Top-level folder {name!r} was not found in this mailbox.")
        if len(candidates) > 1:
            raise FolderError(f"Top-level folder name {name!r} is ambiguous ({len(candidates)} matches).")
        return candidates[0]

    def is_reserved(self, folder: dict, name: str) -> bool:
        return (folder["id"] in self.well_known_ids
                or folder["id"] == self.inbox_id
                or name.strip().casefold() in RESERVED_DISPLAY_NAMES)


def build_folder_index(token: str) -> FolderIndex:
    index = FolderIndex()
    folders = graph_get_all(
        token, "/me/mailFolders",
        {"$select": "id,displayName,childFolderCount,totalItemCount", "$top": 100}, cap=2000,
    )
    index.folders = folders
    for folder in folders:
        index.by_name.setdefault(folder["displayName"].strip().casefold(), []).append(folder)
    for name in RESERVED_WELL_KNOWN_NAMES:
        try:
            data = graph_request(token, "GET", f"/me/mailFolders/{name}", {"$select": "id"})
        except GraphError:
            continue
        index.well_known_ids.add(data["id"])
    try:
        inbox = graph_request(token, "GET", "/me/mailFolders/inbox", {"$select": "id"})
        index.inbox_id = inbox["id"]
    except GraphError:
        pass
    return index


def list_child_folders(token: str, parent_id: str) -> list[dict]:
    return graph_get_all(
        token, f"/me/mailFolders/{parent_id}/childFolders",
        {"$select": "id,displayName,childFolderCount,totalItemCount", "$top": 100}, cap=2000,
    )


def fetch_child_folders(token: str, parent_id: str) -> dict[str, list[dict]]:
    by_name: dict[str, list[dict]] = {}
    for folder in list_child_folders(token, parent_id):
        by_name.setdefault(folder["displayName"].strip().casefold(), []).append(folder)
    return by_name


def find_empty_destination_children(
    token: str, destination_id: str, mailbox_id: str, ever_had_content: set[str],
) -> list[dict]:
    """Already-moved-in subfolders of a destination that are now empty.

    Scope is one level: the direct children of the resolved destination
    folder (e.g. HAP Cleanup/DSV once its messages were manually emptied),
    never the destination folder itself. `ever_had_content` (see
    load_folder_history) excludes a folder that was only ever just
    created and never used - Graph's folder state alone cannot tell that
    apart from one that genuinely held mail and was then emptied. Records
    every child's current state for future runs before filtering.
    """
    children = list_child_folders(token, destination_id)
    record_folder_history(mailbox_id, children)
    return [folder for folder in children if is_empty_folder(folder) and folder["id"] in ever_had_content]


def delete_folder(token: str, folder_id: str) -> None:
    """Delete a mail folder via Graph - Exchange moves it to Deleted Items,
    the same reversible soft-delete as deleting a folder in Outlook itself."""
    graph_request(token, "DELETE", f"/me/mailFolders/{folder_id}")


def resolve_source_folder(token: str, index: FolderIndex, path: str) -> dict:
    segments = split_folder_path(path, "source_folder")
    if segments[0].strip().casefold() == "inbox":
        folder = graph_request(token, "GET", "/me/mailFolders/inbox", {"$select": "id,displayName"})
        for name in segments[1:]:
            children = fetch_child_folders(token, folder["id"])
            candidates = children.get(name.strip().casefold(), [])
            if not candidates:
                raise FolderError(f"Folder 'Inbox/{'/'.join(segments[1:])}' was not found; create it in Outlook.")
            if len(candidates) > 1:
                raise FolderError(f"Folder name {name!r} under Inbox is ambiguous.")
            folder = candidates[0]
        return folder

    name = segments[0]
    folder = index.resolve_top(name)
    if index.is_reserved(folder, name):
        raise FolderError(f"Source folder {name!r} is a reserved system folder and cannot be scanned.")
    return folder


def resolve_message_source_folders(token: str, index: FolderIndex, rule: dict, protected_names: set[str]) -> list[dict]:
    """Every folder a 'messages' rule reads from - one, or the whole mailbox.

    `source_folder: "*"` means every top-level folder (including Inbox),
    excluding reserved system folders and anything already used in a
    configured destination (never scan the HAP Cleanup tree as a source).
    One level only - nested subfolders are out of scope, same as the
    empty_folders "*" scan. Any other value resolves to exactly one folder,
    as before.
    """
    if rule["source_folder"].strip() == "*":
        return [
            folder for folder in index.folders
            if not index.is_reserved(folder, folder["displayName"])
            and folder["displayName"].strip().casefold() not in protected_names
        ]
    return [resolve_source_folder(token, index, rule["source_folder"])]


def is_empty_folder(folder: dict) -> bool:
    return folder.get("childFolderCount", 0) == 0 and folder.get("totalItemCount", 0) == 0


def find_empty_top_level_folders(index: FolderIndex, protected_top_names: set[str]) -> list[dict]:
    """Top-level folders with zero messages and zero child folders.

    Excludes Inbox, every reserved system folder, and any top-level name
    used as the first path segment of a configured destination_folder in
    this mailbox (so the HAP Cleanup tree itself is never a candidate).
    Scans one level (top-level) only; nested empty folders are out of scope.
    """
    candidates = []
    for folder in index.folders:
        name = folder["displayName"]
        if index.is_reserved(folder, name):
            continue
        if name.strip().casefold() in protected_top_names:
            continue
        if is_empty_folder(folder):
            candidates.append(folder)
    return candidates


def find_emptied_source_folders(
    index: FolderIndex, protected_names: set[str], ever_had_content: set[str],
) -> list[dict]:
    """Top-level source/destination-name folders that are now empty.

    These are exactly the folders find_empty_top_level_folders refuses to
    move (their name collides with a configured destination, e.g. a
    "messages" rule's own source folder "DSV" once HAP Cleanup/DSV already
    holds its moved messages). Once such a folder is empty, its job is
    done and its content already lives safely under HAP Cleanup, so it is
    a deletion candidate rather than a permanent orphaned empty shell -
    never the "HAP Cleanup" root itself, and never Inbox or a reserved
    system folder. `ever_had_content` (see load_folder_history) excludes a
    folder that was only ever just created and never used.
    """
    candidates = []
    for folder in index.folders:
        name = folder["displayName"].strip().casefold()
        if name == "hap cleanup" or name not in protected_names:
            continue
        if index.is_reserved(folder, folder["displayName"]):
            continue
        if is_empty_folder(folder) and folder["id"] in ever_had_content:
            candidates.append(folder)
    return candidates


def move_folder(token: str, folder_id: str, destination_id: str) -> dict:
    return graph_request(token, "POST", f"/me/mailFolders/{folder_id}/move",
                          json_body={"destinationId": destination_id})


def refetch_folder(token: str, folder_id: str) -> dict:
    return graph_request(token, "GET", f"/me/mailFolders/{folder_id}",
                          {"$select": "id,displayName,parentFolderId,childFolderCount,totalItemCount"})


def create_top_level_folder(token: str, name: str) -> dict:
    return graph_request(token, "POST", "/me/mailFolders",
                          json_body={"displayName": name})


def create_child_folder(token: str, parent_id: str, name: str) -> dict:
    return graph_request(token, "POST", f"/me/mailFolders/{parent_id}/childFolders",
                          json_body={"displayName": name})


def ensure_destination_folder(token: str, index: FolderIndex, path: str) -> tuple[dict, list[str]]:
    """Resolve a HAP Cleanup/... destination, creating only missing segments.

    Never auto-creates a source folder and never resolves an ambiguous name -
    ambiguity always stops the rule rather than guessing or duplicating.
    Returns the final folder and the list of paths actually created.
    """
    segments = split_folder_path(path, "destination_folder")
    created_paths: list[str] = []

    candidates = index.by_name.get(segments[0].strip().casefold(), [])
    if len(candidates) > 1:
        raise FolderError(f"Destination folder name {segments[0]!r} is ambiguous "
                           f"({len(candidates)} matches); not creating a duplicate.")
    if candidates:
        folder = candidates[0]
    else:
        folder = create_top_level_folder(token, segments[0])
        index.by_name.setdefault(segments[0].strip().casefold(), []).append(folder)
        created_paths.append(segments[0])

    running = segments[0]
    for name in segments[1:]:
        running = f"{running}/{name}"
        children = fetch_child_folders(token, folder["id"])
        candidates = children.get(name.strip().casefold(), [])
        if len(candidates) > 1:
            raise FolderError(f"Destination folder name {name!r} under {running!r} is ambiguous "
                               f"({len(candidates)} matches); not creating a duplicate.")
        if candidates:
            folder = candidates[0]
        else:
            folder = create_child_folder(token, folder["id"], name)
            created_paths.append(running)
    return folder, created_paths


def list_messages(token: str, folder_id: str, max_scan: int) -> list[dict]:
    return graph_get_all(
        token, f"/me/mailFolders/{folder_id}/messages",
        {"$select": MESSAGE_SELECT, "$top": 50, "$orderby": "receivedDateTime desc"},
        cap=max_scan,
    )


def move_message(token: str, message_id: str, destination_id: str) -> dict:
    encoded_id = urllib.parse.quote(message_id, safe="")
    return graph_request(token, "POST", f"/me/messages/{encoded_id}/move",
                          json_body={"destinationId": destination_id})


def refetch_message(token: str, message_id: str) -> dict:
    encoded_id = urllib.parse.quote(message_id, safe="")
    return graph_request(token, "GET", f"/me/messages/{encoded_id}", {"$select": MESSAGE_SELECT})


# ───────────────────────────── pure matching logic ────────────────────────

def parse_received(message: dict) -> datetime | None:
    raw = message.get("receivedDateTime")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def sender_address(message: dict) -> str | None:
    address = (((message.get("from") or {}).get("emailAddress") or {}).get("address") or "").strip()
    return address or None


def protection_reason(message: dict, protection: dict, run_time: datetime) -> str | None:
    received = parse_received(message)
    if received is None or received > run_time:
        return "missing-or-future-received-date"
    address = sender_address(message)
    if address is None:
        return "missing-sender-address"
    if protection["keep_unread"] and not message.get("isRead", False):
        return "unread"
    if protection["keep_flagged"] and (message.get("flag") or {}).get("flagStatus") == "flagged":
        return "flagged"
    if protection["keep_attachments"] and message.get("hasAttachments", False):
        return "has-attachments"
    address_cf = address.casefold()
    domain_cf = address_cf.rsplit("@", 1)[-1] if "@" in address_cf else ""
    if any(a.strip().casefold() == address_cf for a in protection["sender_addresses"]):
        return "protected-sender-address"
    if any(d.strip().casefold() == domain_cf for d in protection["sender_domains"]):
        return "protected-sender-domain"
    return None


def rule_matches(message: dict, match: dict, run_time: datetime) -> bool:
    received = parse_received(message)
    if received is None:
        return False
    if received > run_time - timedelta(days=match["min_age_days"]):
        return False
    subject = (message.get("subject") or "").casefold()
    if any(s.strip().casefold() in subject for s in match["subject_not_contains"]):
        return False
    if match["match_all"]:
        return True
    address = sender_address(message)
    address_cf = address.casefold() if address else ""
    domain_cf = address_cf.rsplit("@", 1)[-1] if "@" in address_cf else ""
    if any(a.strip().casefold() == address_cf for a in match["sender_addresses"]):
        return True
    if any(d.strip().casefold() == domain_cf for d in match["sender_domains"]):
        return True
    if any(s.strip().casefold() in subject for s in match["subject_contains"]):
        return True
    return False


# ────────────────────────────── orchestration ─────────────────────────────

@dataclass
class RulePlan:
    rule_id: str
    kind: str
    source_folder: str
    destination_folder: str
    matched_ids: list[str] = field(default_factory=list)
    matched_names: list[str] = field(default_factory=list)
    deletion_ids: list[str] = field(default_factory=list)
    deletion_names: list[str] = field(default_factory=list)
    oldest: str | None = None
    newest: str | None = None
    destination_created: list[str] = field(default_factory=list)
    destination_error: str | None = None


def protected_destination_names(mailbox: dict) -> set[str]:
    """Every path segment of every configured destination (any rule, any state).

    Keeps an empty_folders rule from treating the HAP Cleanup tree itself,
    or any name already used as one of its subfolders (e.g. "DSV" once a
    message rule has emptied the top-level "DSV" folder it was cleaning),
    as a candidate to move - moving it would collide with the existing
    "HAP Cleanup/DSV" that already holds that rule's moved messages.
    """
    names = set()
    for rule in mailbox["rules"]:
        for segment in rule["destination_folder"].split("/"):
            names.add(segment.strip().casefold())
    return names


def build_mailbox_plan(token: str, mailbox: dict, max_scan: int, run_time: datetime) -> tuple[list[RulePlan], dict[str, int]]:
    index = build_folder_index(token)
    record_folder_history(mailbox["id"], index.folders)
    ever_had_content = load_folder_history(mailbox["id"])
    protected_counts: dict[str, int] = {}
    rule_plans: list[RulePlan] = []
    source_cache: dict[str, list[dict]] = {}
    scanned_total = 0
    protected_names = protected_destination_names(mailbox)

    enabled_rules = [r for r in mailbox["rules"] if r["enabled"]]
    for rule in enabled_rules:
        plan = RulePlan(rule["id"], rule["kind"], rule["source_folder"], rule["destination_folder"])
        destination_folder = None
        try:
            destination_folder, created_paths = ensure_destination_folder(token, index, rule["destination_folder"])
            plan.destination_created = created_paths
        except (FolderError, GraphError) as exc:
            plan.destination_error = str(exc)

        if rule["kind"] == "empty_folders":
            for folder in find_empty_top_level_folders(index, protected_names):
                plan.matched_ids.append(folder["id"])
                plan.matched_names.append(folder["displayName"])
            if rule["delete_emptied_destination_subfolders"] and destination_folder is not None:
                for folder in find_empty_destination_children(
                    token, destination_folder["id"], mailbox["id"], ever_had_content,
                ):
                    plan.deletion_ids.append(folder["id"])
                    plan.deletion_names.append(folder["displayName"])
                for folder in find_emptied_source_folders(index, protected_names, ever_had_content):
                    plan.deletion_ids.append(folder["id"])
                    plan.deletion_names.append(folder["displayName"])
            rule_plans.append(plan)
            continue

        source = rule["source_folder"]
        if source not in source_cache:
            folders = resolve_message_source_folders(token, index, rule, protected_names)
            messages = []
            for folder in folders:
                messages.extend(list_messages(token, folder["id"], max_scan))
            scanned_total += len(messages)
            if scanned_total > max_scan:
                raise GraphError(f"max_scan_messages ({max_scan}) exceeded across source folders; stopped.")
            source_cache[source] = messages
            for message in messages:
                reason = protection_reason(message, mailbox["_protection"], run_time)
                if reason is not None:
                    protected_counts[reason] = protected_counts.get(reason, 0) + 1

        claimed = {rid for existing in rule_plans if existing.kind == "messages" and existing.source_folder == source
                   for rid in existing.matched_ids}
        for message in source_cache[source]:
            if message["id"] in claimed:
                continue
            if protection_reason(message, mailbox["_protection"], run_time) is not None:
                continue
            if rule_matches(message, rule["match"], run_time):
                plan.matched_ids.append(message["id"])
                received = message.get("receivedDateTime", "")
                if plan.oldest is None or received < plan.oldest:
                    plan.oldest = received
                if plan.newest is None or received > plan.newest:
                    plan.newest = received
        rule_plans.append(plan)

    return rule_plans, protected_counts


def cmd_preview(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    run_time = (
        datetime.fromisoformat(args.run_time.replace("Z", "+00:00"))
        if args.run_time else datetime.now(timezone.utc)
    )
    print(f"Run time (UTC): {run_time.isoformat()}")
    print("Note: sensitivity-label / retention-restriction inspection is not implemented; "
          "treat that as an open limitation for organizational mailboxes.")

    enabled = [m for m in config["mailboxes"] if m["enabled"]]
    if not enabled:
        print("Not configured; no mail accessed.")
        return 0

    for mailbox in enabled:
        mailbox["_protection"] = config["protection"]
        print(f"\nMailbox: {mailbox['id']}")
        try:
            token = ortie_token(mailbox["ortie_account"])
            plans, protected_counts = build_mailbox_plan(token, mailbox, config["max_scan_messages"], run_time)
        except (GraphError, FolderError) as exc:
            print(f"  STOPPED: {exc}")
            continue

        for plan in plans:
            count = len(plan.matched_ids)
            if plan.kind == "empty_folders":
                names = ", ".join(plan.matched_names) if plan.matched_names else "none"
                print(f"  Rule {plan.rule_id!r} (empty folders): any top-level folder -> "
                      f"{plan.destination_folder!r}: {count} matched" + (f" ({names})" if count else ""))
                if plan.deletion_ids:
                    del_names = ", ".join(plan.deletion_names)
                    print(f"    Now empty (already in destination, or superseded by it) - will be removed "
                          f"(soft-deleted to Deleted Items) on apply: {del_names}")
            else:
                print(f"  Rule {plan.rule_id!r}: {plan.source_folder!r} -> {plan.destination_folder!r}: "
                      f"{count} matched" + (f" (oldest {plan.oldest}, newest {plan.newest})" if count else ""))
            total = count + len(plan.deletion_ids)
            if total > config["max_moves_per_mailbox"]:
                print(f"    STOPPED for apply: exceeds max_moves_per_mailbox ({config['max_moves_per_mailbox']}).")
            if plan.destination_created:
                print(f"    Created destination folder(s): {', '.join(plan.destination_created)}")
            if plan.destination_error:
                print(f"    NOT READY for apply: {plan.destination_error}")

        if protected_counts:
            print("  Protected (not touched): " +
                  ", ".join(f"{reason}={n}" for reason, n in sorted(protected_counts.items())))
    return 0


@dataclass
class MoveOutcome:
    created_paths: list[str]
    moved: int = 0
    deleted: int = 0
    skipped: int = 0
    failed: int = 0
    uncertain: int = 0
    audit_records: list[dict] = field(default_factory=list)


def move_rule_group(token: str, mailbox: dict, rule: dict, config: dict, run_time: datetime) -> MoveOutcome:
    """Find, re-verify and move the matches for one mailbox/rule group.

    Shared by apply-group (one pre-approved group) and scheduled (every
    unattended_ok mailbox); the re-verification and caps are identical
    either way - only who is allowed to call this, and when, differs.
    """
    index = build_folder_index(token)
    destination_folder, created_paths = ensure_destination_folder(token, index, rule["destination_folder"])
    outcome = MoveOutcome(created_paths=created_paths)

    if rule["kind"] == "empty_folders":
        record_folder_history(mailbox["id"], index.folders)
        ever_had_content = load_folder_history(mailbox["id"])
        protected_names = protected_destination_names(mailbox)
        candidates = find_empty_top_level_folders(index, protected_names)
        destination_children = (
            find_empty_destination_children(token, destination_folder["id"], mailbox["id"], ever_had_content)
            if rule["delete_emptied_destination_subfolders"] else []
        )
        emptied_sources = (
            find_emptied_source_folders(index, protected_names, ever_had_content)
            if rule["delete_emptied_destination_subfolders"] else []
        )
        total = len(candidates) + len(destination_children) + len(emptied_sources)
        if total > config["max_moves_per_mailbox"]:
            raise GraphError(
                f"{total} empty folders exceed max_moves_per_mailbox "
                f"({config['max_moves_per_mailbox']}); refusing to move or remove any.")

        for folder in candidates:
            try:
                fresh = refetch_folder(token, folder["id"])
            except GraphError:
                outcome.skipped += 1
                continue
            if not is_empty_folder(fresh) or fresh.get("parentFolderId") == destination_folder["id"]:
                outcome.skipped += 1
                continue
            try:
                moved_folder = move_folder(token, folder["id"], destination_folder["id"])
            except GraphError:
                outcome.failed += 1
                continue
            if moved_folder.get("parentFolderId") == destination_folder["id"]:
                outcome.moved += 1
                outcome.audit_records.append({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "mailbox_id": mailbox["id"],
                    "rule_id": rule["id"],
                    "kind": "empty_folders",
                    "action": "moved",
                    "folder_name": folder["displayName"],
                    "destination_folder": rule["destination_folder"],
                    "original_folder_id": folder["id"],
                    "moved_folder_id": moved_folder.get("id"),
                })
            else:
                outcome.uncertain += 1

        for folder in destination_children:
            try:
                fresh = refetch_folder(token, folder["id"])
            except GraphError:
                outcome.skipped += 1
                continue
            if not is_empty_folder(fresh) or fresh.get("parentFolderId") != destination_folder["id"]:
                outcome.skipped += 1
                continue
            try:
                delete_folder(token, folder["id"])
            except GraphError:
                outcome.failed += 1
                continue
            outcome.deleted += 1
            outcome.audit_records.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "mailbox_id": mailbox["id"],
                "rule_id": rule["id"],
                "kind": "empty_folders",
                "action": "deleted",
                "origin": "destination_child",
                "folder_name": folder["displayName"],
                "destination_folder": rule["destination_folder"],
                "original_folder_id": folder["id"],
            })

        for folder in emptied_sources:
            try:
                fresh = refetch_folder(token, folder["id"])
            except GraphError:
                outcome.skipped += 1
                continue
            if not is_empty_folder(fresh):
                outcome.skipped += 1
                continue
            try:
                delete_folder(token, folder["id"])
            except GraphError:
                outcome.failed += 1
                continue
            outcome.deleted += 1
            outcome.audit_records.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "mailbox_id": mailbox["id"],
                "rule_id": rule["id"],
                "kind": "empty_folders",
                "action": "deleted",
                "origin": "emptied_source",
                "folder_name": folder["displayName"],
                "destination_folder": rule["destination_folder"],
                "original_folder_id": folder["id"],
            })
        return outcome

    source_folders = resolve_message_source_folders(token, index, rule, protected_destination_names(mailbox))
    eligible_folder_ids = {folder["id"] for folder in source_folders}
    messages = []
    for folder in source_folders:
        messages.extend(list_messages(token, folder["id"], config["max_scan_messages"]))
    candidates = [
        m for m in messages
        if protection_reason(m, mailbox["_protection"], run_time) is None
        and rule_matches(m, rule["match"], run_time)
    ]
    if len(candidates) > config["max_moves_per_mailbox"]:
        raise GraphError(f"{len(candidates)} matches exceed max_moves_per_mailbox "
                          f"({config['max_moves_per_mailbox']}); refusing to move any.")

    for message in candidates:
        try:
            fresh = refetch_message(token, message["id"])
        except GraphError:
            outcome.skipped += 1
            continue
        if fresh.get("parentFolderId") not in eligible_folder_ids:
            outcome.skipped += 1
            continue
        if protection_reason(fresh, mailbox["_protection"], run_time) is not None:
            outcome.skipped += 1
            continue
        if not rule_matches(fresh, rule["match"], run_time):
            outcome.skipped += 1
            continue
        try:
            moved_message = move_message(token, message["id"], destination_folder["id"])
        except GraphError:
            outcome.failed += 1
            continue
        if moved_message.get("parentFolderId") == destination_folder["id"]:
            outcome.moved += 1
            outcome.audit_records.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "mailbox_id": mailbox["id"],
                "rule_id": rule["id"],
                "kind": "messages",
                "source_folder": rule["source_folder"],
                "destination_folder": rule["destination_folder"],
                "original_message_id": message["id"],
                "moved_message_id": moved_message.get("id"),
            })
        else:
            outcome.uncertain += 1
    return outcome


def _audit_log_path(mailbox_id: str) -> Path:
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", mailbox_id.strip()) or "mailbox"
    return AUDIT_LOG_DIR / f"{safe_name}.jsonl"


def _folder_history_path(mailbox_id: str) -> Path:
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", mailbox_id.strip()) or "mailbox"
    return AUDIT_LOG_DIR / f"{safe_name}.folder_history.json"


def load_folder_history(mailbox_id: str) -> set[str]:
    """Folder IDs ever observed non-empty for this mailbox, across all runs.

    Graph exposes no folder creation timestamp, so this is the only way to
    tell "just created, never used" apart from "used, then emptied" - the
    only two ways an empty_folders deletion candidate can arise. A folder
    is only ever deleted if it appears here.
    """
    path = _folder_history_path(mailbox_id)
    try:
        return set(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else set()
    except (json.JSONDecodeError, OSError):
        return set()


def record_folder_history(mailbox_id: str, folders: list[dict]) -> None:
    non_empty_ids = {f["id"] for f in folders if f.get("totalItemCount", 0) > 0}
    if not non_empty_ids:
        return
    path = _folder_history_path(mailbox_id)
    existing = load_folder_history(mailbox_id)
    updated = existing | non_empty_ids
    if updated == existing:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(updated)), encoding="utf-8")


def append_audit_log(mailbox_id: str, audit_records: list[dict]) -> None:
    if not audit_records:
        return
    path = _audit_log_path(mailbox_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for record in audit_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_apply_group(args: argparse.Namespace) -> int:
    if not args.yes:
        print("Refusing to run without --yes (explicit, pre-obtained per-group approval).", file=sys.stderr)
        return 1
    config = load_config(args.config)
    run_time = datetime.fromisoformat(args.run_time.replace("Z", "+00:00"))

    mailbox = next((m for m in config["mailboxes"] if m["id"] == args.mailbox and m["enabled"]), None)
    if mailbox is None:
        print(f"ERROR: mailbox {args.mailbox!r} is not configured or not enabled.", file=sys.stderr)
        return 1
    rule = next((r for r in mailbox["rules"] if r["id"] == args.rule and r["enabled"]), None)
    if rule is None:
        print(f"ERROR: rule {args.rule!r} is not configured or not enabled for this mailbox.", file=sys.stderr)
        return 1

    mailbox["_protection"] = config["protection"]
    token = ortie_token(mailbox["ortie_account"])
    try:
        outcome = move_rule_group(token, mailbox, rule, config, run_time)
    except (GraphError, FolderError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if outcome.created_paths:
        print(f"Created destination folder(s): {', '.join(outcome.created_paths)}")
    append_audit_log(mailbox["id"], outcome.audit_records)

    print(f"Mailbox {mailbox['id']!r} rule {rule['id']!r}: "
          f"moved={outcome.moved} deleted={outcome.deleted} skipped={outcome.skipped} "
          f"failed={outcome.failed} uncertain={outcome.uncertain}")
    return 0 if outcome.failed == 0 and outcome.uncertain == 0 else 1


def cmd_scheduled(args: argparse.Namespace) -> int:
    """Unattended run for a cron job - no --yes, no agent, no ask_user.

    Only ever acts on a mailbox the owner has explicitly marked
    `unattended_ok: true` in their own private config; every mailbox is
    still capped by max_moves_per_mailbox and every move is appended to
    logs/outlook_cleanup/<mailbox>.jsonl for audit. Still never deletes.
    """
    config = load_config(args.config)
    run_time = datetime.now(timezone.utc)
    print(f"Run time (UTC): {run_time.isoformat()}")

    overall_ok = True
    for mailbox in config["mailboxes"]:
        if not mailbox["enabled"]:
            continue
        if not mailbox["unattended_ok"]:
            print(f"Mailbox {mailbox['id']!r}: unattended_ok is false; skipped. "
                  f"Use interactive apply for this mailbox.")
            continue

        mailbox["_protection"] = config["protection"]
        print(f"\nMailbox: {mailbox['id']}")
        try:
            token = ortie_token(mailbox["ortie_account"])
        except GraphError as exc:
            print(f"  STOPPED: {exc}")
            overall_ok = False
            continue

        for rule in mailbox["rules"]:
            if not rule["enabled"]:
                continue
            try:
                outcome = move_rule_group(token, mailbox, rule, config, run_time)
            except (GraphError, FolderError) as exc:
                print(f"  Rule {rule['id']!r}: STOPPED: {exc}")
                overall_ok = False
                continue
            if outcome.created_paths:
                print(f"  Rule {rule['id']!r}: created {', '.join(outcome.created_paths)}")
            append_audit_log(mailbox["id"], outcome.audit_records)
            print(f"  Rule {rule['id']!r}: moved={outcome.moved} deleted={outcome.deleted} "
                  f"skipped={outcome.skipped} failed={outcome.failed} uncertain={outcome.uncertain}")
            if outcome.failed or outcome.uncertain:
                overall_ok = False
    return 0 if overall_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_configure = sub.add_parser("configure")
    p_configure.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)

    p_preview = sub.add_parser("preview")
    p_preview.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    p_preview.add_argument("--run-time", default=None, help="ISO8601 UTC; reuse for a matching apply-group run")

    p_apply = sub.add_parser("apply-group")
    p_apply.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    p_apply.add_argument("--mailbox", required=True)
    p_apply.add_argument("--rule", required=True)
    p_apply.add_argument("--run-time", required=True, help="ISO8601 UTC, exactly as printed by preview")
    p_apply.add_argument("--yes", action="store_true")

    p_scheduled = sub.add_parser("scheduled")
    p_scheduled.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)

    args = parser.parse_args(argv)
    try:
        if args.command == "configure":
            return configure(args.config)
        if args.command == "preview":
            return cmd_preview(args)
        if args.command == "apply-group":
            return cmd_apply_group(args)
        if args.command == "scheduled":
            return cmd_scheduled(args)
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
