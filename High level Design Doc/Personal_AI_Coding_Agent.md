# Personal AI Coding Agent

## High-Level Design

| Field | Value |
|---|---|
| Author | Thunderr007 |
| Date | 16 December 2026 |
| Grounded in | V1.00 (`start.bat`, `V1.00/sidecar/`) |
| Labels | **Confirmed** = in the running app. **Target** = specified, not built. **Dropped** = considered and rejected. |

Do not treat Target as shipped. Resume from `BUILD_LOG.md`, then `STATUS.md`. `STATUS.md` can lag the log. Sections 1–7 are the design. Sections 8–18 are the order the product was built. Each later step assumes the earlier one already works.

---

# 1. What this is

A **local-first** coding assistant in its own Windows window, inspired by Cursor’s agent pane and by an OpenCode-style stream (live tokens, tool chips, a todo list). Default brain: **Ollama on this PC**. One official API exists and stays off until `config/cloud.json` is enabled. Bots that click ChatGPT or Claude websites are out of scope.

**Confirmed:** three panes (Files | Editor | Agent), Workspacedemo, modes Ask / Code / Edit / Plan / Quick / Flush, diffs then **Apply**, git inside Personal Projects, imported Cursor/VS Code files, FTS over the workspace, session resume, GitHub and Hugging Face from an **Accounts** sheet, HTML preview, and an isolated Playwright snapshot. Port `127.0.0.1:7865` is a **private engine**, not a site.

**Why this shape:** a cloud agent uploads the repo. Continue, Aider, and Cline already do local coding as a plugin or a CLI. A VS Code extension failed in practice (F5 never opened a usable window). pywebview + WebView2 is an owned window that still reuses HTML, without a second public site. The site was removed on purpose.

**Not goals:** a VS Code clone; scraping web chats; Cursor cloud User Rules (paste those into `rules/user/`); an always-on GPU under $20/month.

---

# 2. Requirements

| ID | Requirement | Status |
|---|---|---|
| F1–F5 | Desktop 3-pane; Workspacedemo; list/open/save; Plan/Apply; git; path jail; import rules; list Ollama models | Confirmed |
| F6 | Modes with different write and terminal rights | Confirmed (`config/modes.json`) |
| F7 | Fit a local model, then one official API if Ollama errors | Local picker Confirmed. Cloud call coded and **disabled** |
| F8 | Your CMD/PowerShell in the workspace. Model commands allowlisted | Confirmed |
| F9 | Create/replace via `write_file` (Apply unless trusted write). Dedicated delete-with-confirm | Create Confirmed. Delete Target |
| F10–F11 | Workspace FTS; session resume and session FTS (title, summary, mode, model) | Confirmed. Embeddings and full-transcript search are Target |
| F12 | GitHub and Hugging Face from Accounts: login, list, clone/create, weight upload | Confirmed. HF stays logged out until you paste a token |
| F13 | Preview; Playwright isolated profile | Confirmed |
| F14 | Per-chat “allow cloud” | Target. The switch is global `cloud.json` |
| F15 | Live token stream, tool chips, todos, model picker, HUD | Confirmed |
| N1–N3 | Prompts stay local unless cloud is on; bind `127.0.0.1`; retrieve files, do not dump the repo | Confirmed |
| N4 | LLM API key in the OS keychain | Target. Cloud key is an env var. GitHub and HF tokens use **their** official stores, not this repo |
| N5–N6 | UI talks only to the engine; commits as Thunderr007, never Cursor | Confirmed |
| N7 | ~32 GB RAM, RTX 5060 8 GB. 35B Q4 is refused when free RAM+VRAM is short | Confirmed |

---

# 3. Architecture

The window never calls Ollama, git, `gh`, or Hugging Face itself. The engine owns path checks, mode gates, confirm flags, and logs.

```
Desktop WebView2  --localhost HTTP / SSE-->  FastAPI 127.0.0.1:7865
                                                |-- router.pick + Ollama /api/chat (stream or not)
                                                |-- optional cloud.chat (off)
                                                |-- files, FTS, sessions, todos
                                                |-- git / gh keyring / HF cache
                                                +-- preview + isolated Playwright
```

**Why FastAPI, not Flask or Django:** the engine is a JSON and server-sent-events API in front of a model. FastAPI validates bodies with Pydantic and already matches the other local LLM UI on this PC (same stack, port 7865 instead of 7860). Flask would need extra libraries for the same checks. Django is a site framework with accounts and an admin, which this product refused. A Node or Go rewrite would split the agent from the Python git, Hugging Face, and Playwright libraries already used here.

**Why Ollama, not calling llama.cpp yourself:** Ollama already loads GGUF and exposes `/api/tags` and `/api/chat`, including tools and a token stream. The engine adds `num_ctx`, `num_predict`, keep-alive, and a hardware check so a 23 GB 35B model is not started when free memory is about 25 GB.

**One turn (Confirmed):** the UI prefers `POST /api/turn/stream` (tokens as they arrive). `POST /api/turn` and `/api/plan` remain for a single JSON reply. Mode spec picks the model → `router.pick` may fall back → the prompt gets rules, the recent tail, a short file map, FTS hits, and open files, trimmed to `num_ctx`. Code, Edit, and Plan may call tools (up to six steps). Patches return with `before` for a diff. **Apply** writes unless **trusted write** is on (default off). Editor Save never calls the model.

Streaming exists because a blocking chat hid time-to-first-token and looked frozen, which is what the OpenCode-style UI was meant to fix. The non-stream route stays so a client can still wait for the full plan.

---

# 4. Stack and why not the alternative

| Piece | Choice | Why this, not the alternative |
|---|---|---|
| Window | pywebview + WebView2 | The extension needed F5 and was not its own app. A browser tab was the engine, not the product. Electron would ship a second Chromium for a three-pane UI |
| Engine | FastAPI + uvicorn | See §3. Bound to `127.0.0.1` |
| Models | Ollama `:11434` | Default when it fits: `qwen3.5:9b`. Edit: `qwen2.5-coder:7b`. Quick: `gemma4:e4b`. Plan wants 35B and falls back. The UI can override the mode default |
| Cloud | One OpenAI-compatible URL, spend cap, default off | Official HTTP is auditable. Scraping free Claude/ChatGPT breaks when the page changes. Extra vendors wait until this one fallback is actually turned on |
| History | SQLite FTS + gzip transcripts | No server. Resume is a click. Search hits title and summary, not every old token, so the index stays small |
| Code search | SQLite FTS5 | Offline, no extra model. Embeddings wait until FTS misses real queries |
| Edits | `write_file` for a new or full file; SEARCH/REPLACE when a unique block exists | Whole-file JSON used to rewrite files the model had barely seen. A brand-new file has nothing to search, so `write_file` is the create path. Unique search blocks stay the safe edit |
| Trusted write | Off in `.coding-agent/prefs.json` | OpenCode writes immediately. These local models still invent files, so the default is a diff you accept. Turn trusted write on only when you want the tool to save itself |
| Git remotes | `git` plus `gh` | Personal Projects is already a git repo. `gh` is the official client. A hand-rolled GitHub API would redo auth and the keyring |
| Weights | `huggingface_hub` | GGUF and adapters stay off GitHub. The Hub client creates and uploads those repos |
| Accounts | Token pasted once into `gh auth login` or `huggingface_hub.login` | The secret stays in the GitHub keyring or the HF cache. Copying it into this repo or into SQLite would put it next to source. A browser login for GitHub is only the official `gh` device window |
| Your terminal | subprocess, cwd = workspace, 60s | An allowlist on *your* shell would block ordinary Windows work |
| Model terminal | `git python pip npm npx pnpm node pytest` | The model must not get an open shell. Installers get 180s; everything else 60s |
| Browser | iframe preview; Playwright with its own profile | Local HTML does not need Brave cookies. Attaching to daily Chrome was rejected |
| HUD | `/api/stats` about 1s while generating, about 4s idle, paused when hidden | Same idea as LM Studio: see load, VRAM, and tokens/s without a second monitoring app. NVML is used because Ollama’s process list does not report GPU temperature |

Continue, Aider, Cline, and OpenCode are **references**. Their UIs are not vendored. `V1.00/extension/` is a leftover, not the product.

---

# 5. Modes, tools, todos

Profiles live in `modes.json`, not only in the prompt. Each mode sets model, `num_ctx`, tools, and whether writes or a terminal are allowed.

| Mode | Writes | Tools | Use |
|---|---|---|---|
| Ask | No | No | Explain. Plain prose, no JSON |
| Quick | No | No | One or two sentences (`gemma4:e4b`, 8k) |
| Plan | Plan file; read tools | list_dir, read_range, search, set_todos | Steps. Heavy model, fallback `qwen3.5:9b`. No shell |
| Edit | Patches | read_range, search, write_file, apply_patch | One change. No shell (`qwen2.5-coder:7b`) |
| Code | After Apply, unless trusted write | those plus run, git_status, set_todos | Up to 6 steps |
| Flush | Unloads models | — | Frees VRAM. Does not save first |

**Why several modes:** one loop made small models emit JSON in chat and call tools while answering a question. Ask and Quick forbid tools. Edit forbids the shell. Only Code gets `run`.

**Todos** are a tool (`set_todos`) drawn in the agent pane. They are a checklist for the same model, not a second planner. A separate “todo model” would spend another load of VRAM for a list the main model can already emit.

The 1.5B test model is retired. The 35B weight stays installed and is refused when `router.pick` sees too little free RAM+VRAM.

---

# 6. Workspace, memory, remotes, browser

**Files (Confirmed):** default `Workspacedemo`. List, open, save. Skip `venv`, `node_modules`, `.git`, `gguf`. This window is the IDE.

**Memory (Confirmed):** `.coding-agent/sessions.sqlite` (FTS on title, summary, mode, model) plus gzip transcripts. The prompt gets the recent tail, not the whole chat.

**Git (Confirmed):** status, commit, push. Push requires `confirm=true`. No Cursor trailers. Never `.gguf`, `.safetensors`, or `.env`. Git status is the Personal Projects repo; Workspacedemo is not its own root.

**Accounts (Confirmed):** GitHub status, token login, official web login, logout, repo list, clone into Personal Projects, create-private. Hugging Face whoami, token login, logout, list, create a model repo, upload weights. Public GitHub create is not offered. **Colab** is still Target. Not Gmail or Calendar.

**Browser (Confirmed):** Preview for workspace html/txt/md/css/js/json/svg. Snapshot only for `127.0.0.1` or a `file://` path under Personal Projects, and only with confirm. Profile: `.coding-agent/pw-profile`.

---

# 7. Security, routes, what is left

| Control | Mechanism |
|---|---|
| Network / paths | `127.0.0.1`; paths must resolve under Personal Projects |
| Writes | Diff then Apply. Trusted write is an explicit pref, default off |
| Model shell | Allowlist + timeout |
| Git / GitHub / HF / browser | `confirm=true` on push, repo create, clone, upload, snapshot |
| Tokens | `gh` keyring and HF cache only. The Accounts form does not write them into the workspace |
| Cloud | Off, plus a local USD cap |
| Prompt injection | Mode flags and the path jail still apply if a README says to ignore them |

**Routes in the app:** `/`, `/api/health`, `/api/hw`, `/api/stats`, `/api/models`, `/api/prefs`, `/api/files`, `/api/file`, `/api/plan`, `/api/turn`, `/api/turn/stream`, `/api/apply`, `/api/mode`, `/api/flush`, `/api/cancel`, `/api/chat/end`, `/api/term`, `/api/git/*`, `/api/import-ide`, `/api/index/*`, `/api/sessions`, `/api/sessions/resume`, `/api/gh/status|repos|login|login-web|logout|clone|create`, `/api/hf/whoami|models|login|logout|create|upload`, `/api/preview`, `/api/browser/snapshot`, `/api/cloud`.

| Decision | Why |
|---|---|
| Stay on the Python engine | Streaming, FTS, and remotes already live there |
| FTS before vectors | The demo tree is small. Vectors need a model before they beat FTS |
| Refuse 35B | Loading 23 GB into ~8 GB VRAM plus limited free RAM stalls the machine |
| Official CLIs for accounts | `gh` and Hugging Face already store tokens. A homemade login database would be a second secret store to leak |
| No website bots, no daily-browser attach | Both skip official auth and pull in unrelated accounts |

**Still Target:** OS keyring for the LLM API key; per-chat cloud switch; embeddings; tree-sitter; full-transcript search; delete-with-confirm; home-server URL; Colab; Monaco; more than one model vendor; a low-code canvas. **Dropped:** the VS Code extension as the UI; a public web app; driving Brave/Chrome; unofficial chat-site logins.

Grow this FastAPI engine. Local model first, approve before write unless you opt in, official remotes only, no public website.

**References:** Continue (Ollama, roles); Aider (`num_ctx`, search/replace); Cline (local-model limits); OpenCode (stream, tools, todos — video tBKLFCHOsIQ); `gh auth login`; `HfApi`; Cursor `.cursor/rules/*.mdc` on disk.

---

# 8. Fix the constraint before the interface

The product is a coding assistant whose default model runs on this PC, whose files stay on this PC, and whose git writes stay inside Personal Projects. Weights go to Hugging Face, not into git. Commits are the user's. Chat websites are not a model backend.

That constraint decides the order. A full editor, a home server, Colab, and extra vendors are later steps. They are not required to prove the loop.

---

# 9. One loop: goal, plan, diff, Apply

The first working slice is not an IDE. It is one request.

1. You type a goal.
2. The engine packs a short prompt (rules and the files you have open).
3. Ollama returns a plan and patches.
4. You read the diff.
5. Apply writes. Save in the editor does not call the model.

The engine is FastAPI on `127.0.0.1:7865`. Ollama stays on `11434`. A small coder model is enough to test the loop. A large model is a later choice, after the loop is trustworthy.

---

# 10. Put that loop in a sidebar

The first shell is a VS Code / Cursor extension: an agent sidebar that talks to the engine. The editor, file tree, and terminal still belong to the host. Launch is F5 in an extension host.

This step proves the HTTP loop. It does not produce an independent app. If F5 is not how you open the product, this shell is the wrong home.

---

# 11. Learn that the engine is not the window

Opening `127.0.0.1:7865` in a browser shows the engine. Early on, that URL had no page, so the browser showed an API error. A status page at `/` only explains the engine. It is still not the coding assistant.

So the next step is a window that calls the engine. It is not “use the browser as the app.”

---

# 12. Give the loop its own window

`start.bat` opens a desktop window (pywebview, WebView2). The page inside that window is served by the same engine, and you do not visit the port yourself.

The window is three panes, simpler than Cursor: Files, Editor, Agent. The first workspace is `Workspacedemo`, so the model edits a demo tree you control. List, open, and save work before any extra tool does.

---

# 13. Keep a single interface

A second interface (the same UI as a site, or a site plus the window) splits the product. After the desktop window works, the site is removed. `start.bat` is the way in. The port remains a private engine behind the window.

The extension folder can stay on disk. It is not the product.

---

# 14. Add house rules and git, still without a second brain

Only after the window can open and save files:

1. Import Cursor and VS Code rule files (`.mdc`, `settings.json`) into `V1.00/rules/`. Cloud-only user rules are pasted by hand into `rules/user/`.
2. Resolve every path under Personal Projects. Refuse escapes.
3. Git status, commit, and push from the window. Push asks for confirmation.
4. Never stage `.gguf`, `.safetensors`, or `.env`. No Cursor identity on a commit.

GitHub, Hugging Face, and Colab are still not this step. Local git is.

---

# 15. Split behaviour into modes, then remember the chat

One prompt that both chats and edits makes a small model emit patches while you only asked a question. Modes come next, in `config/modes.json`:

| Mode | What this step allows |
|---|---|
| Ask, Quick | Prose only. No tools, no writes |
| Plan | Steps and patches. No shell |
| Edit | Patches only. No shell |
| Code | Tools, including an allowlisted command |
| Flush | Unload models and free VRAM |

Then store the chat (SQLite plus a gzip transcript) so a later turn can resume. Search the workspace with FTS and send hits, not the whole tree. Trim the prompt to `num_ctx`. Prefer SEARCH/REPLACE on an existing file. Use a full write only when the file is new or the replacement is small.

Hardware check sits here too: if the 35B weight does not fit free RAM and VRAM, the engine falls back to `qwen3.5:9b` instead of stalling the PC.

---

# 16. Add official remotes and a local preview

With files, git, and modes already gated:

1. GitHub through `gh`: status, list, clone, create a private repo. Confirm before create or clone.
2. Hugging Face through the official client: whoami, list, create a model repo, upload weights. Confirm before upload. Tokens stay in the `gh` keyring or the Hugging Face cache, not in the project folder.
3. Preview workspace HTML inside the window.
4. Optional Playwright snapshot, isolated profile, only `127.0.0.1` or a workspace `file://`, and only with confirm.

A paid model API can exist in code with a spend cap and stay off. It is a fallback when Ollama fails, not the default brain.

---

# 17. Show the work as it happens

The last interface step is the one you use now.

1. Stream tokens (`/api/turn/stream`) so a long reply is visible while it generates. Keep the non-stream turn for a single JSON plan.
2. Show which tool ran. Let Code, Edit, and Plan call tools. Cap the loop (six steps).
3. A todo list is one of those tools, drawn in the agent pane. It is not a second model.
4. Pick a model in the window. The mode still has a default.
5. A stats strip shows load, VRAM, RAM, and tokens per second.
6. Trusted write stays off. The model proposes a file; Apply writes it. You can turn trusted write on later.
7. Accounts is a sheet in the same window: sign in to GitHub or Hugging Face, then list and create from there. Your own terminal (CMD or PowerShell) is separate from the model's allowlisted `run`.

---

# 18. Stop

This sequence ends at a local desktop agent that can plan, edit, search, remember a session, talk to git, and reach GitHub and Hugging Face through official clients.

These are not steps in this sequence: a home server, Colab, more than one cloud model vendor, embeddings, a full editor such as Monaco, and a low-code canvas. They wait until the loop above is the daily tool.
