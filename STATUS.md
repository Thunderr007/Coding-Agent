# Coding Agent — status (read this to resume)

Last updated: 2026-12-14  
Current phase: **V1.00 plan complete** (desktop; HUD polished; optional cloud/HF login)

**Also read:** [BUILD_LOG.md](BUILD_LOG.md)

## Done

- Desktop 3-pane; Workspacedemo; Plan/Apply
- Live hw JSON (`/api/hw` / `/api/stats`); NVML panel; flush unloads without save; end-chat dialog
- Modes ask/code/edit/plan/quick/flush; session gzip+SQLite
- SEARCH/REPLACE apply; line-range reads; git push confirm
- HUD + mode chips; 35B refused on this PC (not enough free RAM+VRAM)
- FTS5 workspace index (no embeddings); context budget trimmer
- `config/cloud.json` spend cap (disabled; no vendor calls)
- GitHub `gh` status/list/create-private (confirm). Hugging Face whoami/list/upload-weights (confirm)
- Preview tab + Playwright Chromium installed; isolated snapshot of workspace HTML works
- pytest: 6 passed. Cloud chat code ready, still **disabled** until you set cloud.json + env key
- Session resume (settings → Sessions → click). Gzip session save bug fixed.
- Engine chip uses the mode default model (not the first Ollama tag). Git status labels the repo root.

## In progress

- None.

## Not done (needs you, not code)

- `hf auth login` (interactive)
- Turn on `config/cloud.json` + API key if you want paid fallback
- Embeddings (left out on purpose)

## Next action

`start.bat`. If 35B needed, free RAM/VRAM or use cloud later.

## Live hw (2026-12-14, not hardcoded)

- GPU: NVIDIA GeForce RTX 5060 Laptop GPU, 8151 MiB, ~900 used / ~7000 free, ~62 C
- CPU: i7-13650HX (logical count from OS)
- RAM: ~32475 MiB total, ~16 GiB free
- Ollama: qwen3.5:9b, gemma4:e4b, qwen2.5-coder:7b, qwen3:8b, Qwen3.6-35B-A3B UD-Q4_K_M (23 GB); **ps empty** at check
- 35B pick: **refused** (need ~29138 MiB RAM+VRAM, have ~24763) → `qwen3.5:9b`

## How to use

1. `BUILD_LOG.md` then this file.
2. `start.bat`.
