# Personal Coding Agent

Own Cursor-like **desktop** agent: **your** models (local Ollama), **your** files, **your** git. Not a website. Not a Cursor plugin.

Home: `C:\Kal new\Personal Projects\Coding Agent`  
Resume: [STATUS.md](STATUS.md).

## Constraints

- Git only inside Personal Projects; private GitHub default; GGUF on Hugging Face later, never GitHub.
- Commits as Thunderr007 only — no Cursor/agent author.
- Default inference: local Ollama.
- **No web app** — do not open the engine in a browser. `start.bat` is the product.

## Layout

```text
Coding Agent/
  STATUS.md
  README.md
  PLAN.md
  start.bat          # desktop window only
  Workspacedemo/     # default files for the agent
  V1.00/
    sidecar/         # engine + desktop.py
    rules/
    scripts/
    extension/       # leftover; not used
```

## Architecture

- **Desktop window** (`desktop.py` / WebView2) is the only UI.
- **Engine** on localhost talks to Ollama, files, git. It is not a site to visit.
- **Router (V1):** local Ollama only.
- **Rules:** import from `.cursor/rules` and VS Code/Cursor `settings.json`.

## V1.00

3-pane window: Files | Editor | Agent. Default workspace `Workspacedemo`. Plan → diffs → Apply.

## Later

GitHub/HF/Colab, stronger models, richer editor — still desktop, not a web product.
