---
name: regex
description: Build, explain, and test regular expressions.
tools: regex_test
---

# Regex

Build, explain, and **test** regular expressions — fully local and offline via
`tools/devjobs.py::regex_test` (stdlib `re` only, no network, no spend).

## How it works

- `regex_test(spec)` where `spec` is `PATTERN ||| TEXT` (separators `|||`, `///`,
  `::` all accepted). It compiles the pattern and reports the match count plus
  the first match and its groups.
- Explaining/authoring a complex pattern can escalate to the smart lane; testing
  it stays local.

## Failure modes (all spoken, never silent)

- Empty spec → asks for a pattern + text with an example.
- Invalid pattern → "That isn't a valid pattern, sir: <reason>." (catches
  `re.error`; no exception escapes).
- Pattern compiles but no text → confirms it compiles and asks for test text.
- No match → an explicit "No match" line, never a silent empty.

## TODO
- Optional named-group readout and replace-preview.
