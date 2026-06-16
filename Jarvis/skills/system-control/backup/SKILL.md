---
name: backup
description: Back up files/folders. (DEFERRED — write scope.)
---

# Backup

Copy important files/folders to a backup location.

## Status: DEFERRED — write/destructive scope

A backup WRITES files (and a bad copy can overwrite a good one), so per the batch
rules it is **not built unattended**. Flagged here as a confirm-gated TODO.

When built it must:
- Use the **confirm gate** before writing, and never overwrite without
  confirmation (Phase-4 rule).
- Refuse the protected Jarvis folder as a source or target (rule #8).
- Verify the copy (size/hash) and report what was backed up — pairs with the
  `backup-verify` security skill.

Until then Jarvis does NOT perform backups.

## TODO
- Build the confirm-gated copy+verify backup (needs Neil's sign-off).
