from pathlib import Path

import pytest

import pocket
from pocket import check_screen, fallback_screen
from pocket import writer
from pocket.reader import ReaderError


def make_controls():
    return [
        {
            "id": "c1",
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
            "id": "c2",
            "type": "Text",
            "name": "Display is 0",
            "enabled": True,
            "rect": [0, 50, 200, 30],
            "actions": [],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": "c3",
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
            "id": "c4",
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
            "id": "c5",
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


def make_snapshot(snapshot_id="s1"):
    return {
        "snapshot_id": snapshot_id,
        "window": {"title": "Calculator", "process": "calc.exe"},
        "controls": make_controls(),
        "truncated": False,
        "read_ms": 1,
    }


def screen_with(items, snapshot_id="s1"):
    return {
        "snapshot_id": snapshot_id,
        "title": "Calculator",
        "sections": [
            {
                "heading": "All",
                "layout": "list",
                "columns": 1,
                "items": items,
            }
        ],
    }


def test_write_screen_returns_checked_built_in_screen():
    snapshot = make_snapshot()
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "built-in"
    assert screen["sections"] == fallback_screen(snapshot)["sections"]
    assert check_screen(snapshot, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }


def test_no_ai_screen_or_network_code_remains():
    assert not hasattr(writer, "ai_screen")
    assert not hasattr(pocket, "ai_screen")
    for name in (
        "SYSTEM_PROMPT",
        "API_URL",
        "DEFAULT_MODEL",
        "TIMEOUT_S",
        "_CACHE",
        "_request_completion",
        "_open_url",
    ):
        assert not hasattr(writer, name)
    source = Path(writer.__file__).read_text(encoding="utf-8")
    for word in (
        "ai_screen",
        "FIREWORKS",
        "Fireworks",
        "urllib",
        "socket",
        "SYSTEM_PROMPT",
        "API_URL",
        "_CACHE",
        "prompt_tokens",
        "completion_tokens",
    ):
        assert word not in source


def test_invented_id_is_rejected_by_checker():
    snapshot = make_snapshot()
    invented = screen_with(
        [{"control": "c99", "label": "Ghost", "emphasis": "normal"}]
    )
    result = check_screen(snapshot, invented)
    assert result["ok"] is False
    assert "invented id 'c99'" in result["errors"]


def test_write_screen_raises_reader_error_if_a_screen_invents_an_id(monkeypatch):
    snapshot = make_snapshot()
    invented = screen_with(
        [{"control": "c99", "label": "Ghost", "emphasis": "normal"}]
    )
    monkeypatch.setattr(writer, "fallback_screen", lambda _snap: invented)
    with pytest.raises(ReaderError, match="invented id 'c99'"):
        writer.write_screen(snapshot)


def test_write_screen_appends_missing_controls_and_checks_again(monkeypatch):
    snapshot = make_snapshot()
    partial = screen_with(
        [{"control": "c1", "label": "7", "emphasis": "normal"}]
    )
    monkeypatch.setattr(writer, "fallback_screen", lambda _snap: partial)

    screen = writer.write_screen(snapshot)

    assert check_screen(snapshot, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }
    more = [section for section in screen["sections"] if section["heading"] == "More"]
    assert len(more) == 1
    more_items = {item["control"]: item for item in more[0]["items"]}
    assert set(more_items) == {"c3", "c4", "c5"}
    assert more_items["c5"]["emphasis"] == "danger"
    assert screen["source"] == "built-in"


def test_write_screen_raises_when_a_missing_control_cannot_be_fixed(monkeypatch):
    snapshot = make_snapshot()
    duplicate = screen_with(
        [
            {"control": "c1", "label": "7", "emphasis": "normal"},
            {"control": "c1", "label": "7", "emphasis": "normal"},
        ]
    )
    monkeypatch.setattr(writer, "fallback_screen", lambda _snap: duplicate)
    with pytest.raises(ReaderError, match="duplicate id 'c1'"):
        writer.write_screen(snapshot)
