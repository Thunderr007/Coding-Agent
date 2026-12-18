# Personal Coding Agent

Standalone **desktop app** (not a website, not a Cursor/VS Code plugin). Local Ollama, your files, your git.

Public source: https://github.com/Thunderr007/Coding-Agent

**Resume:** [BUILD_LOG.md](BUILD_LOG.md) then [STATUS.md](STATUS.md). Design: [PLAN.md](PLAN.md).

## Prerequisites

- Git
- Python 3.10+
- Ollama running (`qwen3.5:9b` default if it fits VRAM; `qwen2.5-coder:7b` / `gemma4:e4b` also used)
- 16 GB RAM minimum (this PC has ~32 GB)

## Quick start

1. Start **Ollama**.
2. Double-click [start.bat](start.bat) — a **Personal Coding Agent** window opens.
3. Default workspace: `Workspacedemo` (files | editor/plan | agent).
4. Pick a mode (Ask / Code / Edit / Plan / Quick). Send → review diffs → **Apply**. Flush unloads models after save.

Do not open `127.0.0.1:7865` in a browser. That port is only the local engine behind the window.

## Accounts (V1)

- Local Ollama only.
- Git commit/push inside Personal Projects.

GitHub repo create, Hugging Face GGUF, home VPS, Colab are later.

## Import rules again

```bat
cd "C:\Kal new\Personal Projects\Coding Agent\V1.00"
python scripts\import_rules.py
```

Cursor **user** rules that live only in the cloud are not files; paste them into `V1.00/rules/user/` if needed.
