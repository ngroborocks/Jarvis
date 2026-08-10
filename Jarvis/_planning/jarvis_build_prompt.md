# Jarvis — Master Build Prompt (Vault + Skill Scaffolding)

You are working in the **Jarvis** repo. Two reference docs sit in `_planning/`:

- `_planning/dispatch_vault_build.md` — full spec + test plan for the vault (tier-three memory).
- `_planning/jarvis_skill_catalog.md` — catalog of ~100 skills to scaffold.

**Read both files completely before writing any code.**

---

## Context

Jarvis is a local-first voice assistant. Memory has three tiers:

1. **Working memory** — live, in RAM. Wiped by FORGET-ALL.
2. **Journal** (`journal.md`) — append-only chronological recovery log. Survives FORGET-ALL.
3. **Long-term knowledge** — does not exist yet. **You are building it now as a vault.**

The **Supervisor** owns the kill switches (STOP / FORGET-ALL / PURGE), which route around
the LLM. **The Supervisor is safety-critical.**

## Hard rules

- Work on a new branch **`feat/vault-and-skills`**. Never commit to main.
- Small, reviewable commits, one concern each, clear messages.
- **Do NOT change existing kill-switch behavior in the Supervisor.** You may ADD a guard that
  excludes `vault/` (and the skill folders) from the FORGET-ALL wipe, and you must VERIFY it
  with a test. If excluding the vault would require editing *existing* Supervisor logic, STOP,
  leave a `# HUMAN REVIEW:` comment, and note it in the PR — do not edit it.
- FORGET-ALL must never touch `vault/` or the skill folders. Only the guarded PURGE may delete
  the vault.
- Type hints throughout. Isolate each external concern behind one swappable module.
- **Do not merge.** Leave the PR for human review.

---

## Sequencing — do in order, commit between

### Job 1 — Build the vault
Implement exactly what `_planning/dispatch_vault_build.md` specifies: the `vault/` tree
(`raw/ wiki/ outputs/`), `memory/vault.py` with the documented interface (`capture`, `promote`,
`write_output`, `read`, `search`, `linked`), dispatch write-back, fast-lane read with **no API
escalation**, the additive Supervisor guard, and all 8 tests. **All vault tests must pass
before starting Job 2.**

### Job 2 — Scaffold the skills
From `_planning/jarvis_skill_catalog.md`, generate the skill tree. For every skill entry:

- Create `skills/<branch>/<skill-name>/SKILL.md`.
- Give each SKILL.md YAML frontmatter (`name`, `description`) where `description` is the
  catalog one-liner — this is what the router uses to lazy-load it.
- **Stubs only**: a short body describing intent plus a `## TODO`. Do not implement skill logic.
- For **info-only** skills (the medical, legal, finance/money, health, and security branches),
  bake the limit into the description AND a `## Boundaries` section: the skill surfaces and
  organizes information and does NOT diagnose, prescribe, give financial or legal advice, or
  perform offensive security actions — it defers to a qualified professional.
- Wire the tree into the existing skill loader so skills are discoverable + lazy-loaded. If no
  loader exists, create a minimal `skills/registry.py` that walks the tree and reads frontmatter.

Add a test that the registry discovers every scaffolded skill and that each SKILL.md has valid
frontmatter with a non-empty description.

## Optional parallelism
You may spawn subagents to run Job 1 and the Job 2 scaffolding in parallel if faster — but in
the final state, every vault test and the registry test must pass.

---

## Done means

- Branch `feat/vault-and-skills` with small commits.
- Vault implemented + all 8 vault tests passing.
- ~100 skill folders scaffolded with valid frontmatter + registry discovery test passing.
- A `README.md` note covering the vault and the skill tree, with how to run all tests.
- A PR description listing: (1) the vault tracked-vs-gitignored decision (default **tracked**,
  flagged for the human), (2) any Supervisor change you stopped on per the additive-only rule,
  and (3) a count of skills scaffolded per branch.
