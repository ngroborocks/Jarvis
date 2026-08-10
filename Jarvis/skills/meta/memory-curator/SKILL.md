---
name: memory-curator
description: Review the vault and surface notes to curate.
tools: vault_review, vault_search, vault_recall
---

# Memory Curator

Review the tier-three vault: `vault_review` (`tools/meta.py`) reports note counts
+ recent raw captures; `vault_search`/`vault_recall` (existing, local) pull
specific notes. All read-only.

## Deferred: promoting raw → wiki (a write that moves a file)

`vault.promote()` moves a raw capture into the wiki (content preserved, but it
removes the raw original). Because it is a file-moving WRITE, it is left as a
**confirm-gated TODO** rather than wired to run unattended — the review half works
now and tells Neil which notes look worth promoting.

## FORGET-ALL / safety
The vault is FORGET-protected; review never deletes. Only a guarded PURGE removes
vault content.

## Failure modes (all spoken)
- Empty/unreadable vault → an explicit spoken line, never a traceback.

## TODO
- Confirm-gated `vault_promote(name)` (needs Neil's sign-off).
