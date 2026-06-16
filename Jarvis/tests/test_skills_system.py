"""
System-control batch tests — sysinfo (system_stats/gpu_status/process_list),
clipboard, and skill wiring.

Failure paths are forced offline by monkeypatching the deps (no psutil/pyperclip
backend, nvidia-smi absent/erroring). Happy paths use fakes so the suite never
touches real hardware. Run:
    python -m tests.test_skills_system
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import registry, bootstrap, sysinfo, clipboard  # noqa: F401
from skills import registry as skill_registry


# --- sysinfo failure paths ---------------------------------------------------
def test_system_stats_no_psutil():
    sysinfo._psutil = lambda: None
    out = sysinfo.system_stats()
    assert "psutil" in out and "isn't installed" in out
    print("ok  system_stats: missing psutil -> spoken line")


def test_gpu_status_no_smi():
    def _raise():
        raise FileNotFoundError("nvidia-smi not found")
    sysinfo._nvidia_smi = _raise
    out = sysinfo.gpu_status()
    assert "NVIDIA" in out and "nvidia-smi" in out
    print("ok  gpu_status: no nvidia-smi -> spoken line")


def test_gpu_status_query_error():
    def _raise():
        raise RuntimeError("driver fell over")
    sysinfo._nvidia_smi = _raise
    out = sysinfo.gpu_status()
    assert "couldn't read the GPU" in out and "driver fell over" in out
    print("ok  gpu_status: query error -> spoken reason, no traceback")


def test_gpu_status_happy():
    sysinfo._nvidia_smi = lambda: [{"name": "RTX 4070 Ti", "temp": "45",
                                    "mem_used": "2048", "mem_total": "12282",
                                    "util": "13"}]
    out = sysinfo.gpu_status()
    assert "RTX 4070 Ti" in out and "45 degrees" in out and "13 percent" in out
    print("ok  gpu_status: formats GPU telemetry")


def test_process_list_no_psutil():
    sysinfo._psutil = lambda: None
    assert "psutil" in sysinfo.process_list()
    print("ok  process_list: missing psutil -> spoken line")


# --- clipboard failure + happy paths -----------------------------------------
def test_clipboard_no_pyperclip():
    clipboard._clip = lambda: None
    assert "pyperclip" in clipboard.clipboard_read()
    assert "pyperclip" in clipboard.clipboard_set("hi")
    print("ok  clipboard: missing pyperclip -> spoken line (read + set)")


def test_clipboard_roundtrip_and_empty():
    store = {"v": ""}

    class _Fake:
        def paste(self_inner):
            return store["v"]

        def copy(self_inner, t):
            store["v"] = t
    clipboard._clip = lambda: _Fake()
    assert "empty" in clipboard.clipboard_read()
    assert clipboard.clipboard_set("") and "What should I" in clipboard.clipboard_set("")
    assert "Copied" in clipboard.clipboard_set("hello sir")
    assert "hello sir" in clipboard.clipboard_read()
    print("ok  clipboard: empty read, empty-set prompt, round-trip")


def test_clipboard_set_error():
    class _Boom:
        def paste(self_inner):
            raise RuntimeError("no backend")

        def copy(self_inner, t):
            raise RuntimeError("no backend")
    clipboard._clip = lambda: _Boom()
    assert "couldn't read" in clipboard.clipboard_read()
    assert "couldn't set" in clipboard.clipboard_set("x")
    print("ok  clipboard: backend error -> spoken line, no traceback")


# --- registry gating ---------------------------------------------------------
def test_safe_vs_explicit_registration():
    bootstrap.register_all()
    for n in ("system_stats", "gpu_status", "process_list", "clipboard_read",
              "clipboard_set"):
        t = registry.get(n)
        assert t is not None and not t.gated, f"{n} should be local/ungated"
    from brain import agent
    for n in ("system_stats", "gpu_status", "process_list", "clipboard_read"):
        assert n in agent._SAFE_TOOLS, f"{n} should be in _SAFE_TOOLS"
    assert "clipboard_set" not in agent._SAFE_TOOLS  # write -> explicit only
    print("ok  read-only tools in _SAFE_TOOLS; clipboard_set excluded")


# --- skill wiring ------------------------------------------------------------
def test_system_skill_wiring():
    disc = skill_registry.discover()
    expect = {
        "system-monitor": ("system_stats", "gpu_status", "process_list"),
        "gpu-manager": ("gpu_status",),
        "process-control": ("process_list",),
        "clipboard": ("clipboard_read", "clipboard_set"),
        "file-ops": ("file_search", "file_read", "file_open", "folder_list"),
        "screen-read": ("screen_capture", "screen_describe"),
        "input-automation": ("screen_click", "screen_type", "screen_press",
                             "screen_scroll"),
    }
    for name, tools in expect.items():
        assert disc[name].tools == tools, f"{name}: {disc[name].tools}"
        for t in tools:
            assert registry.get(t) is not None, f"{name}: tool {t} missing"
    # backup is deferred (write scope) -> no backing tool.
    assert disc["backup"].tools == ()
    assert "DEFERRED" in disc["backup"].load()
    # process-control documents the deferred kill scope.
    assert "Deferred" in disc["process-control"].load()
    print("ok  system skills wired; backup + process-kill deferred")


_TESTS = [
    test_system_stats_no_psutil,
    test_gpu_status_no_smi,
    test_gpu_status_query_error,
    test_gpu_status_happy,
    test_process_list_no_psutil,
    test_clipboard_no_pyperclip,
    test_clipboard_roundtrip_and_empty,
    test_clipboard_set_error,
    test_safe_vs_explicit_registration,
    test_system_skill_wiring,
]


if __name__ == "__main__":
    for t in _TESTS:
        t()
    print(f"\nALL {len(_TESTS)} SYSTEM-CONTROL-BATCH TESTS PASSED")
