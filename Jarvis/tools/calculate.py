"""
Calculator (Expert-knowledge / math).

A SAFE arithmetic evaluator — it parses the expression to an AST and walks it,
allowing ONLY numbers and the basic math operators. It never calls `eval`, so
there is no code-execution surface. Local, offline, no spend; safe in
`_SAFE_TOOLS`.

Supports + - * / // % ** , parentheses, unary minus, and a few named functions
(sqrt, abs, round, sin, cos, tan, log, etc.) plus pi/e.

Every failure (empty, bad syntax, unsupported construct, division by zero)
returns an explicit spoken line — never a silent empty, never an uncaught
traceback.
"""

import ast
import math
import operator

from tools import registry

_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}
_FUNCS = {
    "sqrt": math.sqrt, "abs": abs, "round": round, "floor": math.floor,
    "ceil": math.ceil, "log": math.log, "log10": math.log10, "exp": math.exp,
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "factorial": math.factorial,
    "min": min, "max": max,
}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError("only numbers are allowed")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        return _BINOPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _NAMES:
        return _NAMES[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in _FUNCS and not node.keywords:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("unsupported expression")


def calculate(expr: str) -> str:
    """Evaluate an arithmetic expression safely (no eval)."""
    expr = (expr or "").strip()
    if not expr:
        return "What should I calculate, sir?"
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return f"I couldn't parse that, sir: {expr!r}."
    try:
        result = _eval(tree)
    except ZeroDivisionError:
        return "That's a division by zero, sir."
    except ValueError as e:
        return f"I can only do safe arithmetic, sir: {e}."
    except Exception as e:                        # overflow, bad arg, etc.
        return f"I couldn't compute that, sir: {e}."
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    return f"{expr} is {result}, sir."


registry.register("calculate", calculate,
                  description="Safely evaluate an arithmetic expression "
                              "(AST-parsed; no eval). Local/offline.")
