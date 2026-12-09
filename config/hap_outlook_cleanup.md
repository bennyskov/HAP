# **1. Outlook Cleanup Configuration Tutorial**

## **1.1 Overview**

This guide explains every field in
[hap_outlook_cleanup.json](hap_outlook_cleanup.json) and walks through worked
examples. The full validation contract lives in
[hap-outlook-cleanup](../.github/skills/hap-outlook-cleanup/SKILL.md) **1.4**;
this document only explains and illustrates it — it is not a second source of
truth. If the two ever disagree, the skill file wins.

Your own, editable copy lives inside this project at
`config/hap_outlook_cleanup.local.json`, excluded by `.gitignore` so it is
never committed. It starts as a copy of
[hap_outlook_cleanup.json](hap_outlook_cleanup.json) with every mailbox and
rule disabled. Edit that local copy — never remove its `.gitignore` entry,
and never put real mailbox IDs, addresses, or domains into the tracked
template.

## **1.2 Top-level fields**

| Field | Type | Meaning |
| --- | --- | --- |
| `version` | integer, must be `1` | Config format version. |
| `max_scan_messages` | integer, 1–10000 | Per-mailbox cap on how many messages a run may list. A mailbox that exceeds this stops with an error instead of scanning partially. |
| `max_moves_per_mailbox` | integer, 1–500, ≤ `max_scan_messages` | Per-mailbox cap on how many messages one `apply` run may move. A plan over this limit is never silently truncated — it stops instead. |
| `protection` | object | Mailbox-wide safety rules (see **1.3**). Always wins over every rule match. |
| `mailboxes` | array, may be empty | One entry per mailbox to manage (see **1.4**). |

## **1.3 The `protection` section**

```json
"protection": {
  "keep_unread": true,
  "keep_flagged": true,
  "keep_attachments": true,
  "sender_addresses": [],
  "sender_domains": []
}
```

- `keep_unread`, `keep_flagged`, `keep_attachments` — booleans. Keep all
  three `true` unless you deliberately want cleanup to touch unread, flagged,
  or attachment-bearing mail; this is the single biggest safety switch.
- `sender_addresses` / `sender_domains` — arrays of addresses or domains that
  are **never** moved by any rule, in any mailbox, regardless of a rule
  matching. Use this for people or systems you never want auto-sorted, e.g.
  `"sender_addresses": ["manager@example.com"]` or
  `"sender_domains": ["legal.example.com"]`.

Protection is evaluated before any rule and always wins — a message that
matches both a cleanup rule and a protection entry is never moved.

## **1.4 Mailboxes and rules**

```json
"mailboxes": [
  {
    "id": "me",
    "ortie_account": "benny",
    "enabled": true,
    "unattended_ok": false,
    "rules": [ /* see 1.5 */ ]
  }
]
```

- `id` — a label you choose for this mailbox entry; used only in reports
  and in `apply-group --mailbox`.
- `ortie_account` — the name of a local `ortie` account
  (`ortie configure -a <name>`) already granted Graph `Mail.ReadWrite` for
  this exact mailbox. This is what actually selects the account — `id` is
  just a label. Another mailbox needs its own `ortie` account with verified
  access (delegated or shared-mailbox, as appropriate); it is never
  resolved implicitly.
- `enabled` — set `true` to let this mailbox run; `false` keeps the entry
  validated but never accessed.
- `unattended_ok` — leave `false` unless you want `scripts/outlook_cleanup.py
  scheduled` (e.g. from cron, with no chat/approval involved) to move mail
  for this mailbox automatically. See **1.10** before changing this —
  it's a deliberate, one-time policy decision you make yourself, not
  something the skill or an agent ever sets for you.
- `rules` — an ordered array (see **1.5**). The **first enabled matching
  rule wins**; later rules never see a message a prior rule already claimed.

## **1.5 Rule fields**

```json
{
  "id": "old-newsletters",
  "enabled": true,
  "kind": "messages",
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Newsletters",
  "match": { /* see 1.6 */ }
}
```

- `id` — unique within the mailbox; used only in reports.
- `enabled` — `false` disables just this one rule.
- `kind` — `"messages"` (the usual case, shown above) or `"empty_folders"`
  (see **1.11**, a different shape with no `match` object).
- `source_folder` — for `kind: "messages"`: `inbox`, `inbox/<subfolder>`
  (e.g. `inbox/Receipts`), or a top-level folder name you manage yourself
  (e.g. `DSV`, `Hetzner`). Sent, Drafts, Deleted Items, Junk, Outbox,
  Archive, Calendar, Contacts, Tasks, Notes and similar system folders can
  never be a source — checked by both Graph's well-known folder ID *and*
  its plain-English display name, since a real mailbox can have both (a
  localized well-known junk folder *and* a separate, ordinary folder
  literally named "Junk" — only the display-name check catches the
  second one). If a name matches more than one folder in your mailbox,
  the rule is rejected as ambiguous rather than guessing.
- `destination_folder` — must start with `HAP Cleanup/`, e.g.
  `HAP Cleanup/Newsletters`. Unlike `source_folder`, this one is created
  automatically if missing (every `preview` and `apply` run checks and
  creates it) — an empty folder touches no mail, so it needs no approval.
  Only the exact missing segments are created; a name that's ambiguous
  (matches more than one existing folder) still stops the rule rather than
  guessing or duplicating.

## **1.6 The `match` object**

```json
"match": {
  "min_age_days": 30,
  "match_all": false,
  "sender_addresses": [],
  "sender_domains": ["news.example.com"],
  "subject_contains": ["newsletter"],
  "subject_not_contains": ["invoice", "receipt", "security"]
}
```

| Field | Matching rule |
| --- | --- |
| `min_age_days` | Message must be at least this many full days old (UTC, not calendar-day rounding). |
| `match_all` | `true` means every message in the folder that is old enough qualifies — no sender or subject condition at all. See below for the rules this imposes. |
| `sender_addresses` | Case-insensitive exact match on the full address. |
| `sender_domains` | Case-insensitive exact match on the sender's domain only — `news.example.com` matches `offers@news.example.com`, not `promo@mail.news.example.com` or `othernews.example.com`. |
| `subject_contains` | Case-insensitive literal substring match. No wildcards or regex. |
| `subject_not_contains` | Any match here excludes the message, even if everything else matches. |

Rules of combination:

- An **empty array** means "no condition from this field" — it never
  narrows the match.
- A **non-empty array** matches if **any** of its entries match (OR).
- `min_age_days` plus every non-empty positive field (`sender_addresses`,
  `sender_domains`, `subject_contains`) must **all** match together (AND).
- Every rule needs **at least one** non-empty field among
  `sender_addresses`, `sender_domains`, or `subject_contains` —
  **unless** `match_all` is `true`. Setting `match_all: true` is how you
  deliberately say "everything in this folder, once it's old enough" — it
  requires `sender_addresses`, `sender_domains` and `subject_contains` to
  all be empty, so it can never happen by accident.
- `subject_not_contains` is a pure veto: any match there removes the
  message from this rule, no matter what else matched — including under
  `match_all: true`, so you can still protect a specific topic inside an
  otherwise fully-archived folder.

## **1.7 Worked examples**

**A — Old newsletters from one domain, by subject:**

```json
{
  "id": "old-newsletters",
  "enabled": true,
  "kind": "messages",
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Newsletters",
  "match": {
    "min_age_days": 30,
    "match_all": false,
    "sender_addresses": [],
    "sender_domains": ["news.example.com"],
    "subject_contains": ["newsletter"],
    "subject_not_contains": ["invoice", "receipt", "security"]
  }
}
```
Matches mail from `news.example.com`, at least 30 days old, with
"newsletter" in the subject — unless the subject also mentions invoice,
receipt, or security.

**B — One known sender, by exact address:**

```json
{
  "id": "old-build-notifications",
  "enabled": true,
  "kind": "messages",
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Notifications",
  "match": {
    "min_age_days": 14,
    "match_all": false,
    "sender_addresses": ["builds@example.com"],
    "sender_domains": [],
    "subject_contains": ["build completed"],
    "subject_not_contains": ["failed", "security", "action required"]
  }
}
```
Matches only `builds@example.com`, at least 14 days old, subject contains
"build completed", and never a failed/security/action-required build.

**C — Subject-only rule across any sender:**

```json
{
  "id": "old-shipping-updates",
  "enabled": true,
  "kind": "messages",
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Shipping",
  "match": {
    "min_age_days": 21,
    "match_all": false,
    "sender_addresses": [],
    "sender_domains": [],
    "subject_contains": ["your package has been delivered"],
    "subject_not_contains": ["damage", "delayed"]
  }
}
```
Matches any sender, as long as the subject contains the delivery phrase and
the message is old enough; excludes damage/delay messages so they stay
visible.

**D — Protecting someone from every rule:**

```json
"protection": {
  "keep_unread": true,
  "keep_flagged": true,
  "keep_attachments": true,
  "sender_addresses": ["manager@example.com"],
  "sender_domains": ["legal.example.com"]
}
```
Mail from `manager@example.com` or any `legal.example.com` address is never
moved, no matter which rule it would otherwise match.

**E — Archive a whole folder by age alone (no permanent deletion):**

```json
{
  "id": "dsv-older-than-1-year",
  "enabled": true,
  "kind": "messages",
  "source_folder": "DSV",
  "destination_folder": "HAP Cleanup/DSV",
  "match": {
    "min_age_days": 365,
    "match_all": true,
    "sender_addresses": [],
    "sender_domains": [],
    "subject_contains": [],
    "subject_not_contains": []
  }
}
```
Matches every message in the top-level `DSV` folder that is at least a year
old, regardless of sender or subject. This workflow never deletes mail
itself — once these land in `HAP Cleanup/DSV`, review them, then empty that
folder yourself in Outlook if you want them gone for good. Repeat the same
pattern with a different `id`, `source_folder` and `destination_folder`
(e.g. `HAP Cleanup/Hetzner`) for another folder.

**F — Consolidate every empty top-level folder into HAP Cleanup:**

```json
{
  "id": "consolidate-empty-folders",
  "enabled": true,
  "kind": "empty_folders",
  "source_folder": "*",
  "destination_folder": "HAP Cleanup",
  "delete_emptied_destination_subfolders": true
}
```
No `match` object — this rule kind finds every top-level folder with zero
messages and zero child folders, anywhere in the mailbox, and moves the
**folder itself** (not messages) into `HAP Cleanup`. `source_folder` must
be exactly `"*"` for this kind (scanning a specific parent only is not yet
supported). It never touches Inbox, Drafts, Sent Items, Deleted Items,
Junk, Outbox, Archive, or similar system folders — checked by both
Graph's well-known folder ID and its plain-English display name, since a
real mailbox can have *both* a localized well-known junk folder and a
separate, ordinary folder literally named "Junk". It also never sweeps up
a folder whose name is already used in one of this mailbox's own
configured destinations — so if a `messages` rule above empties the
top-level `DSV` folder, this rule won't also move that now-empty `DSV`
folder into `HAP Cleanup`, which would otherwise collide with the already
non-empty `HAP Cleanup/DSV`.

`delete_emptied_destination_subfolders` is the other direction: once
you've reviewed a destination subfolder like `HAP Cleanup/DSV` and
emptied it yourself in Outlook, there's nowhere further to move that now-
empty folder — it's already at its destination. With this set to `true`,
the rule deletes it instead via Graph's `mailFolder: delete`, which is
still just a reversible soft-delete (Exchange moves the empty folder shell
to Deleted Items, exactly like deleting a folder in Outlook itself) —
there's no mail left inside it to lose. Leave this `false` (the default)
if you'd rather keep reviewed destination subfolders around indefinitely.

The same flag also cleans up the *other* side of the collision protection
above: once a `messages` rule's own source folder (e.g. "DSV", "zanox")
has had every message moved out of it, that top-level folder is now empty
but permanently protected from being swept into `HAP Cleanup` — moving it
there would collide with the `HAP Cleanup/DSV` or `HAP Cleanup/zanox` that
already holds its messages. Left alone, it would sit empty forever. With
`delete_emptied_destination_subfolders: true`, the rule deletes that
emptied source folder too (same reversible soft-delete), since its job is
done and its content already lives safely under `HAP Cleanup`.

## **1.8 Running the workflow**

1. `hap-outlook-cleanup configure` — runs
   `scripts/outlook_cleanup.py configure`; creates or reviews your private
   config. No mailbox is touched.
2. Run `ortie configure -a <name>` once for each mailbox you want to manage
   (see [hap-bitwarden-secrets](../.github/skills/hap-bitwarden-secrets/SKILL.md)
   for the sibling pattern of keeping credentials in local tooling, not
   this repo). Edit `config/hap_outlook_cleanup.local.json`: set
   `ortie_account` to that name, `enabled: true` on the mailbox and each
   rule you want active, and replace the example filters with your own.
   The file is `.gitignore`-excluded, so editing it never touches Git.
3. `hap-outlook-cleanup daily` (or `preview`) — runs
   `scripts/outlook_cleanup.py preview`: a read-only plan with counts per
   rule, oldest/newest match, and protected-message counts. It also creates
   any missing `destination_folder` under `HAP Cleanup/` for you (an empty
   folder touches no mail, so this needs no approval) — but no message ever
   moves. Note the printed run time.
4. `hap-outlook-cleanup apply` — the agent reviews the same plan, asks you
   to approve each mailbox/rule group individually, then runs
   `scripts/outlook_cleanup.py apply-group --mailbox <id> --rule <rule id>
   --run-time <the preview's run time> --yes` once per approved group.
   Every message is re-verified immediately before it moves; nothing is
   ever deleted.

## **1.9 Common validation errors**

- **Unknown field** — only the fields shown above are accepted; typos or
  extra keys are rejected, not ignored.
- **Duplicate `id`** — mailbox IDs must be unique across `mailboxes`; rule
  IDs must be unique within their mailbox.
- **Rule with no positive filter** — add at least one of
  `sender_addresses`, `sender_domains`, or `subject_contains`, or set
  `match_all: true` with all three left empty.
- **`match_all` combined with a filter** — `match_all: true` requires
  `sender_addresses`, `sender_domains` and `subject_contains` to all be
  empty arrays; it cannot be mixed with a sender/subject filter.
- **Destination outside `HAP Cleanup/`** — every `destination_folder` must
  start with `HAP Cleanup/`.
- **Source is a reserved system folder** — `source_folder` must be `inbox`,
  an `inbox/<subfolder>` path, or a top-level folder you manage yourself;
  Sent, Drafts, Deleted Items, Junk and similar system folders are rejected.
- **Wildcard or regex in a filter** — filters are literal, case-insensitive
  text only; patterns like `*@example.com` or `news\.` are rejected.
- **Unknown or missing `kind`** — every rule needs `kind: "messages"` or
  `kind: "empty_folders"`; there is no default.
- **`empty_folders` rule with a `match` object, or wrong `source_folder`** —
  this kind requires no `match` object at all, and `source_folder` must be
  exactly `"*"`.
- **`empty_folders` rule missing `delete_emptied_destination_subfolders`** —
  this boolean is required (ship it `false` unless you want reviewed
  destination subfolders deleted once you've emptied them yourself).

## **1.10 Unattended scheduling (no approval, by deliberate policy)**

By default, moving mail always needs a live "yes" — `apply` asks you to
approve each mailbox/rule group, and an unattended invocation (no answer,
no response) always moves nothing. This is the same reason real mail
systems don't ask for approval on every run either: a human approves the
**policy** once (e.g. an Exchange retention rule), and the system then runs
automatically — bounded by hard caps, fully reversible, and logged for
review, never gated live.

To get that for a mailbox here:

1. Run `preview` and `apply` normally for a while first, so you trust the
   rules' matching logic on real mail before removing the live check.
2. Edit `config/hap_outlook_cleanup.local.json` yourself and set
   `"unattended_ok": true` on that mailbox. This file is never touched by
   the skill or an agent on your behalf — it's your explicit, one-time
   policy sign-off, recorded in the file you edited.
3. Run `python3 scripts/outlook_cleanup.py scheduled` — directly, with no
   agent and no chat involved. It only acts on mailboxes with
   `unattended_ok: true`; every other enabled mailbox is skipped and
   reported, not silently applied.
4. Every move is still capped by `max_moves_per_mailbox`, still re-verified
   immediately beforehand, and still only ever a **move** — never a
   delete. Instead of a live approval, you get an audit trail: one JSON
   line per moved message in `logs/outlook_cleanup/<mailbox>.jsonl`
   (git-ignored, like the rest of `logs/`), so you can review what moved
   after the fact.
5. Wiring `scheduled` into an actual cron job or launchd agent is up to
   you — this skill doesn't install one, and doesn't touch HAP's existing
   daily routine to do it.
