"""
Multi-agent planning COUNCIL — isolated experiment harness (NOT wired into live
Jarvis). A small set of reasoning roles (Decomposer, Plan Analyst, Goal Keeper,
Strategist) propose and critique a plan; a Mechanical Verifier fact-checks where
a real check exists (never guesses a pass); a Safety Guard blocks irreversible
actions before they run; and every run logs candidate traces for a HUMAN to grade
via the `review` CLI.

Everything is gated behind JARVIS_COUNCIL (default OFF). With the flag off the
orchestrator is inert and this package has zero effect on today's Jarvis. The
package is importable for tests but is never imported by the always-on app.

Out of scope (do NOT add here): fine-tuning / training code, a MODEL acting as
the success judge (the human grades — a model may only mechanically pre-sort),
any live-Jarvis wiring, and autonomous real-screen control.
"""
