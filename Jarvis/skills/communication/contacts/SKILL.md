---
name: contacts
description: Keep and look up a personal address book.
tools: contact_add, contact_lookup
---

# Contacts

A personal address book in the vault (`vault/contacts.md`) via
`tools/contacts.py`.

## How it works
- `contact_add(spec)` — add a contact; spec is `name :: detail`
  (phone/email/note).
- `contact_lookup(query)` — find contacts by name or detail.

Local only — the current Google link is read-only Gmail/Calendar (no Contacts
scope), so contacts live in the FORGET-protected vault and **survive FORGET-ALL**.

## Failure modes (all spoken, never silent)
- Empty / one-sided spec → asks for name + detail. No match → explicit line.
- I/O error → a spoken ToolError, never a traceback.

## TODO
- Optional Google Contacts sync (needs an added OAuth scope + Neil's sign-off).
