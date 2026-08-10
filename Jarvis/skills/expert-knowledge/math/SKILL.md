---
name: math
description: Solve and explain math; safe calculator.
tools: calculate
---

# Math

Two lanes:
- **Compute** — `calculate(expr)` (`tools/calculate.py`) safely evaluates
  arithmetic via an AST walk (no `eval`), offline, in `_SAFE_TOOLS`.
- **Explain / derive** — step-by-step reasoning and proofs via the smart lane.

## Failure modes (all spoken, never silent)
- Empty / unparseable / unsupported expression → an explicit spoken line.
- Division by zero → "That's a division by zero, sir." (no traceback).

## TODO
- Symbolic math (sympy) behind a tool if Neil wants algebra/calculus solving.
