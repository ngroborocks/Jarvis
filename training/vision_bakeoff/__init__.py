"""Local vision bake-off — measure which on-box VLM grounds screen elements best.

Ground truth is captured from the Windows UI Automation tree (exact element
rects); each candidate VLM is scored by whether its click-point lands inside the
true box (primary), IoU (secondary), latency, and peak VRAM. All grounding runs
through the SAME code path as the runtime tool (tools.screen_locate.ground), so
the winner transfers directly. Build + `--mock`-prove here; the operator runs the
real bake-off and sets JARVIS_VISION_MODEL to the winner.
"""
