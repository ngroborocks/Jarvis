"""
Phase 2-4 logic test harness (dev-only; not part of the runtime).

Exercises the NON-voice, NON-GPU logic of dispatch (Phase 2), tools + routines
(Phase 3) and file/system access (Phase 4) directly, so we catch routing/rule-#8
bugs as plain PASS/FAIL instead of confusing crashes mid-conversation.

Run from the code dir:  python -m tools._phase234_check
Network checks (DuckDuckGo) and hardware checks (OBS) are clearly labelled and
skip gracefully if offline / OBS isn't running.
"""

import os
import sys

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
_results: list[tuple[str, str, str]] = []


def check(name: str, status: str, detail: str = "") -> None:
    _results.append((name, status, detail))
    mark = {"PASS": "  ok ", "FAIL": "FAIL!", "SKIP": " -- "}[status]
    print(f"[{mark}] {name}" + (f"  ->  {detail}" if detail else ""))


# --------------------------------------------------------------------------- #
# Phase 8/rule #8 — security/paths                                            #
# --------------------------------------------------------------------------- #
def test_paths():
    from security import paths
    root = paths.PROTECTED_ROOT
    inside = os.path.join(root, "Jarvis", "voice", "loop.py")
    sibling = root + "_backup"           # must NOT be flagged (commonpath, not startswith)
    other_drive = r"D:\stuff\thing.txt"

    check("rule8: protected root flagged",
          PASS if paths.is_protected_path(root) else FAIL)
    check("rule8: file inside repo flagged",
          PASS if paths.is_protected_path(inside) else FAIL)
    check("rule8: sibling *_backup NOT flagged",
          PASS if not paths.is_protected_path(sibling) else FAIL, sibling)
    check("rule8: other drive NOT flagged",
          PASS if not paths.is_protected_path(other_drive) else FAIL)

    try:
        paths.assert_safe_workdir(inside)
        check("rule8: assert_safe_workdir raises on repo", FAIL)
    except PermissionError:
        check("rule8: assert_safe_workdir raises on repo", PASS)

    try:
        paths.assert_safe_workdir(os.path.expanduser(r"~\jarvis_jobs"))
        check("rule8: assert_safe_workdir allows sandbox", PASS)
    except PermissionError as e:
        check("rule8: assert_safe_workdir allows sandbox", FAIL, str(e))


# --------------------------------------------------------------------------- #
# Phase 2 — dispatch / budget                                                 #
# --------------------------------------------------------------------------- #
def test_dispatch():
    from agents import dispatch, config

    # Rule #8: dispatch must REFUSE up-front if the workdir is inside the repo.
    saved = config.CLAUDE_WORKDIR
    try:
        # Point the workdir at the Jarvis code dir (inside the protected root).
        config.CLAUDE_WORKDIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        reply = dispatch.dispatch("create hello.txt", lambda r: None)
        ok = "own project folder" in reply.lower()
        check("dispatch: refuses workdir inside repo (rule #8)",
              PASS if ok else FAIL, reply)
    finally:
        config.CLAUDE_WORKDIR = saved

    # api_key mode with no key must refuse without spawning anything.
    saved_mode, saved_key = config.CLAUDE_AUTH_MODE, config.ANTHROPIC_API_KEY
    try:
        config.CLAUDE_AUTH_MODE, config.ANTHROPIC_API_KEY = "api_key", ""
        reply = dispatch.dispatch("do a thing", lambda r: None)
        check("dispatch: api_key mode w/o key refuses",
              PASS if "api key" in reply.lower() else FAIL, reply)
    finally:
        config.CLAUDE_AUTH_MODE, config.ANTHROPIC_API_KEY = saved_mode, saved_key

    # Empty prompt -> a question, never a job.
    reply = dispatch.dispatch("   ", lambda r: None)
    check("dispatch: empty prompt asks for task",
          PASS if "dispatch" in reply.lower() or "what" in reply.lower() else FAIL, reply)

    # Budget ledger reads without crashing.
    from agents import budget
    try:
        rem = budget.remaining()
        check("budget: ledger readable", PASS, f"remaining=${rem:.2f}")
    except Exception as e:
        check("budget: ledger readable", FAIL, str(e))

    # Config sanity: model is an Opus id (CLAUDE.md decision), bin is set.
    check("dispatch: model is Opus",
          PASS if "opus" in config.CLAUDE_MODEL.lower() else FAIL, config.CLAUDE_MODEL)
    check("dispatch: CLAUDE_BIN resolvable",
          PASS if (config.CLAUDE_BIN == "claude" or os.path.exists(config.CLAUDE_BIN))
          else FAIL, config.CLAUDE_BIN)


# --------------------------------------------------------------------------- #
# Phase 3 — search router + gated web search + OBS                            #
# --------------------------------------------------------------------------- #
def test_search_router():
    from tools import search_router as sr
    cases = {
        "what is the capital of France": False,
        "who is Ada Lovelace": False,
        "compare the RTX 4070 Ti and the 4080": True,
        "latest news on AI regulation": True,
        "why does the sky appear blue and how does scattering work": True,
        "define entropy": False,
    }
    bad = [q for q, want in cases.items() if sr.is_complex(q) != want]
    check("search_router: classification matches expectations",
          PASS if not bad else FAIL,
          "misclassified: " + "; ".join(bad) if bad else "6/6")


def test_gating():
    from tools import bootstrap, registry
    bootstrap.register_all()
    # web_search is GATED — running without allow_gated must be refused (rule #6).
    try:
        registry.run("web_search", "anything")
        check("gating: web_search blocked without opt-in", FAIL)
    except registry.ToolError as e:
        check("gating: web_search blocked without opt-in", PASS, str(e)[:60])
    # ai_search likewise gated.
    try:
        registry.run("ai_search", "anything")
        check("gating: ai_search blocked without opt-in", FAIL)
    except registry.ToolError:
        check("gating: ai_search blocked without opt-in", PASS)


def test_duckduckgo():
    """NETWORK — skips cleanly if offline."""
    from tools import websearch
    try:
        # Entity query — DDG's instant-answer API returns an abstract for these
        # (it leaves plain factoid questions like "capital of France" blank).
        ans = websearch._duckduckgo("Python programming language")
    except Exception as e:
        check("net: DuckDuckGo instant answer", SKIP, f"offline? {e}")
        return
    check("net: DuckDuckGo instant answer",
          PASS if ans and "python" in ans.lower() else FAIL, (ans or "(empty)")[:80])


def test_obs():
    """HARDWARE — connects only; does NOT start a real stream. Skips if OBS down."""
    from tools import obs
    try:
        c = obs._client()
        ver = c.get_version()
        check("hw: OBS websocket connect", PASS,
              f"OBS {getattr(ver, 'obs_version', '?')}")
    except Exception as e:
        check("hw: OBS websocket connect", SKIP, str(e)[:80])


# --------------------------------------------------------------------------- #
# Phase 4 — file access + rule #8 on the file layer                           #
# --------------------------------------------------------------------------- #
def test_file_rule8():
    from tools import registry, files
    from security import paths

    # (1) file_open of a path that resolves inside the repo must REFUSE, and the
    #     loop's _do_file_op only catches registry.ToolError -> if file_open raises
    #     PermissionError instead, a real "open my Jarvis project" voice command
    #     would CRASH the loop rather than refusing. Detect which exception type.
    repo_file = os.path.join(paths.PROTECTED_ROOT, "Jarvis", "README.md")
    try:
        registry.run("file_open", repo_file)
        check("rule8: file_open inside repo refuses", FAIL, "did NOT refuse")
    except registry.ToolError:
        check("rule8: file_open inside repo refuses", PASS, "raises ToolError (loop-safe)")
    except PermissionError as e:
        check("rule8: file_open inside repo refuses", FAIL,
              "raises PermissionError -> loop _do_file_op won't catch it; CRASH risk")

    # (2) file_read likewise.
    try:
        registry.run("file_read", repo_file)
        check("rule8: file_read inside repo refuses", FAIL, "returned content!")
    except registry.ToolError:
        check("rule8: file_read inside repo refuses", PASS, "ToolError")
    except PermissionError:
        check("rule8: file_read inside repo refuses", FAIL,
              "PermissionError -> not caught as ToolError")

    # (3) file_search must NOT surface any path inside the repo. Search roots
    #     include Desktop, which CONTAINS the repo -> assert on the actual paths
    #     the search helpers return, not on a spoken reply (a same-named file
    #     elsewhere is a legitimate hit, not a leak).
    try:
        hits = (files._search_by_name("loop", files._SEARCH_ROOTS, 50)
                + files._search_by_content_rg("PROTECTED_ROOT", files._SEARCH_ROOTS, 50)
                + files._search_by_content_py("Hey Jarvis", files._SEARCH_ROOTS, 50))
        leaks = [str(h) for h in hits if paths.is_protected_path(str(h))]
        check("rule8: file_search excludes repo files",
              FAIL if leaks else PASS,
              ("LEAK: " + leaks[0]) if leaks else f"{len(hits)} hits, 0 inside repo")
    except Exception as e:
        check("rule8: file_search excludes repo files", FAIL, f"crashed: {e!r}")


def main():
    print("=" * 70)
    print("Phase 2-4 logic check")
    print("=" * 70)
    for fn in (test_paths, test_dispatch, test_search_router, test_gating,
               test_file_rule8, test_duckduckgo, test_obs):
        try:
            fn()
        except Exception as e:
            check(f"{fn.__name__} (whole block)", FAIL, repr(e))
        print("-" * 70)

    n_fail = sum(1 for _, s, _ in _results if s == FAIL)
    n_pass = sum(1 for _, s, _ in _results if s == PASS)
    n_skip = sum(1 for _, s, _ in _results if s == SKIP)
    print(f"\nSUMMARY: {n_pass} pass, {n_fail} FAIL, {n_skip} skip")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
