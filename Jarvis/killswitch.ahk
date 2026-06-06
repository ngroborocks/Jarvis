#Requires AutoHotkey v2.0
; Jarvis kill switches — Phase 1
; Run this alongside supervisor.py (double-click or AutoHotkey.exe killswitch.ahk).
; Signals are written to the same temp file the Python watcher polls.

; ── STOP (Ctrl+Alt+Space) ───────────────────────────────────────────────────
; Cuts speech and current task instantly. Keeps all memory.
^!Space:: {
    FileAppend "stop`n", A_Temp "\jarvis_signal.txt"
}

; ── FORGET-ALL (hold Ctrl+Alt+Shift+K for 2 full seconds) ───────────────────
; Wipes working memory only. Journal file and routines are NEVER deleted.
; Deliberate hold prevents accidental triggers.
^!+k:: {
    if KeyWait("k", "T2")   ; true = released before 2 s → was a tap, ignore
        return
    FileAppend "forget`n", A_Temp "\jarvis_signal.txt"
}
