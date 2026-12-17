import json
import urllib.request

import pytest

from pocket import check_screen, fallback_screen
from pocket import writer

KEY = "fw-test-secret-key-123"


class FakeResponse:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")
        self.closed = False

    def read(self):
        return self._raw

    def close(self):
        self.closed = True


class FakeOpener:
    """A fake HTTP opener: records requests and returns canned replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.timeouts = []

    @property
    def calls(self):
        return len(self.requests)

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        if not self.replies:
            raise AssertionError("unexpected extra HTTP call")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return FakeResponse(reply)


@pytest.fixture(autouse=True)
def clean_writer(monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.delenv("POCKET_MODEL", raising=False)
    writer._CACHE.clear()

    def no_network(*args, **kwargs):
        raise AssertionError("real network call attempted")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    yield
    writer._CACHE.clear()


def make_controls(text="Display is 0", prefix="c"):
    return [
        {
            "id": f"{prefix}1",
            "type": "Button",
            "name": "Seven",
            "enabled": True,
            "rect": [0, 0, 40, 40],
            "actions": ["press"],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": f"{prefix}2",
            "type": "Text",
            "name": text,
            "enabled": True,
            "rect": [0, 50, 200, 30],
            "actions": [],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": f"{prefix}3",
            "type": "Edit",
            "name": "Notes",
            "enabled": True,
            "rect": [0, 100, 200, 30],
            "actions": ["set_value"],
            "value": "secret note text",
            "parent": None,
            "sensitive": False,
        },
        {
            "id": f"{prefix}4",
            "type": "Edit",
            "name": "Password",
            "enabled": True,
            "rect": [0, 150, 200, 30],
            "actions": ["set_value"],
            "value": "hunter2-secret",
            "parent": None,
            "sensitive": True,
        },
        {
            "id": f"{prefix}5",
            "type": "Button",
            "name": "Delete",
            "enabled": True,
            "rect": [0, 200, 40, 40],
            "actions": ["press"],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
    ]


def make_snapshot(
    snapshot_id="s1",
    text="Display is 0",
    prefix="c",
    process="calc.exe",
    title="Calculator",
):
    return {
        "snapshot_id": snapshot_id,
        "window": {"title": title, "process": process},
        "controls": make_controls(text=text, prefix=prefix),
        "truncated": False,
        "read_ms": 1,
    }


def screen_with(items, snapshot_id="s1", title="Calculator"):
    return {
        "snapshot_id": snapshot_id,
        "title": title,
        "sections": [
            {
                "heading": "All",
                "layout": "list",
                "columns": 1,
                "items": items,
            }
        ],
    }


def good_screen(snapshot_id="s1", text="Display is 0", prefix="c"):
    return screen_with(
        [
            {"control": f"{prefix}1", "label": "7", "emphasis": "normal"},
            {"control": f"{prefix}2", "label": text, "emphasis": "normal"},
            {"control": f"{prefix}3", "label": "Notes", "emphasis": "normal"},
        ],
        snapshot_id=snapshot_id,
    )


def api_reply(screen, prompt_tokens=10, completion_tokens=5):
    return {
        "choices": [
            {"message": {"role": "assistant", "content": json.dumps(screen)}}
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


def request_json(request):
    return json.loads(request.data.decode("utf-8"))


def test_good_answer_is_used_and_shows_source_time_and_tokens(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap = make_snapshot()
    opener = FakeOpener([api_reply(good_screen(), 12, 8)])
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    screen = writer.write_screen(snap)

    assert screen["source"] == "ai"
    assert screen["snapshot_id"] == "s1"
    assert screen["prompt_tokens"] == 12
    assert screen["completion_tokens"] == 8
    assert screen["total_tokens"] == 20
    assert isinstance(screen["write_ms"], int)
    assert screen["write_ms"] >= 0
    assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}
    assert opener.calls == 1
    assert opener.timeouts == [6.0]

    request = opener.requests[0]
    assert request.full_url == writer.API_URL
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    body = request_json(request)
    assert body["model"] == writer.DEFAULT_MODEL
    assert body["response_format"] == {"type": "json_object"}
    assert "untrusted" in body["messages"][0]["content"].lower()
    assert KEY not in request.data.decode("utf-8")
    assert KEY not in json.dumps(screen)

    # Controls the model left out are kept under a More section.
    more = [section for section in screen["sections"] if section["heading"] == "More"]
    assert len(more) == 1
    more_items = {item["control"]: item for item in more[0]["items"]}
    assert set(more_items) == {"c4", "c5"}
    assert more_items["c5"]["emphasis"] == "danger"


def test_pocket_model_override(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    monkeypatch.setenv("POCKET_MODEL", "accounts/fireworks/models/custom-model")
    snap = make_snapshot()
    opener = FakeOpener([api_reply(good_screen())])
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    writer.ai_screen(snap)

    assert request_json(opener.requests[0])["model"] == "accounts/fireworks/models/custom-model"


def test_invented_id_then_good_retries_once_with_the_errors(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap = make_snapshot()
    invented = screen_with(
        [{"control": "c99", "label": "Ghost", "emphasis": "normal"}]
    )
    opener = FakeOpener(
        [api_reply(invented, 5, 3), api_reply(good_screen(), 6, 4)]
    )
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    screen = writer.ai_screen(snap)

    assert screen["source"] == "ai"
    assert opener.calls == 2
    assert screen["prompt_tokens"] == 11
    assert screen["completion_tokens"] == 7
    assert screen["total_tokens"] == 18
    second_request = json.dumps(request_json(opener.requests[1]))
    assert "invented id 'c99'" in second_request
    assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}


def test_invented_id_twice_falls_back_to_built_in(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap = make_snapshot()
    invented = screen_with(
        [{"control": "c99", "label": "Ghost", "emphasis": "normal"}]
    )
    opener = FakeOpener(
        [api_reply(invented, 5, 3), api_reply(invented, 6, 4)]
    )
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    screen = writer.ai_screen(snap)

    assert screen["source"] == "built-in"
    assert "invented id 'c99'" in screen["reason"]
    assert screen["sections"] == fallback_screen(snap)["sections"]
    assert screen["prompt_tokens"] == 11
    assert screen["completion_tokens"] == 7
    assert opener.calls == 2
    assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}
    assert KEY not in json.dumps(screen)


def test_timeout_falls_back_to_built_in(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap = make_snapshot()
    opener = FakeOpener([TimeoutError("timed out")])
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    screen = writer.ai_screen(snap)

    assert screen["source"] == "built-in"
    assert "timed out" in screen["reason"].lower()
    assert screen["sections"] == fallback_screen(snap)["sections"]
    assert screen["prompt_tokens"] == 0
    assert screen["completion_tokens"] == 0
    assert opener.calls == 1
    assert opener.timeouts == [6.0]
    assert KEY not in json.dumps(screen)


def test_no_key_uses_built_in_without_calling_the_api():
    snap = make_snapshot()
    screen = writer.ai_screen(snap)
    assert screen["source"] == "built-in"
    assert "FIREWORKS_API_KEY" in screen["reason"]
    assert screen["sections"] == fallback_screen(snap)["sections"]
    assert screen["write_ms"] >= 0
    assert screen["prompt_tokens"] == 0
    assert screen["completion_tokens"] == 0


def test_value_and_password_never_in_request_body(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap = make_snapshot()
    opener = FakeOpener([api_reply(good_screen())])
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    writer.ai_screen(snap)

    request = opener.requests[0]
    raw_body = request.data.decode("utf-8")
    assert "hunter2-secret" not in raw_body
    assert "secret note text" not in raw_body
    assert KEY not in raw_body

    body = json.loads(raw_body)
    user_payload = json.loads(body["messages"][1]["content"])
    controls = user_payload["controls"]
    assert [control["id"] for control in controls] == ["c1", "c2", "c3", "c5"]
    for control in controls:
        assert set(control.keys()) == {
            "id",
            "type",
            "name",
            "enabled",
            "actions",
            "rect",
        }
        assert "value" not in control
        assert "sensitive" not in control
    assert all(control["name"] != "Password" for control in controls)
    assert all(control["id"] != "c4" for control in controls)


def test_cache_hit_after_only_text_changes(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap1 = make_snapshot(snapshot_id="s1", text="Display is 0", prefix="c")
    opener = FakeOpener(
        [api_reply(good_screen(snapshot_id="s1", text="Display is 0", prefix="c"), 12, 8)]
    )
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    first = writer.ai_screen(snap1)
    assert first["source"] == "ai"
    assert opener.calls == 1

    snap2 = make_snapshot(snapshot_id="s2", text="Display is 15", prefix="d")
    second = writer.ai_screen(snap2)

    assert opener.calls == 1  # the API was not called again
    assert second["source"] == "ai"
    assert second["snapshot_id"] == "s2"
    assert second["prompt_tokens"] == 0
    assert second["completion_tokens"] == 0
    assert second["total_tokens"] == 0
    assert second.get("cached") is True
    assert isinstance(second["write_ms"], int)
    assert check_screen(snap2, second) == {"ok": True, "errors": [], "missing": []}

    items = {
        item["control"]: item
        for section in second["sections"]
        for item in section["items"]
    }
    assert set(items) == {"d1", "d2", "d3", "d4", "d5"}
    assert items["d1"]["label"] == "7"
    assert items["d2"]["label"] == "Display is 15"
    assert items["d3"]["label"] == "Notes"
    assert items["d4"]["label"] == "Password"


def test_cache_keeps_at_most_fifty_layouts(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snaps = []
    replies = []
    for index in range(51):
        snap = make_snapshot(snapshot_id=f"s{index}", prefix=f"x{index}_")
        snap["controls"][0]["name"] = f"Button {index}"
        snaps.append(snap)
        replies.append(
            api_reply(
                screen_with(
                    [
                        {
                            "control": f"x{index}_1",
                            "label": f"B{index}",
                            "emphasis": "normal",
                        }
                    ],
                    snapshot_id=f"s{index}",
                )
            )
        )
    opener = FakeOpener(replies)
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    for snap in snaps:
        screen = writer.ai_screen(snap)
        assert screen["source"] == "ai"

    assert len(writer._CACHE) == 50


def test_write_screen_uses_built_in_fallback():
    snapshot = make_snapshot()
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "built-in"
    assert screen["sections"] == fallback_screen(snapshot)["sections"]
    assert screen["reason"]
    assert check_screen(snapshot, screen) == {"ok": True, "errors": [], "missing": []}


def test_ai_hook_is_the_one_place_for_a_model_screen(monkeypatch):
    snapshot = make_snapshot()
    assert writer.ai_screen(snapshot)["source"] == "built-in"

    valid = fallback_screen(snapshot)
    monkeypatch.setattr(writer, "ai_screen", lambda snap: dict(valid))
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "ai"
    assert check_screen(snapshot, screen)["ok"] is True

    bad = {"snapshot_id": "s1", "title": "Bad", "sections": []}
    monkeypatch.setattr(writer, "ai_screen", lambda snap: bad)
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "built-in"
