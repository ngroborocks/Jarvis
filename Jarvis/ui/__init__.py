"""Phase 5 — Jarvis UI overlay (cyan-on-black HUD).

The overlay runs as a SEPARATE process and reads a small JSON state file the
voice loop writes on every state change (ui/state_bus.py). This isolation means
a UI crash can never take down the always-on voice stack, and it is the same
contract Phase 7 will use to pipe state from a VM to the host display.
"""
