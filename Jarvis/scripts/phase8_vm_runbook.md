# Phase 8 — VM Sandbox & Host Isolation: Runbook

The code side is READY (knobs below). Creating the VM itself is manual — it
needs Hyper-V enabled, a Windows ISO, and one interactive install. Budget
~1-2 hours. Until then Jarvis keeps running on the host exactly as now.

## Code knobs already in place (nothing to change in Jarvis source)

| Concern | Knob | VM value |
|---|---|---|
| Ollama stays on HOST (GPU) | `OLLAMA_HOST` env (the ollama client honors it) | `http://<host-ip>:11434` |
| Overlay stays on HOST | `JARVIS_STATE_FILE` (ui/state_bus.py) | a path on the shared folder, e.g. `\\\\host\\jarvis_bridge\\jarvis_state.json` |
| Dispatch sandbox | `CLAUDE_WORKDIR` | a VM-local folder, e.g. `C:\\jarvis_jobs` |
| Kill switch | — | **shutting the VM kills everything** (supersedes F8 as the ultimate stop) |

## Manual steps (in order)

1. **Enable Hyper-V** (Windows 11 Home needs the script-based enable or use
   VMware Workstation Player instead):
   `dism /online /enable-feature /featurename:Microsoft-Hyper-V-All` (admin, reboot)
2. **Create the VM**: 4-8 vCPU, 16 GB RAM, 100 GB disk, Default Switch
   (NAT — VM can reach host IP). Install Windows 11 from ISO.
3. **Host: allow Ollama from the VM**: set `OLLAMA_HOST=0.0.0.0` for the host
   Ollama service and open TCP 11434 inbound on the host firewall (scope it to
   the Default Switch subnet only).
4. **Share folders**:
   - `jarvis_bridge` (read-write) — for `jarvis_state.json` + staged outputs.
   - The Jarvis repo as **READ-ONLY** share — the VM can read code, never write
     (this supersedes the ACL lock scripts as the primary rule-#8 layer).
5. **In the VM**: install Python 3.11, clone/copy the repo from the read-only
   share to a VM-local working copy, `pip install -r requirements.txt`,
   copy `.env` and set: `OLLAMA_HOST=http://<host-ip>:11434`,
   `JARVIS_STATE_FILE=<bridge>\\jarvis_state.json`, `JARVIS_UI=off` (overlay
   runs on the HOST: `python -m ui.overlay` with the same JARVIS_STATE_FILE).
6. **Write-approval gate**: agent outputs land in the VM's `C:\\jarvis_jobs`;
   review there, then copy approved files to the host yourself (one-way).
7. **Snapshots**: take a VM checkpoint before any major agent job
   (`Checkpoint-VM -Name Jarvis` on the host); roll back on any doubt.
8. **Audio**: enable Enhanced Session Mode so the VM gets host mic/speakers,
   or keep the voice loop on the host and move only dispatch/learning into
   the VM (a valid halfway configuration).

## Verify

- VM `python -c "import ollama; print(ollama.chat(model='qwen3:8b', messages=[{'role':'user','content':'hi'}])['message']['content'][:40])"`
- Host overlay shows state changes written by the VM (bridge file).
- Writing to the repo share from the VM FAILS (read-only confirmed).
- Powering off the VM ends every Jarvis process instantly; host unaffected.
