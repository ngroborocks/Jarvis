#!/usr/bin/env python3
"""
Jarvis entrypoint shim — kept so `python jarvis_phase0.py` still works.

The real entry point is supervisor.py (Phase 1+). See README.md.
"""

from supervisor import main

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nbye")
