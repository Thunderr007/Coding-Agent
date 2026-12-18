from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

OLLAMA_BASE = "http://127.0.0.1:11434"


def list_models_detail() -> list[dict[str, Any]]:
    with httpx.Client(timeout=10.0) as client:
        r = client.get(f"{OLLAMA_BASE}/api/tags")
        r.raise_for_status()
        return list((r.json().get("models") or []))


def running_names() -> list[str]:
    names: list[str] = []
    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{OLLAMA_BASE}/api/ps")
            r.raise_for_status()
            for m in r.json().get("models") or []:
                n = m.get("name") or m.get("model")
                if n:
                    names.append(n)
    except Exception:
        pass
    return names


def unload(model: str) -> None:
    """keep_alive 0 then ollama stop. Does not change NVIDIA/OS settings."""
    payloads = (
        {"model": model, "prompt": "", "keep_alive": 0},
        {"model": model, "prompt": "", "keep_alive": "0"},
        {"model": model, "prompt": "", "keep_alive": "0s"},
    )
    with httpx.Client(timeout=45.0) as client:
        for payload in payloads:
            try:
                client.post(f"{OLLAMA_BASE}/api/generate", json=payload)
            except Exception:
                continue
    try:
        import subprocess

        subprocess.run(
            ["ollama", "stop", model],
            capture_output=True,
            text=True,
            timeout=60,
            encoding="utf-8",
            errors="replace",
        )
    except Exception:
        pass


async def list_models() -> list[str]:
    names: list[str] = []
    for m in list_models_detail():
        name = m.get("name")
        if name:
            names.append(name)
    return names


def _ollama_err(status: int, text: str, model: str) -> str:
    blob = (text or "").strip().replace("\n", " ")[:400]
    hint = ""
    low = blob.lower()
    if "cuda" in low or "0xc0000409" in low or "flash" in low:
        hint = " This GPU crashed loading that model. Use qwen3.5:9b / qwen3:8b / qwen2.5-coder:7b, not gemma4."
    return f"Ollama {status} ({model}): {blob or 'no body'}.{hint}"


def _payload(
    model: str,
    messages: list[dict[str, Any]],
    *,
    stream: bool,
    num_ctx: int,
    num_predict: int,
    keep_alive: str,
    think: bool,
    tools: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": stream,
        "keep_alive": keep_alive,
        "think": think,
        "options": {"num_ctx": num_ctx, "num_predict": num_predict},
    }
    if tools:
        payload["tools"] = tools
    return payload


def preload(model: str, keep_alive: str = "15m") -> dict[str, Any]:
    """Load weights into Ollama without a real prompt. Blocks until ready or error."""
    payload = {"model": model, "prompt": "", "keep_alive": keep_alive, "stream": False}
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0)) as client:
        r = client.post(f"{OLLAMA_BASE}/api/generate", json=payload)
        if r.status_code >= 400:
            raise RuntimeError(_ollama_err(r.status_code, r.text, model))
        return r.json()


async def chat(
    model: str,
    messages: list[dict[str, Any]],
    *,
    num_ctx: int = 16384,
    num_predict: int = 4096,
    keep_alive: str = "15m",
    think: bool = False,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload = _payload(
        model, messages, stream=False, num_ctx=num_ctx, num_predict=num_predict,
        keep_alive=keep_alive, think=think, tools=tools,
    )
    timeout = httpx.Timeout(600.0, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(f"{OLLAMA_BASE}/api/chat", json=payload)
        if r.status_code >= 400:
            raise RuntimeError(_ollama_err(r.status_code, r.text, model))
        return r.json()


async def chat_events(
    model: str,
    messages: list[dict[str, Any]],
    *,
    num_ctx: int = 16384,
    num_predict: int = 4096,
    keep_alive: str = "15m",
    think: bool = False,
    tools: list[dict[str, Any]] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    payload = _payload(
        model, messages, stream=True, num_ctx=num_ctx, num_predict=num_predict,
        keep_alive=keep_alive, think=think, tools=tools,
    )
    timeout = httpx.Timeout(600.0, connect=10.0)
    acc = ""
    calls: list[Any] = []
    last: dict[str, Any] = {}
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream("POST", f"{OLLAMA_BASE}/api/chat", json=payload) as r:
            if r.status_code >= 400:
                err = (await r.aread()).decode("utf-8", errors="replace")
                raise RuntimeError(_ollama_err(r.status_code, err, model))
            async for line in r.aiter_lines():
                if not line:
                    continue
                obj = json.loads(line)
                last = obj
                msg = obj.get("message") or {}
                part = msg.get("content") or ""
                if part:
                    acc += part
                    yield {"type": "token", "text": part}
                if msg.get("tool_calls"):
                    calls = msg.get("tool_calls") or calls
                if obj.get("done"):
                    yield {
                        "type": "done",
                        "content": acc,
                        "tool_calls": calls or msg.get("tool_calls") or [],
                        "raw": last,
                    }
