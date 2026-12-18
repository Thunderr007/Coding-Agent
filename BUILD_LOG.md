# Coding Agent — build log (append-only)

Read this first after a sudden stop, then `STATUS.md`. Continue from **Next**. Do not restart a finished phase.

## Next

OpenClaw-style full-system tools reverted. Trusted write + workspace-only tools as before that change.

### 2026-12-18 — Revert local-system agent upgrade

- restored tools/term/paths/modes/prefs/app/cloud/html to pre-upgrade
- removed access.py, ops_log.py, speed.py, test_local_exec.py
- tokens/sec GPU options also undone (they landed after that upgrade)

### 2026-12-18 — Higher tokens/sec

- cause: requests only sent num_ctx/num_predict; 8k–32k ctx; 35B plan ctx 32k
- fix: `speed.py` + ollama options num_gpu/num_batch/num_thread; smaller ctx; keep_alive 30m
- measured hot decode qwen3:8b ~49 t/s (111 tokens); still ~6s reload if Ollama drops the runner

### 2026-12-18 — Local filesystem + terminal for every agent

- shared layer: `access.py` + `tools.py` (mkdir/read/write/patch/rename/move/delete/restore/run/run_shell)
- levels: readonly | workspace | full; extra_roots; trash snapshots; ops.jsonl
- writes go to disk (not chat-only); tool loop 20 steps; cloud fallback uses same tools
- tested: pytest 12 passed; new process still sees ON_DISK.txt / probe-ok

### 2026-12-18 — Stability: open / close / resize

- root close: `on_closing` called `evaluate_js` on the GUI thread (pywebview #1699 / PR #1844). Semaphore deadlock → Not Responding. Native WinForms MessageBox instead; flush off the GUI thread.
- root open: window opened on `file://loading.html` before the engine listened; `evaluate_js`/`load_url` from worker threads.
- root resize: WebView2 GPU compositing on RTX 5060 (WebView2Feedback #5574). `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` wins over pywebview's AdditionalBrowserArguments (#5571). `--disable-gpu --disable-gpu-compositing` plus hide WebView during live `ResizeBegin`/`ResizeEnd`. HUD polls pause on `window.resize`.
- tested: launch Responding=True; SetWindowPos + min/max/restore still True; WM_CLOSE shows native dialog (process stays True, then exits). Duplicate window cleaned; one instance left running.

### 2026-12-18 — Live fix: WebView2 Not Responding

- live: pythonw PID 5504 Responding=False; uvicorn 7096 APIs all <350ms. Hang was GUI, not the sidecar.
- cause: `webview.start(callback)` then `load_url` from a worker thread + WebView2 GPU/occlusion on RTX laptop
- fix: loading.html JS navigates when `/api/health` is up; `--disable-gpu` and `--disable-features=CalculateNativeWinOcclusion`; no Python load_url
- relaunch: pythonw 25780 Responding=True; `/?v=live` + hello.py + stats poll in engine.log

---

Re-open with `start.bat`. Window should appear immediately; GitHub/HF only load when you open Accounts.

### 2026-12-18 — Fix Not Responding on open

- cause: boot awaited GH/HF (blocked uvicorn), pip on every start.bat, desktop waited for engine before any window
- files: `desktop.py` splash then navigate, `start.bat` skip pip if fastapi installed, `app.html` no accounts fetch on boot, shorter `gh` timeouts
- next: start.bat

---

Open **accounts** in the UI to sign in to GitHub / Hugging Face. HF is not logged in on this PC yet — paste an `hf_` token there.

### 2026-12-18 — Accounts panel (GitHub + Hugging Face)

- status: done
- files: `gh_ops.py`, `hf_ops.py`, `app.py` login/clone/create routes, `static/app.html` Accounts sheet
- works: GH already `Thunderr007` via gh keyring; repo list + clone/create; HF token login; tokens never stored in the workspace
- live: http://127.0.0.1:7865/
- blockers: Hugging Face CLI reports not logged in until a token is pasted in Accounts

---

### 2026-12-18 — OpenCode-style rebuild (video tBKLFCHOsIQ)

- status: done
- files: `app.py` `/api/turn/stream`, `tools.py` write_file/list_dir/set_todos, `modes.json` tools on code/edit/plan, `prefs.py` trusted_write, `static/app.html`
- works: live token stream, model picker, tool chips, todos pane, Ctrl+Enter send, trusted-write opt-in
- live: engine 127.0.0.1:7865
- next: use Code mode for file writes; Apply unless trusted write
- blockers: pytest not installed on system Python; local models still weaker than Claude

---

### 2026-12-15 — live stats, one-click flush, end-chat dialog

- status: done
- files: `hw.py` (NVML), `prefs.py`, `session.py` compact, `router.py` flush, `app.py` `/api/stats` `/api/chat/end`, `static/app.html`, `desktop.py`
- works: UI-only stats ~1s generating / ~4s idle, pause when hidden; flush no save prompt; 3-button end/close; autosave default off
- tests: 8 passed
- next: `start.bat`
- blockers: none. TTFT assumed load+prompt eval (non-streaming).

---

## Entries

### 2026-12-14 — log created

- phase: bootstrap
- status: done
- files: `BUILD_LOG.md`

### 2026-12-14 — live hardware (not assumed)

- GPU: NVIDIA GeForce RTX 5060 Laptop GPU 8151 MiB (~950 used, ~6900–7000 free), 0–1% util, ~57–61 C
- CPU: 13th Gen Intel i7-13650HX, 14 cores, 20 threads
- RAM: 34053414912 B (~32475 MiB), FreePhysicalMemory ~17–19 GiB
- ollama list: `qwen3.5:9b`, `gemma4:e4b`, `qwen2.5-coder:7b`, `qwen3:8b`, `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q4_K_M` (23 GB)
- ollama ps: empty
- 35B: refused (need ~29138 MiB RAM+VRAM, have ~24763) → fallback `qwen3.5:9b`

### 2026-12-14 — Phase A–D landed

- status: done
- files: `V1.00/sidecar/hw.py`, `router.py`, `modes.py`, `session.py`, `patches.py`, `tools.py`, `ollama_client.py`, `app.py`, `git_ops.py`, `paths.py`, `static/app.html`, `V1.00/config/modes.json`, `.gitignore`, `STATUS.md`
- works: `/api/hw` cache 45s; modes; sessions; flush save-then-stop; SEARCH/REPLACE; range reads; push confirm; HUD
- next: `start.bat` smoke; P1 FTS if continuing
- blockers: none. Cloud spend cap not built. `link_mbps` skipped when >10 Gbps (virtual NIC).

### 2026-12-14 — Phase E FTS + budget

- status: done
- files: `context.py`, `budget.py`, `cloud.py`, `config/cloud.json`, `tools.py`, `app.py`, `static/app.html`
- works: FTS on workspace (4 demo files); `/api/index/search` `/api/index/rebuild`; prompt trim; index hits in every turn; spend cap file (cloud disabled)
- next: start.bat; P2 remotes/browser if wanted
- blockers: none. No embeddings. Cloud not calling vendors.

### 2026-12-14 — P2 GitHub + Hugging Face

- status: done (both parts)
- files: `gh_ops.py`, `hf_ops.py`, `app.py`, `static/app.html`, `requirements.txt`
- works: `/api/gh/status|repos|create` (private, confirm); `/api/hf/whoami|models|upload` (weights only, confirm). Settings: GitHub / Hugging Face buttons.
- live: `gh` logged in as Thunderr007. `hf` CLI: not logged in (Assumption until `hf auth login`).
- next: Playwright preview if continuing
- blockers: none. No public repo create. No GGUF on git.

### 2026-12-14 — P2 preview + isolated browser

- status: done
- files: `browser.py`, `app.py`, `static/app.html`
- works: Preview tab iframe `/api/preview` (workspace html/txt only). `/api/browser/snapshot` Playwright **isolated** profile, localhost/`file://` only, confirm required. No Chrome attach.
- live: Playwright package may be missing → snapshot returns iframe fallback message (not an error in product).
- next: optional hf login / cloud enable
- blockers: none. No embeddings. No speedtest.

### 2026-12-14 — finish remaining installs + tests

- status: done
- files: `cloud.py` (real OpenAI-compatible chat if enabled), `app.py` fallback, `browser.py` (no traceback on refused), `test_core.py`, `requirements.txt`
- installed: huggingface_hub, playwright, pytest; Chromium ~314 MiB + headless shell
- tests: 6 passed
- playwright snapshot of file:// workspace HTML: run after this entry
- cloud still disabled (no spend)
- next: start.bat
- blockers: none. Cannot non-interactive `hf auth login` without a token.

### 2026-12-14 — QA polish: HUD + engine chip + layout

- status: done
- files: `static/app.html`, `hw.py`, `app.py` health, `git_ops.py`
- works: compact footer CPU/RAM/GPU/VRAM bars (local-LLM tel + MicaStats-inspired); chip shows mode default `qwen3.5:9b` not tags[0]; ctypes RAM/CPU + registry CPU name; git status prefixes repo root and UI truncates
- tests: pytest 6 passed; `/api/health` on 7865; nvidia-smi VRAM ~11% matches HUD; Git status / Send empty / Plan tab / settings
- live: engine 127.0.0.1:7865 (no 7866)
- next: `start.bat` for desktop window
- blockers: HF login / cloud still off. Git status is the Personal Projects repo (Workspacedemo is not its own git root).

### 2026-12-18 — Flush also reclaims RAM + SSD overflow

- status: done
- files: `reclaim.py`, `router.py` flush_all, `app.py` flush message, `desktop.py` flush timeout 20s, `test_core.py`
- works: after `ollama stop`, Flush kills leftover llama-server, EmptyWorkingSet on this process + ollama.exe, tries Windows standby-list purge (GGUF mmap / SSD file cache) and reports RAM + pagefile GB freed
- tests: pytest 9 passed; EmptyWorkingSet self ok
- next: restart desktop so Flush uses the new path
- blockers: full standby-list purge needs admin (SeProfileSingleProcessPrivilege); pagefile file on disk is not deleted, only commit is released

### 2026-12-14 — session resume + gzip save fix + smoke

- status: done
- files: `session.py` (mkdir + .json.gz.tmp), `app.py` POST `/api/sessions/resume`, `static/app.html` click-to-resume
- smoke: `/api/health` ok on 7866; resume id d0d0b728741b; pytest 6 passed
- next: start.bat
- blockers: none
