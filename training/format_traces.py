"""Phase 2 — data formatter.

Reads the neutral interaction traces (vault/traces/smartlane.jsonl) and renders each
turn with Qwen3's chat template in **no_think** mode, writing training/data/train.jsonl.
When too few real traces exist for a real run, it also emits a clearly-labelled
THROWAWAY synthetic tool-call set (training/data/dryrun_synthetic.jsonl) so the Phase 3
dry run has something schema-valid to train on.

Key correctness points:
- no_think rendering: the assistant response is preceded by the empty think block
  exactly as Qwen3's official template emits it: `<think>\n\n</think>\n\n`.
- Loss masking is assistant-tokens-only. This file lays out the text so that the
  response region begins right after the `<|im_start|>assistant\n` marker; the
  training script wires the actual masking (Unsloth train_on_responses_only) using
  that marker. See RESPONSE_PART / INSTRUCTION_PART below.
- The synthetic file is throwaway and is NEVER merged into train.jsonl. The two are
  written to separate paths and the synthetic records carry a THROWAWAY source tag.

Run:  python format_traces.py            (uses defaults)
      python format_traces.py --model unsloth/Qwen3-4B-unsloth-bnb-4bit
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

# --- Constants ---------------------------------------------------------------

# Default tokenizer/model for the dry run: the hybrid Qwen3-4B (its chat template
# supports enable_thinking, hence the empty think block in no_think mode). This is
# a THROWAWAY proxy for the real qwen3:30b-a3b brain.
DEFAULT_MODEL = "unsloth/Qwen3-4B-unsloth-bnb-4bit"

# Markers the training script uses for assistant-only loss masking.
INSTRUCTION_PART = "<|im_start|>user\n"
RESPONSE_PART = "<|im_start|>assistant\n"

# Self-contained Jarvis persona (NOT imported from the protected brain/llm modules —
# training/ must stay fully self-contained). Kept short; no_think, no markdown.
PERSONA = (
    "You are Jarvis, a concise, dry, helpful voice assistant running locally on the "
    "user's Windows PC. You address the user as \"sir\". You can operate the computer "
    "through real tools. When the user asks you to DO something, respond with a single "
    "tool call; when they are chatting, reply briefly in persona. No markdown, lists, "
    "or emojis in spoken replies."
)

# The authoritative 47-tool callable registry, snapshotted from brain/agent.py
# (_SAFE_TOOLS + _ARG_NAME). name -> arg name, or None for no-argument tools.
# This is a STATIC snapshot so training/ never imports the protected brain package.
TOOL_ARG: dict[str, str | None] = {
    # window / app
    "app_open": "name", "browser_tab": "url", "window_list": None,
    "window_minimize": "title", "window_restore": "title", "window_maximize": "title",
    "window_focus": "title", "window_close": "title",
    # files
    "file_search": "query", "file_open": "path", "file_read": "path",
    "folder_list": "path",
    # screen (eyes/hands)
    "screen_capture": None, "screen_describe": None, "screen_click": "target",
    # vault productivity
    "note_add": "text", "note_read": None,
    "task_add": "text", "task_list": None, "task_done": "spec",
    "journal_add": "text", "journal_read": None,
    "reminder_add": "text", "reminder_list": None,
    "flashcard_add": "spec", "flashcard_quiz": None,
    "contact_add": "spec", "contact_lookup": "query",
    # briefings / memory
    "daily_brief": None,
    "vault_search": "query", "vault_read": "name", "vault_recall": "query",
    # offline utils
    "regex_test": "spec", "calculate": "expr",
    # meta / introspection
    "dispatch_status": None, "skill_list": "query", "usage_report": None,
    "self_check": None, "vault_review": None,
    # telemetry (read-only)
    "system_stats": None, "gpu_status": None, "process_list": None,
    "network_info": None, "clipboard_read": None,
    # OBS
    "obs_start_stream": None, "obs_stop_stream": None, "obs_scene": "name",
}
assert len(TOOL_ARG) == 47, f"expected 47 callable tools, snapshot has {len(TOOL_ARG)}"

# Realistic value pools per argument name, for schema-valid synthetic examples.
VALUE_POOLS: dict[str, list[str]] = {
    "name": ["Spotify", "Notepad", "Chrome", "Discord", "Steam", "Calculator",
             "OBS", "streaming-scene", "Explorer"],
    "url": ["youtube lofi beats", "wikipedia rtx 5090", "github ggml llama.cpp",
            "bbc news", "python datetime docs"],
    "title": ["Chrome", "Discord", "Notepad", "Spotify", "File Explorer",
              "Visual Studio Code"],
    "query": ["quarterly budget spreadsheet", "resume 2026", "meeting notes",
              "invoice pdf", "training logs", "phone charger"],
    "path": [r"C:\Users\NEILG\Documents", r"C:\Users\NEILG\Desktop\notes.txt",
             r"C:\Users\NEILG\Downloads", r"C:\Users\NEILG\Documents\budget.xlsx"],
    "target": ["the submit button", "the search box", "the play button",
               "the settings gear", "the close icon"],
    "text": ["pick up milk on the way home", "call the dentist tomorrow",
             "review the training report", "water the plants", "back up the vault"],
    "spec": ["buy groceries", "finish the report | done", "capital of France | Paris",
             "^\\d{3}-\\d{4}$ | 555-1234", "Alice | alice@example.com"],
    "expr": ["2 + 2 * 10", "(45 * 3) / 5", "128 * 1024", "sqrt not allowed 7 + 8",
             "2 ** 10"],
}

# Natural-language user phrasings per tool, to make synthetic utterances varied.
UTTERANCE: dict[str, list[str]] = {
    "app_open": ["open {v}", "launch {v} for me", "fire up {v}"],
    "browser_tab": ["pull up {v}", "open a tab for {v}", "search {v}"],
    "window_list": ["what windows are open", "list my open windows"],
    "window_minimize": ["minimize {v}", "get {v} out of the way"],
    "window_restore": ["restore {v}", "bring {v} back"],
    "window_maximize": ["maximize {v}", "make {v} full screen"],
    "window_focus": ["focus {v}", "switch to {v}"],
    "window_close": ["close {v}", "shut {v}"],
    "file_search": ["find my {v}", "search for {v}"],
    "file_open": ["open {v}", "open the file at {v}"],
    "file_read": ["read {v} to me", "what's in {v}"],
    "folder_list": ["list what's in {v}", "show me the contents of {v}"],
    "screen_capture": ["take a screenshot", "capture my screen"],
    "screen_describe": ["what's on my screen", "look at my screen and tell me"],
    "screen_click": ["click {v}", "press {v}"],
    "note_add": ["note that I need to {v}", "add a note to {v}"],
    "note_read": ["read my notes", "what notes do I have"],
    "task_add": ["add a task to {v}", "remind me to {v}"],
    "task_list": ["what's on my to-do list", "list my tasks"],
    "task_done": ["mark {v}", "tick off {v}"],
    "journal_add": ["journal that I {v}", "add to my journal: {v}"],
    "journal_read": ["read my journal", "what's in my journal"],
    "reminder_add": ["remind me to {v}", "set a reminder to {v}"],
    "reminder_list": ["what are my reminders", "list my reminders"],
    "flashcard_add": ["add a flashcard: {v}", "make a flashcard {v}"],
    "flashcard_quiz": ["quiz me on my flashcards", "test me with a flashcard"],
    "contact_add": ["save a contact {v}", "add {v} to my contacts"],
    "contact_lookup": ["look up {v} in my contacts", "find {v}'s contact"],
    "daily_brief": ["give me my daily brief", "what's my morning rollup"],
    "vault_search": ["search my vault for {v}", "look in my notes for {v}"],
    "vault_read": ["read the vault note {v}", "open the note called {v}"],
    "vault_recall": ["what do I know about {v}", "recall {v} from memory"],
    "regex_test": ["test this regex: {v}", "does {v} match"],
    "calculate": ["what's {v}", "calculate {v}"],
    "dispatch_status": ["what's the dispatch status", "any jobs running"],
    "skill_list": ["what skills do you have for {v}", "list skills about {v}"],
    "usage_report": ["how much have I spent", "give me a usage report"],
    "self_check": ["run a self check", "are you healthy"],
    "vault_review": ["review your vault", "introspect your memory"],
    "system_stats": ["how's the system doing", "what are my system stats"],
    "gpu_status": ["what's the gpu doing", "check gpu status"],
    "process_list": ["what's running", "list the processes"],
    "network_info": ["what's my ip", "network info please"],
    "clipboard_read": ["what's on my clipboard", "read the clipboard"],
    "obs_start_stream": ["start streaming", "go live on obs"],
    "obs_stop_stream": ["stop the stream", "end the stream"],
    "obs_scene": ["switch to the {v} scene", "change obs scene to {v}"],
}


# --- Trace loading -----------------------------------------------------------

def locate_traces(explicit: str | None) -> Path:
    """Find smartlane.jsonl. training/ lives at repo root; traces live under Jarvis/."""
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
        raise FileNotFoundError(f"--traces {explicit} not found")
    here = Path(__file__).resolve().parent            # training/
    root = here.parent                                # repo root
    for cand in (root / "Jarvis" / "vault" / "traces" / "smartlane.jsonl",
                 root / "vault" / "traces" / "smartlane.jsonl"):
        if cand.is_file():
            return cand
    raise FileNotFoundError("could not locate smartlane.jsonl under Jarvis/vault or vault")


def read_traces(path: Path) -> list[dict]:
    recs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


# --- Rendering ---------------------------------------------------------------

def _toolcall_text(name: str, arguments: dict) -> str:
    """Qwen3 tool-call block, exactly as the model emits/expects it."""
    payload = json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)
    return f"<tool_call>\n{payload}\n</tool_call>"


def build_assistant_text(rec: dict) -> str:
    """Target assistant content for a real trace: tool call(s) if any, else reply."""
    calls = rec.get("tool_calls") or []
    if calls:
        blocks = []
        for c in calls:
            name = c.get("name") or "say"
            raw = c.get("args") or {}
            # trace args are a capped snapshot {"args":[...], "kwargs":{...}}; map to
            # the tool's declared single argument where we can, else pass kwargs.
            arguments: dict = {}
            arg_name = TOOL_ARG.get(name)
            if isinstance(raw, dict) and raw.get("kwargs"):
                arguments = raw["kwargs"]
            elif arg_name and isinstance(raw, dict) and raw.get("args"):
                arguments = {arg_name: raw["args"][0]}
            blocks.append(_toolcall_text(name, arguments))
        return "\n".join(blocks)
    return (rec.get("spoken_reply") or "").strip()


class Renderer:
    """Wraps a tokenizer to render single-turn no_think conversations."""

    def __init__(self, model: str):
        from transformers import AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(model, trust_remote_code=True)
        self._supports_thinking = "enable_thinking" in (self.tok.chat_template or "")

    def prefix(self, heard: str) -> str:
        """Prompt up to and including the empty no_think think block."""
        msgs = [{"role": "system", "content": PERSONA},
                {"role": "user", "content": heard}]
        if self._supports_thinking:
            return self.tok.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True,
                enable_thinking=False)
        # Fallback: emit the exact Qwen3 no_think prefix by hand.
        return (f"<|im_start|>system\n{PERSONA}<|im_end|>\n"
                f"<|im_start|>user\n{heard}<|im_end|>\n"
                f"<|im_start|>assistant\n<think>\n\n</think>\n\n")

    def render(self, heard: str, assistant: str) -> str:
        return self.prefix(heard) + assistant + "<|im_end|>\n"


# --- Synthetic dry-run data --------------------------------------------------

def make_synthetic(count: int, seed: int = 0) -> list[dict]:
    """`count` schema-valid tool-call examples spread across the 47-tool registry."""
    rng = random.Random(seed)
    tools = list(TOOL_ARG.keys())
    out = []
    for i in range(count):
        name = tools[i % len(tools)]              # guarantee coverage/variety
        arg = TOOL_ARG[name]
        if arg is None:
            arguments: dict = {}
            v = None
        else:
            v = rng.choice(VALUE_POOLS[arg])
            arguments = {arg: v}
        templ = rng.choice(UTTERANCE[name])
        heard = templ.format(v=v) if v is not None else templ
        heard = heard[0].upper() + heard[1:]
        out.append({
            "heard": heard,
            "tool": name,
            "assistant": _toolcall_text(name, arguments),
        })
    return out


# --- Main --------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--traces", default=None)
    ap.add_argument("--out-dir", default=str(Path(__file__).with_name("data")))
    ap.add_argument("--synthetic-count", type=int, default=60)
    ap.add_argument("--min-real", type=int, default=50,
                    help="below this many real traces, emit the synthetic dry-run set")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    logs = Path(__file__).with_name("logs")
    logs.mkdir(parents=True, exist_ok=True)

    tpath = locate_traces(args.traces)
    traces = read_traces(tpath)
    print(f"[format] real traces at {tpath}: {len(traces)}")

    print(f"[format] loading tokenizer: {args.model}")
    r = Renderer(args.model)
    print(f"[format] template supports enable_thinking: {r._supports_thinking}")

    # 1) Real traces -> train.jsonl (never mixed with synthetic).
    train_path = out_dir / "train.jsonl"
    n_tool = 0
    with open(train_path, "w", encoding="utf-8") as f:
        for rec in traces:
            assistant = build_assistant_text(rec)
            n_tool += 1 if (rec.get("tool_calls")) else 0
            text = r.render(rec.get("heard", ""), assistant)
            f.write(json.dumps({
                "text": text, "source": "real",
                "outcome": rec.get("outcome"), "lane": rec.get("lane"),
                "n_tool_calls": len(rec.get("tool_calls") or []),
            }, ensure_ascii=False) + "\n")
    print(f"[format] wrote {train_path} ({len(traces)} real, {n_tool} with tool calls)")

    # 2) Dry-run synthetic set (only when real traces are too few).
    syn_path = out_dir / "dryrun_synthetic.jsonl"
    if len(traces) < args.min_real:
        syn = make_synthetic(args.synthetic_count)
        with open(syn_path, "w", encoding="utf-8") as f:
            for ex in syn:
                text = r.render(ex["heard"], ex["assistant"])
                f.write(json.dumps({
                    "text": text,
                    "source": "SYNTHETIC-THROWAWAY",  # NEVER merge into real data
                    "tool": ex["tool"],
                }, ensure_ascii=False) + "\n")
        tools_covered = len({e["tool"] for e in syn})
        print(f"[format] real<{args.min_real}: wrote {syn_path} "
              f"({len(syn)} THROWAWAY examples, {tools_covered} distinct tools)")
    else:
        print(f"[format] real>={args.min_real}: synthetic set NOT generated")

    # 3) Acceptance: tokenize one formatted sample, decode it back, log it.
    sample_src = syn_path if syn_path.exists() else train_path
    with open(sample_src, encoding="utf-8") as f:
        sample = json.loads(f.readline())["text"]
    ids = r.tok(sample, return_tensors=None)["input_ids"]
    decoded = r.tok.decode(ids)
    empty_think = "<think>\n\n</think>"
    has_think = empty_think in sample
    has_marker = RESPONSE_PART in sample
    sample_log = logs / "format_sample.txt"
    with open(sample_log, "w", encoding="utf-8") as f:
        f.write(f"source file : {sample_src.name}\n")
        f.write(f"model       : {args.model}\n")
        f.write(f"token count : {len(ids)}\n")
        f.write(f"response marker {RESPONSE_PART!r} present: {has_marker}\n")
        f.write(f"empty no_think block present: {has_think}\n")
        f.write("=" * 60 + "\n[RAW TEXT]\n" + sample + "\n")
        f.write("=" * 60 + "\n[TOKENIZE -> DECODE ROUND TRIP]\n" + decoded + "\n")
    print(f"[format] wrote sample round-trip to {sample_log}")
    print("[format] DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
