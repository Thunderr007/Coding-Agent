from pathlib import Path

import browser
import budget
import gh_ops
import patches
import prefs
import session
from app import _humanize_reply


def test_patch_search():
    t = "a\nhello\nb"
    assert patches.apply_one(t, {"search": "hello", "replace": "hi"}) == "a\nhi\nb"


def test_budget_trims():
    _, u, b = budget.fit("s", "Open:\n" + ("x" * 20000) + "\nGoal:\nz", num_ctx=512)
    assert b["trimmed"]
    assert "Goal:" in u


def test_preview_ok():
    ws = Path(r"C:\Kal new\Personal Projects\Coding Agent\Workspacedemo")
    p = browser.preview_file(ws, "index.html")
    assert p.name == "index.html"


def test_browser_blocks_remote():
    assert browser.allowed_http("http://127.0.0.1:7865/")
    assert not browser.allowed_http("https://example.com")


def test_compact_strips_thinking():
    d = {
        "id": "x",
        "title": "t",
        "messages": [{"role": "assistant", "content": "<think>hidden</think>hello", "ts": 1}],
        "kv_cache": {"no": True},
    }
    c = session.compact(d)
    assert "hidden" not in (c["messages"][0]["content"] or "")
    assert c["messages"][0]["content"] == "hello"
    assert "kv_cache" not in c


def test_humanize_json_patch_answer():
    raw = '```json\n[{ "op": "add", "path": "/answer", "value": "2" }]\n```'
    assert _humanize_reply(raw, {}) == "2"


def test_prefs_defaults():
    p = prefs.DEFAULT
    assert p["autosave"] is False
    assert p["remember_close_choice"] is False
    assert p["flush_on_exit"] is True


def test_reclaim_page_mib():
    import reclaim

    ram, page = reclaim.page_mib({"ram_used_mib": 1024, "page_used_mib": 512})
    assert ram == 1024 and page == 512
    assert reclaim.page_mib({}) == (0, 0)


def test_gh_public_blocked():
    try:
        gh_ops.create_private(
            Path(r"C:\Kal new\Personal Projects\Coding Agent\Workspacedemo"),
            "x",
            confirm=True,
            public=True,
        )
        assert False
    except ValueError:
        pass
