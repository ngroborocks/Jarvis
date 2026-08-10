# Jarvis — Skill Catalog

Each entry = one folder with a `SKILL.md`, lazy-loaded (Claude pulls only what the moment
needs). **For now, the smart lane (Claude API) handles all of these — no training required to
stand them up.** The high-frequency ones (flagged ⚡) are your first distillation candidates:
once a skill fires enough, distill a local 1B specialist for it onto the GPUs.

A few branches carry **info-only guardrails** — bake the limit into the SKILL.md so the skill
surfaces information and organizes it, but never poses as a doctor/lawyer/advisor.

---

## 1. Expert Knowledge & Research
- `finance-markets` — track tickers, summarize earnings, explain instruments *(info, not advice)*
- `economics` — macro concepts, indicator explainers
- `legal-reference` — explain legal concepts, summarize contracts, find statutes *(info, not legal advice)*
- `medical-reference` — symptom info, drug-interaction lookup, term explainer *(info, not diagnosis — defers to clinicians)*
- `science-research` — pull papers, summarize abstracts, explain findings
- `math` — solve, explain, step-through derivations
- `history` — facts, timelines, context
- `geopolitics` — country briefs, conflict context, policy summaries
- `philosophy` — concept explainers, argument mapping

## 2. Development & Engineering
- `coding-general` ⚡ — write, explain, refactor code
- `code-review` ⚡ — review diffs, flag issues
- `debugging` ⚡ — analyze stack traces, reproduce, fix
- `devops` — CI/CD, deploy scripts, infra
- `database` — schema design, queries, migrations
- `web-scraping` — structured extraction (Playwright lane)
- `api-integration` — wire up third-party APIs
- `testing` — generate + run tests
- `tech-docs` — READMEs, technical documentation
- `regex` — build + explain patterns
- `shell` ⚡ — PowerShell / bash one-liners and scripts

## 3. System & Machine Control  *(desktop co-pilot core)*
- `file-ops` ⚡ — find, move, rename, organize files
- `process-control` ⚡ — launch / kill apps, manage windows
- `screen-read` — capture + understand what's on screen
- `input-automation` — background / window-targeted input injection
- `system-monitor` ⚡ — CPU / GPU / RAM / disk / temp readouts (feeds the HUD)
- `clipboard` — read, transform, write clipboard
- `backup` — snapshot + restore important dirs
- `gpu-manager` — assign roles across the 5090 + 4070 Ti

## 4. Communication
- `email-triage` ⚡ — summarize inbox, draft replies, flag priority (Gmail)
- `calendar` ⚡ — schedule, reschedule, brief the day (Google Calendar)
- `messaging` — Discord / Slack draft + send
- `contacts` — look up + remember details
- `meeting-notes` — transcribe → summarize → extract actions

## 5. Information & Awareness
- `news` ⚡ — daily brief by topic, breaking alerts (DuckDuckGo backend)
- `weather` ⚡ — current + forecast briefs
- `stocks-watch` — price alerts, portfolio glance *(info, not advice)*
- `web-search` ⚡ — general gated search
- `monitoring` — watch a page / feed / repo, notify on change (ntfy)
- `summarize-url` — fetch + condense any link

## 6. Content & Creative
- `writing` ⚡ — essays, posts, scripts, copy
- `editing` — proofread, tighten, restyle
- `brainstorm` — idea generation
- `video-prep` ⚡ — titles, thumbnails, descriptions (content workflow)
- `transcription` — audio → text
- `translation` — language ↔ language
- `image-prompt` — craft prompts for image models
- `naming` — name projects, vars, products

## 7. Productivity & Personal Ops
- `tasks` ⚡ — capture, organize, prioritize to-dos
- `notes` ⚡ — quick capture into the vault (`raw/`)
- `reminders` — time / context-based nudges
- `planning` — break goals into steps
- `daily-brief` ⚡ — morning rollup (calendar + news + tasks + weather)
- `focus` — pomodoro, distraction-blocking
- `journaling` — guided reflection prompts (writes to vault)

## 8. Home & IoT  *(optional — needs Home Assistant or similar)*
- `smart-home` — lights / thermostat / plugs
- `network` — check devices, speed, uptime

## 9. Entertainment & Media
- `music` — Spotify control + recommendations
- `gaming` — Steam launch, library, the Valorant + OBS routine
- `streaming-control` — OBS scenes, start / stop stream
- `recommendations` — movies, shows, games, books

## 10. Health & Wellness  *(informational — defers to professionals)*
- `symptom-log` — track symptoms over time *(info, not diagnosis)*
- `medication-tracker` — schedule + interaction lookup *(info, not prescribing)*
- `fitness` — workout logging, plan structure *(general, not clinical)*
- `nutrition` — meal logging, general info
- `sleep` — track + general hygiene tips

## 11. Learning & Education
- `explainer` ⚡ — ELI5 or deep-dive any topic
- `tutor` — quiz, spaced repetition, practice problems
- `language-learning` — drills, conversation practice
- `flashcards` — generate + review (feeds vault)
- `skill-tracker` — track what you're learning

## 12. Travel & Local
- `trip-planning` — itineraries, logistics
- `maps-local` — find places, directions
- `booking-research` — flights / hotels comparison *(research, not purchasing)*

## 13. Security & Privacy  *(defensive only)*
- `password-hygiene` — strength checks, breach lookup
- `privacy-audit` — what's exposed, cleanup steps
- `backup-verify` — confirm backups are current
- `update-check` — flag outdated / vulnerable software

## 14. Money Ops
- `invoicing` — generate + track invoices
- `expense-report` — categorize + total
- `subscription-audit` — find recurring charges

## 15. Meta & Self-Management  *(Jarvis managing itself)*
- `routine-builder` — create / edit named routines (routine engine)
- `skill-manager` — add / edit / list skills
- `memory-curator` — promote `raw/` → `wiki/` in the vault
- `dispatch-manager` — fire + track headless Claude Code jobs
- `self-diagnostics` — health-check own modules
- `usage-report` — which skills fire most → **picks your distillation targets**

---

### How this feeds the rest of the plan
1. Scaffold folders + SKILL.md stubs (an agent can generate the stubs from this catalog).
2. Smart lane handles every skill from day one.
3. `usage-report` surfaces the heavy hitters.
4. Distill 1B specialists for those onto the 5090 / 4070 Ti — they go local, fast, free.
5. Everything else keeps escalating, as designed.
