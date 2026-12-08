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
    "enabled": true,
    "rules": [ /* see 1.5 */ ]
  }
]
```

- `id` — a label you choose for this mailbox entry. Use `me` for the
  connector's own signed-in account; any other value needs its own
  authorized connector session or verified delegated/shared-mailbox access
  for that exact address — it is never resolved implicitly.
- `enabled` — set `true` to let this mailbox run; `false` keeps the entry
  validated but never accessed.
- `rules` — an ordered array (see **1.5**). The **first enabled matching
  rule wins**; later rules never see a message a prior rule already claimed.

## **1.5 Rule fields**

```json
{
  "id": "old-newsletters",
  "enabled": true,
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Newsletters",
  "match": { /* see 1.6 */ }
}
```

- `id` — unique within the mailbox; used only in reports.
- `enabled` — `false` disables just this one rule.
- `source_folder` — `inbox`, `inbox/<subfolder>` (e.g. `inbox/Receipts`), or
  a top-level folder name you manage yourself (e.g. `DSV`, `Hetzner`).
  Sent, Drafts, Deleted Items, Junk, Outbox, Archive, Calendar, Contacts,
  Tasks, Notes and similar system folders can never be a source. If a name
  matches more than one folder in your mailbox, the rule is rejected as
  ambiguous rather than guessing.
- `destination_folder` — must start with `HAP Cleanup/`, e.g.
  `HAP Cleanup/Newsletters`. The folder must already exist in Outlook before
  `apply` runs; the workflow never creates or substitutes a folder silently.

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
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Newsletters",
  "match": {
    "min_age_days": 30,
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
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Notifications",
  "match": {
    "min_age_days": 14,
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
  "source_folder": "inbox",
  "destination_folder": "HAP Cleanup/Shipping",
  "match": {
    "min_age_days": 21,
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

## **1.8 Running the workflow**

1. `hap-outlook-cleanup configure` — create or review your private config;
   no mailbox is touched.
2. Edit `config/hap_outlook_cleanup.local.json`: set `enabled: true` on
   the mailbox and each rule you want active, and replace the example
   filters with your own. The file is `.gitignore`-excluded, so editing it
   never touches Git.
3. In Outlook, create every `destination_folder` you enabled, under
   `HAP Cleanup/` in that same mailbox.
4. `hap-outlook-cleanup daily` (or `preview`) — read-only plan: counts per
   rule, oldest/newest match, and protected-message counts. Nothing moves.
5. `hap-outlook-cleanup apply` — review the same plan, then approve each
   mailbox/rule group individually. Only messages re-verified at apply time
   are moved; nothing is ever deleted.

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
