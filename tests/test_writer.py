from pocket import check_screen, fallback_screen
from pocket import writer


def make_snapshot():
    return {
        "snapshot_id": "s1",
        "window": {"title": "Calculator", "process": "calc.exe"},
        "controls": [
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
        ],
        "truncated": False,
        "read_ms": 1,
    }


def test_write_screen_uses_built_in_fallback():
    snapshot = make_snapshot()
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "built-in"
    assert screen["sections"] == fallback_screen(snapshot)["sections"]
    assert check_screen(snapshot, screen) == {"ok": True, "errors": [], "missing": []}


def test_ai_hook_is_the_one_place_for_a_model_screen(monkeypatch):
    snapshot = make_snapshot()
    assert writer.ai_screen(snapshot) is None

    valid = fallback_screen(snapshot)
    monkeypatch.setattr(writer, "ai_screen", lambda snap: dict(valid))
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "ai"
    assert check_screen(snapshot, screen)["ok"] is True

    bad = {"snapshot_id": "s1", "title": "Bad", "sections": []}
    monkeypatch.setattr(writer, "ai_screen", lambda snap: bad)
    screen = writer.write_screen(snapshot)
    assert screen["source"] == "built-in"
