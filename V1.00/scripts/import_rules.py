"""Import Cursor/VS Code rules. Prefer sidecar.import_ide."""

from __future__ import annotations

import sys
from pathlib import Path

SIDECAR = Path(__file__).resolve().parents[1] / "sidecar"
sys.path.insert(0, str(SIDECAR))

from import_ide import import_all  # noqa: E402


if __name__ == "__main__":
    info = import_all(Path(r"C:\Kal new"))
    print("sources:")
    for s in info["sources"]:
        print(" ", s)
    print(info["note"])
    print("wrote", info["rulesFile"])
