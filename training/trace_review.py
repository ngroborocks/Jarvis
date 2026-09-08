"""trace_review — read the decision trace like a human.

    python trace_review.py --last 10                 # compact, newest last
    python trace_review.py --turn 20260810T0532Z-a3f1
    python trace_review.py --last 50 --lane screen
    python trace_review.py --last 50 --failed        # outcome != success
    python trace_review.py --last 50 --slow 5000     # total_ms over a threshold
    python trace_review.py --turn <id> --json        # raw row, for piping
    python trace_review.py --last 5 --no-bar         # skip the time bars

Reads vault/traces/decisions.jsonl (written by Jarvis/dispatch/dtrace.py).

STRICTLY READ-ONLY, and it deliberately imports NOTHING from the runtime — no
brain, no tools, no ollama — so it works on a copied-off trace file, on a
machine without the voice stack, and cannot perturb a live session. The one cost
of that independence is that the vault path is resolved here rather than read
from memory/vault.py; --file overrides it when the default is wrong.

The `↳` line under each stage is that stage's `because`. Reading the arrows
straight down IS the explanation of the turn — that is the whole point of the
decision trace, and the reason this printer exists instead of a jq incantation.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _glyphs() -> dict:
    """Pick output glyphs the ACTUAL console can encode.

    A plain Windows console is cp1252 and cannot encode '↳', '█' or '⏱', which
    would crash the printer mid-render (UnicodeEncodeError) rather than merely
    look worse. Probe once and degrade to ASCII instead of assuming a UTF-8
    terminal — the training launchers set PYTHONUTF8=1 but an interactive shell
    may not.
    """
    fancy = {"arrow": "↳", "full": "█", "empty": "░", "clock": "⏱",
             "warn": "⚠", "rule": "─"}
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    try:
        "".join(fancy.values()).encode(enc)
        return fancy
    except (UnicodeEncodeError, LookupError):
        # NOT '!' for the clock: the compact view already uses '!' in the
        # adjacent column for "outcome != success", and two different meanings
        # one character apart is unreadable.
        return {"arrow": "->", "full": "#", "empty": ".", "clock": "*",
                "warn": "!", "rule": "-"}


G = _glyphs()

# Mirrors memory/vault.py's resolution order (env override, else <repo>/vault).
# Duplicated ON PURPOSE — see the module docstring on staying runtime-free.
_REPO = Path(__file__).resolve().parent.parent          # ...\Desktop\Jarvis
_DEFAULT_TRACE = Path(os.getenv("JARVIS_VAULT_DIR")
                      or _REPO / "Jarvis" / "vault") / "traces" / "decisions.jsonl"

STAGE_ORDER = ("stt", "normalize", "route", "skillcache", "skillresearch",
               "prompt", "model", "confirm", "reply", "tts")

_BAR_W = 34


# --------------------------------------------------------------------------- #
# loading                                                                      #
# --------------------------------------------------------------------------- #

def load(path: Path) -> list[dict]:
    """Every well-formed row, oldest first. A corrupt line is skipped, not fatal
    — a half-written final line is normal for an append-only log tailed live."""
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _outcome(row: dict) -> str:
    return str(row.get("outcome") or (row.get("reply") or {}).get("outcome") or "?")


def select(rows, *, lane=None, failed=False, slow=None, last=None, turn=None):
    out = rows
    if turn:
        out = [r for r in out if str(r.get("turn_id", "")).startswith(turn)]
    if lane:
        out = [r for r in out if r.get("lane") == lane
               or (r.get("route") or {}).get("lane") == lane]
    if failed:
        out = [r for r in out if _outcome(r) != "success"]
    if slow is not None:
        out = [r for r in out if (r.get("total_ms") or 0) >= slow]
    if last:
        out = out[-last:]
    return out


# --------------------------------------------------------------------------- #
# rendering                                                                    #
# --------------------------------------------------------------------------- #

def _short_id(tid: str) -> str:
    """Last segment — the random suffix is what humans actually say out loud."""
    return str(tid).rsplit("-", 1)[-1] if tid else "????"


def _ts(row: dict) -> str:
    return str(row.get("ts", ""))[:19].replace("T", " ")


def _p90(values: list[int]) -> int | None:
    vals = sorted(v for v in values if isinstance(v, int))
    if not vals:
        return None
    return vals[min(len(vals) - 1, int(len(vals) * 0.9))]


def compact(rows: list[dict]) -> str:
    """One line per turn. `!` = not success, `⏱` = at/over the window's p90."""
    slow_at = _p90([r.get("total_ms") or 0 for r in rows])
    lines = []
    for r in rows:
        ms = r.get("total_ms") or 0
        oc = _outcome(r)
        flag = "!" if oc != "success" else " "
        clock = G["clock"] if slow_at and ms >= slow_at and len(rows) > 2 else " "
        lane = (r.get("lane") or (r.get("route") or {}).get("lane") or "?")[:9]
        matcher = ((r.get("route") or {}).get("matcher") or "-")[:22]
        heard = str((r.get("stt") or {}).get("raw") or "")[:40]
        lines.append(f"{flag}{clock} {_short_id(r.get('turn_id')):<6} {_ts(r):<19} "
                     f"{lane:<9} {matcher:<22} {ms:>6}ms  {heard!r}")
    legend = (f"  col1 '!' = outcome not success   col2 '{G['clock']}' = at/over "
              f"this window's p90 latency")
    head = ("   turn   when                lane      matcher                "
            "  total  heard")
    return legend + "\n" + head + "\n" + "\n".join(lines)


def _bar(label: str, ms: int, scale: int) -> str:
    n = 0 if not scale else max(1, round(_BAR_W * ms / scale))
    return f"  {label:<12} {G['full'] * n}{G['empty'] * max(0, _BAR_W - n)} {ms}"


def _fmt_stage(name: str, st: dict) -> list[str]:
    """One stage block: a headline plus its `because` arrow."""
    ms = st.get("ms")
    head = f"  {name:<12} {(str(ms) + 'ms') if ms is not None else '':>7}  "
    bits = []
    if name == "stt":
        bits.append(repr(str(st.get("raw", ""))[:56]))
        if st.get("followup"):
            bits.append("[follow-up]")
    elif name == "normalize":
        bits.append(repr(str(st.get("text", ""))[:44]))
        wake = st.get("wake") or {}
        bits.append("wake-strippers " + ("AGREE" if wake.get("agree")
                                         else f"DISAGREE({wake.get('distinct')})"))
        if st.get("identity"):
            bits.append("(identity)")
    elif name == "route":
        bits.append(f"lane={st.get('lane')}  matcher={st.get('matcher')}")
        if st.get("smart_lane") is not None:
            bits.append(f"smart_lane={st.get('smart_lane')}")
    elif name == "prompt":
        bits.append(f"{st.get('tools_offered_count')} tools")
        bits.append("search=" + ("YES" if st.get("search_tools_offered") else "NO"))
        if st.get("memory_messages") is not None:
            bits.append(f"mem={st.get('memory_messages')}msgs")
    elif name == "model":
        tok = st.get("tokens") or {}
        if tok.get("eval_count"):
            tps = tok.get("tokens_per_sec")
            bits.append(f"{tok['eval_count']}tok"
                        + (f" @ {tps} t/s" if tps else ""))
        fc = st.get("first_tool_calls")
        bits.append(f"-> {', '.join(c for c in fc if c)}" if fc and any(fc)
                    else "(no tool call)")
        if st.get("retry"):
            bits.append(f"RETRY:{(st['retry'] or {}).get('trigger')}")
    elif name == "reply":
        bits.append(repr(str(st.get("text", ""))[:52]))
        if st.get("chokepoint"):
            bits.append(f"chokepoint={st['chokepoint']}")
    elif name == "tts":
        bits.append(str(st.get("backend")))
        bits.append("INTERRUPTED" if st.get("interrupted") else "full")
    elif name == "confirm":
        bits.append(f"{st.get('state')} {str(st.get('desc'))[:40]!r}")
        if st.get("ref_turn_id"):
            bits.append(f"staged in {_short_id(st['ref_turn_id'])}")
    else:
        bits.append(json.dumps({k: v for k, v in st.items()
                                if k not in ("ms", "because")})[:70])
    out = [head + "  ".join(b for b in bits if b)]
    if st.get("because"):
        out.append(f"               {G['arrow']} {st['because']}")
    return out


def detail(row: dict, *, bars: bool = True) -> str:
    L = []
    L.append(f"turn {_short_id(row.get('turn_id'))}  {_ts(row)}  "
             f"session {row.get('session_id')}  #{row.get('turn_index')}  "
             f"{row.get('total_ms')}ms  outcome={_outcome(row)}")
    if row.get("followup_of"):
        L.append(f"  follow-up of turn {_short_id(row['followup_of'])}")
    cfg = row.get("config") or {}
    L.append(f"  config       {cfg.get('brain_model')} think={cfg.get('thinking')}"
             f"  stt={cfg.get('stt_model') or cfg.get('stt_model_requested')}"
             f"  vision={cfg.get('vision_model')}  persona={cfg.get('persona')}")
    for w in (cfg.get("warnings") or []):
        L.append(f"  {G['warn']} config     {w}")
    L.append("")

    for name in STAGE_ORDER:
        st = row.get(name)
        if isinstance(st, dict):
            L += _fmt_stage(name, st)

    for i, s in enumerate(row.get("steps") or []):
        ok = "ok " if s.get("ok") else "ERR"
        L.append(f"  step {i:<7} {str(s.get('ms', '')) + 'ms':>7}  "
                 f"{s.get('tool')}{json.dumps(s.get('args') or {})[:44]}  {ok}"
                 f"  honesty={s.get('honesty_verdict')}")
        if s.get("honesty_marker"):
            L.append(f"               marker={s['honesty_marker']!r}")
        v = s.get("verified") or {}
        if v:
            m = v.get("match")
            L.append(f"               verify[{v.get('kind')}] match="
                     f"{'true' if m is True else 'false' if m is False else 'UNKNOWN'}"
                     f"  ({v.get('ms')}ms)")
            if v.get("because"):
                L.append(f"               {G['arrow']} {v['because']}")
        if s.get("result_sha256"):
            L.append(f"               payload sha={str(s['result_sha256'])[:12]} "
                     f"(full result in traces/payloads/{row.get('turn_id')}/)")
        if s.get("confirm_gate"):
            L.append(f"               confirm_gate={s['confirm_gate']}")

    if bars:
        timed = [(n, (row.get(n) or {}).get("ms")) for n in STAGE_ORDER
                 if isinstance(row.get(n), dict)]
        timed = [(n, m) for n, m in timed if isinstance(m, int) and m > 0]
        timed += [(f"step{i}", s.get("ms")) for i, s in
                  enumerate(row.get("steps") or [])
                  if isinstance(s.get("ms"), int) and s.get("ms") > 0]
        if timed:
            scale = max(m for _, m in timed)
            L.append("")
            L.append("  " + G["rule"] * 2 + " time " + G["rule"] * 46)
            for n, m in timed:
                L.append(_bar(n, m, scale))
            acc = sum(m for _, m in timed)
            total = row.get("total_ms") or 0
            L.append(f"  {'unaccounted':<12} {'':<{_BAR_W}} {max(0, total - acc)}")
    return "\n".join(L)


# --------------------------------------------------------------------------- #

def main() -> int:
    ap = argparse.ArgumentParser(description="Read the Jarvis decision trace.")
    ap.add_argument("--file", default=str(_DEFAULT_TRACE),
                    help="decisions.jsonl (default: the vault's)")
    ap.add_argument("--last", type=int, default=None, help="N most recent turns")
    ap.add_argument("--turn", default=None,
                    help="one turn, full detail (id or unique prefix)")
    ap.add_argument("--lane", default=None, help="only this lane")
    ap.add_argument("--failed", action="store_true", help="outcome != success")
    ap.add_argument("--slow", type=int, default=None, help="total_ms >= this")
    ap.add_argument("--json", action="store_true", help="raw rows, one per line")
    ap.add_argument("--no-bar", action="store_true", help="omit the time bars")
    a = ap.parse_args()

    path = Path(a.file)
    rows = load(path)
    if not rows:
        print(f"no decision-trace rows in {path}")
        print("(the trace is written by dispatch/dtrace.py once a turn runs; "
              "vault/traces/ is gitignored)")
        return 1

    sel = select(rows, lane=a.lane, failed=a.failed, slow=a.slow,
                 last=a.last if not a.turn else None, turn=a.turn)
    if not sel:
        print("no rows matched those filters "
              f"({len(rows)} row(s) in the file)")
        return 1

    if a.json:
        for r in sel:
            print(json.dumps(r, ensure_ascii=False))
        return 0

    if a.turn or len(sel) == 1:
        for r in sel:
            print(detail(r, bars=not a.no_bar))
            print()
    else:
        print(compact(sel))
        print(f"\n{len(sel)} of {len(rows)} turn(s). "
              f"`--turn <id>` for one in full.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
