"""Standalone desktop window. Not a browser tab, not VS Code/Cursor."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import tkinter
import urllib.request
from pathlib import Path
from tkinter import messagebox

HERE = Path(__file__).resolve().parent
LOG = HERE / "engine.log"
DATA_DIR = HERE.parent.parent / ".coding-agent" / "webview2"
PREFERRED_PORT = 7865

# WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS replaces AdditionalBrowserArguments
# (MicrosoftEdge/WebView2Feedback#5571). On this NVIDIA laptop, GPU compositing
# marks the WinForms host Not Responding during open/resize; --disable-gpu is
# required (WebView2Feedback#5574). Hide the control during live resize too.
os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
    "--disable-gpu --disable-gpu-compositing "
    "--disable-backgrounding-occluded-windows "
    "--disable-features=CalculateNativeWinOcclusion,ElasticOverscroll"
)
os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(DATA_DIR)


def _fail(msg: str) -> None:
    root = tkinter.Tk()
    root.withdraw()
    messagebox.showerror("Personal Coding Agent", msg)
    root.destroy()
    sys.exit(1)


def _can_connect(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _python() -> Path:
    venv_py = HERE / "venv" / "Scripts" / "python.exe"
    if venv_py.is_file():
        return venv_py
    return Path(sys.executable.replace("pythonw.exe", "python.exe"))


def _start_engine(port: int) -> subprocess.Popen:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG, "w", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(
        [
            str(_python()),
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(HERE),
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )


def _wait_engine(port: int, proc: subprocess.Popen | None, seconds: float = 20.0) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if _can_connect(port):
            return
        if proc is not None and proc.poll() is not None:
            tail = ""
            try:
                tail = LOG.read_text(encoding="utf-8", errors="replace")[-1200:]
            except OSError:
                pass
            _fail("Local engine exited before it listened.\n\n" + tail)
        time.sleep(0.1)
    _fail(f"Local engine did not start on 127.0.0.1:{port}. See engine.log.")


def _flush_models(port: int) -> None:
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/flush",
            data=json.dumps({"save": False, "force": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=20)
        return
    except Exception:
        pass
    try:
        proc = subprocess.run(
            ["ollama", "ps"],
            capture_output=True,
            text=True,
            timeout=3,
            encoding="utf-8",
            errors="replace",
        )
        for i, line in enumerate((proc.stdout or "").splitlines()):
            if i == 0 or not line.strip():
                continue
            name = line.split()[0]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                ["ollama", "stop", name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
    except Exception:
        pass


def _native_quit_ok() -> bool:
    """STA-safe. Never call evaluate_js from FormClosing (pywebview #1699)."""
    try:
        from System.Windows.Forms import (
            DialogResult,
            MessageBox,
            MessageBoxButtons,
            MessageBoxIcon,
        )

        result = MessageBox.Show(
            "Close Personal Coding Agent?",
            "Personal Coding Agent",
            MessageBoxButtons.OKCancel,
            MessageBoxIcon.Question,
        )
        return result != DialogResult.Cancel
    except Exception:
        return True


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        import webview
        import webview.platforms.edgechromium as edgechromium
    except ImportError:
        _fail("pywebview is missing. Run start.bat once so it can install.")

    _orig_edge_init = edgechromium.EdgeChrome.__init__

    def _edge_init(self, form, window, cache_dir):
        _orig_edge_init(self, form, window, cache_dir)

        def _resize_begin(_s, _e):
            try:
                self.webview.Visible = False
            except Exception:
                pass

        def _resize_end(_s, _e):
            try:
                self.webview.Visible = True
            except Exception:
                pass

        form.ResizeBegin += _resize_begin
        form.ResizeEnd += _resize_end

    edgechromium.EdgeChrome.__init__ = _edge_init

    proc = None
    port = PREFERRED_PORT
    if not _can_connect(port):
        proc = _start_engine(port)
    _wait_engine(port, proc)

    class JsApi:
        def __init__(self) -> None:
            self.window = None
            self.allow = False

        def close_app(self) -> None:
            self.allow = True
            if self.window:
                self.window.destroy()

    api = JsApi()
    window = webview.create_window(
        "Personal Coding Agent",
        f"http://127.0.0.1:{port}/",
        width=1280,
        height=840,
        min_size=(900, 560),
        text_select=True,
        confirm_close=False,
        background_color="#0f1115",
        js_api=api,
    )
    api.window = window

    def on_closing() -> bool:
        if api.allow:
            return True
        if _native_quit_ok():
            return True
        return False

    window.events.closing += on_closing
    try:
        webview.start(
            gui="edgechromium",
            debug=False,
            private_mode=False,
            storage_path=str(DATA_DIR),
        )
    finally:
        threading.Thread(target=_flush_models, args=(port,), daemon=True).start()
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    main()
