#Requires AutoHotkey v2.0
; Jarvis kill switches — Phase 1
; Run this alongside supervisor.py (double-click or AutoHotkey.exe killswitch.ahk).
; Signals are written to the same temp file the Python watcher polls.

; ── STOP (F9) ───────────────────────────────────────────────────────────────
; Cuts speech and current task instantly. Keeps all memory.
F9:: {
    FileAppend "stop`n", A_Temp "\jarvis_signal.txt"
}

; ── FORGET-ALL (F10) ────────────────────────────────────────────────────────
; Wipes working memory only. Journal file and routines are NEVER deleted.
F10:: {
    FileAppend "forget`n", A_Temp "\jarvis_signal.txt"
}

; ── EXIT (F11) — hard kill ──────────────────────────────────────────────────
; Terminates the entire Jarvis process. Use when STOP isn't enough.
F11:: {
    FileAppend "exit`n", A_Temp "\jarvis_signal.txt"
}
