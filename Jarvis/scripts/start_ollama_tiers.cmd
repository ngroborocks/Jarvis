@echo off
REM Two PINNED Ollama daemons for the tier cascade (router/orchestrate.py).
REM
REM   ollama-5090    CUDA_VISIBLE_DEVICES=0  127.0.0.1:11434  standard tier: the live 30B (OLLAMA_MODEL)
REM   ollama-4070ti  CUDA_VISIBLE_DEVICES=1  127.0.0.1:11435  micro tier: qwen3:1.7b (+ nomic-embed-text)
REM
REM One Ollama daemon cannot pin different models to different cards, so each
REM tier gets its own daemon pinned BEFORE `ollama serve` starts. Residency:
REM   OLLAMA_MAX_LOADED_MODELS=3  a second model never evicts the first
REM   OLLAMA_KEEP_ALIVE=-1        nothing is unloaded between requests
REM
REM QUIT THE OLLAMA TRAY APP FIRST. Its own server binds :11434 unpinned (both
REM cards visible), which is exactly what this script replaces. If :11434 is
REM already bound, the 5090 daemon here will exit and the tray server keeps
REM serving unpinned -- check with `python -m router.orchestrate --status`.
REM
REM OLLAMA_MODELS is inherited from the user environment (N:\ollama\models).
set OLLAMA_MAX_LOADED_MODELS=3
set OLLAMA_KEEP_ALIVE=-1
start "ollama-5090"   /min cmd /c "set CUDA_VISIBLE_DEVICES=0&& set OLLAMA_HOST=127.0.0.1:11434&& ollama serve"
start "ollama-4070ti" /min cmd /c "set CUDA_VISIBLE_DEVICES=1&& set OLLAMA_HOST=127.0.0.1:11435&& ollama serve"
echo Started ollama-5090 (:11434, CUDA 0) and ollama-4070ti (:11435, CUDA 1).
echo Warm the tiers with:  python -m router.orchestrate --warm
