# High-level Design Doc

One pack: design and project sequence together.

| File | Use |
|---|---|
| `Personal_AI_Coding_Agent.md` | Source |
| `Personal_AI_Coding_Agent.docx` | Word |
| `Personal_AI_Coding_Agent.pdf` | PDF |
| `generate_hld.py` | Rebuild Word and PDF from the Markdown |

```bat
cd "C:\Kal new\Personal Projects\Coding Agent\V1.00\sidecar"
venv\Scripts\python.exe "..\..\High level Design Doc\generate_hld.py"
```

Needs `python-docx` and `reportlab` in that venv.
