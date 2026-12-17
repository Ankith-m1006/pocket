import json
import urllib.request
from pathlib import Path

import pytest

from pocket import check_screen, fallback_screen, needs_confirmation
from pocket import labels as labels_module
from pocket import writer


KEY = "fw-review-004-key"


class FakeResponse:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def close(self):
        pass


class FakeOpener:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def __call__(self, request, timeout=None):
        self.calls += 1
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


def control(
    control_id,
    name,
    rect,
    control_type="Button",
    actions=None,
    value=None,
    sensitive=False,
    enabled=True,
):
    if actions is None:
        actions = ["press"] if control_type == "Button" else []
    return {
        "id": control_id,
        "type": control_type,
        "name": name,
        "enabled": enabled,
        "rect": list(rect),
        "actions": list(actions),
        "value": value,
        "parent": None,
        "sensitive": sensitive,
    }


def snapshot(controls, snapshot_id="s1", process="calc.exe"):
    return {
        "snapshot_id": snapshot_id,
        "window": {"title": "Calculator", "process": process},
        "controls": controls,
        "truncated": False,
        "read_ms": 1,
    }


def api_reply(screen):
    return {
        "choices": [
            {"message": {"role": "assistant", "content": json.dumps(screen)}}
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def screen_with(snapshot_id, items):
    return {
        "snapshot_id": snapshot_id,
        "title": "Calculator",
        "sections": [
            {"heading": "", "layout": "list", "columns": 1, "items": items}
        ],
    }


def calculator_controls():
    """Controls with rects copied from a 4-column Windows Calculator."""
    controls = [
        control("c0", "Open Navigation", [8, 0, 32, 28]),
        control("c1", "Minimize", [224, 0, 28, 28]),
        control("c2", "Maximize", [254, 0, 28, 28]),
        control("c3", "Close", [284, 0, 28, 28]),
        control(
            "c4",
            "Standard Calculator mode",
            [12, 36, 280, 20],
            control_type="Text",
        ),
        control(
            "c5",
            "Display is 0",
            [12, 64, 280, 56],
            control_type="Text",
        ),
    ]
    memory_names = [
        "Memory recall",
        "Memory add",
        "Memory store",
        "Memory subtract",
        "Clear all memory",
    ]
    for index, name in enumerate(memory_names):
        controls.append(
            control(f"m{index}", name, [12 + index * 56, 128, 50, 32])
        )

    rows = [
        ["Percent", "Clear entry", "Clear", "Backspace"],
        ["Reciprocal", "Square", "Square root", "Divide by"],
        ["Seven", "Eight", "Nine", "Multiply by"],
        ["Four", "Five", "Six", "Minus"],
        ["One", "Two", "Three", "Plus"],
        ["Positive negative", "Zero", "Decimal separator", "Equals"],
    ]
    number = 0
    for row_index, names in enumerate(rows):
        y = 180 + row_index * 50
        for column, name in enumerate(names):
            number += 1
            controls.append(
                control(
                    f"b{number}",
                    name,
                    [12 + column * 70, y, 66, 44],
                )
            )
    return controls


# A. Truth of displayed text -------------------------------------------------


def test_model_cannot_reword_text_label(monkeypatch):
    snap = snapshot(
        [
            control("c1", "Seven", [0, 0, 40, 40]),
            control(
                "c2",
                "Result: 15",
                [0, 50, 200, 30],
                control_type="Text",
            ),
        ]
    )
    model_screen = screen_with(
        "s1",
        [
            {"control": "c1", "label": "7", "emphasis": "normal"},
            {"control": "c2", "label": "Result: 0", "emphasis": "normal"},
        ],
    )
    monkeypatch.setattr(writer, "ai_screen", lambda _snap: model_screen)

    screen = writer.write_screen(snap)

    labels = {
        item["control"]: item["label"]
        for section in screen["sections"]
        for item in section["items"]
    }
    assert labels["c2"] == "Result: 15"


def test_cached_layout_updates_text_to_current_snapshot(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap1 = snapshot(
        [
            control("c1", "Seven", [0, 0, 40, 40]),
            control(
                "c2",
                "Result: 0",
                [0, 50, 200, 30],
                control_type="Text",
            ),
        ],
        snapshot_id="s1",
    )
    snap2 = snapshot(
        [
            control("d1", "Seven", [0, 0, 40, 40]),
            control(
                "d2",
                "Result: 15",
                [0, 50, 200, 30],
                control_type="Text",
            ),
        ],
        snapshot_id="s2",
    )
    opener = FakeOpener(
        [
            api_reply(
                screen_with(
                    "s1",
                    [
                        {"control": "c1", "label": "7", "emphasis": "normal"},
                        {"control": "c2", "label": "Result: 0", "emphasis": "normal"},
                    ],
                )
            )
        ]
    )
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    first = writer.write_screen(snap1)
    assert first["source"] == "ai"
    second = writer.write_screen(snap2)

    assert opener.calls == 1
    assert second["source"] == "ai"
    assert second.get("cached") is True
    labels = {
        item["control"]: item["label"]
        for section in second["sections"]
        for item in section["items"]
    }
    assert labels["d2"] == "Result: 15"
    assert check_screen(snap2, second) == {"ok": True, "errors": [], "missing": []}


def test_cached_layout_fixes_reworded_text_label(monkeypatch):
    monkeypatch.setenv("FIREWORKS_API_KEY", KEY)
    snap1 = snapshot(
        [
            control("c1", "Seven", [0, 0, 40, 40]),
            control(
                "c2",
                "Result: 0",
                [0, 50, 200, 30],
                control_type="Text",
            ),
        ],
        snapshot_id="s1",
    )
    snap2 = snapshot(
        [
            control("d1", "Seven", [0, 0, 40, 40]),
            control(
                "d2",
                "Result: 15",
                [0, 50, 200, 30],
                control_type="Text",
            ),
        ],
        snapshot_id="s2",
    )
    opener = FakeOpener(
        [
            api_reply(
                screen_with(
                    "s1",
                    [
                        {"control": "c1", "label": "7", "emphasis": "normal"},
                        {"control": "c2", "label": "Total: 0", "emphasis": "normal"},
                    ],
                )
            )
        ]
    )
    monkeypatch.setattr(urllib.request, "urlopen", opener)

    writer.write_screen(snap1)
    second = writer.write_screen(snap2)

    assert opener.calls == 1
    labels = {
        item["control"]: item["label"]
        for section in second["sections"]
        for item in section["items"]
    }
    assert labels["d2"] == "Result: 15"


# B. Built-in layout from real positions -------------------------------------


def test_fallback_uses_calculator_rects_for_grid_and_number_pad_order():
    snap = snapshot(calculator_controls())
    screen = fallback_screen(snap)
    checked = check_screen(snap, screen)

    assert checked == {"ok": True, "errors": [], "missing": []}
    sections = screen["sections"]
    headings = [section["heading"] for section in sections]
    assert headings == ["", "", "", "", "", "Window"]

    # Text above the controls stays above them.
    flat = [
        (item["control"], item["label"])
        for section in sections
        for item in section["items"]
    ]
    flat_ids = [control_id for control_id, _ in flat]
    assert flat_ids.index("c5") < flat_ids.index("b9")  # Display above Seven
    assert flat_ids.index("c4") < flat_ids.index("b9")

    # The four-column calculator rows form one grid section in row order.
    four_column = [
        section
        for section in sections
        if section["layout"] == "grid" and section["columns"] == 4
    ]
    assert len(four_column) == 1
    grid_items = four_column[0]["items"]
    assert len(grid_items) == 24
    by_id = {c["id"]: c for c in snap["controls"]}
    grid_rows = [
        [by_id[item["control"]]["name"] for item in grid_items[start : start + 4]]
        for start in range(0, 24, 4)
    ]
    assert grid_rows == [
        ["Percent", "Clear entry", "Clear", "Backspace"],
        ["Reciprocal", "Square", "Square root", "Divide by"],
        ["Seven", "Eight", "Nine", "Multiply by"],
        ["Four", "Five", "Six", "Minus"],
        ["One", "Two", "Three", "Plus"],
        ["Positive negative", "Zero", "Decimal separator", "Equals"],
    ]
    assert grid_rows[2][:3] == ["Seven", "Eight", "Nine"]
    assert grid_rows[3][:3] == ["Four", "Five", "Six"]
    assert grid_rows[4][:3] == ["One", "Two", "Three"]

    # The 5-column memory row is its own grid section.
    five_column = [
        section
        for section in sections
        if section["layout"] == "grid" and section["columns"] == 5
    ]
    assert len(five_column) == 1

    # Caption buttons are in the last section "Window", left to right.
    last = sections[-1]
    assert last["heading"] == "Window"
    assert [by_id[item["control"]]["name"] for item in last["items"]] == [
        "Minimize",
        "Maximize",
        "Close",
    ]


def test_ai_writer_prompt_and_enforcement_put_captions_in_window_section(monkeypatch):
    assert "Minimize" in writer.SYSTEM_PROMPT
    assert "Maximize" in writer.SYSTEM_PROMPT
    assert "Restore" in writer.SYSTEM_PROMPT
    assert "Close" in writer.SYSTEM_PROMPT
    assert 'heading "Window"' in writer.SYSTEM_PROMPT

    snap = snapshot(
        [
            control("c1", "Minimize", [224, 0, 28, 28]),
            control("c2", "Maximize", [254, 0, 28, 28]),
            control("c3", "Close", [284, 0, 28, 28]),
            control("c4", "Seven", [12, 180, 66, 44]),
        ]
    )
    model_screen = screen_with(
        "s1",
        [
            {"control": "c3", "label": "Close", "emphasis": "danger"},
            {"control": "c4", "label": "7", "emphasis": "normal"},
            {"control": "c1", "label": "Minimize", "emphasis": "normal"},
        ],
    )
    monkeypatch.setattr(writer, "ai_screen", lambda _snap: model_screen)

    screen = writer.write_screen(snap)

    assert screen["source"] == "ai"
    assert screen["sections"][-1]["heading"] == "Window"
    assert [item["control"] for item in screen["sections"][-1]["items"]] == [
        "c1",
        "c2",
        "c3",
    ]
    assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}


# C. Labels ------------------------------------------------------------------


def test_short_labels_apply_only_with_at_least_eight_names():
    seven_names = [
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
        "Square",
    ]
    controls = [
        control(f"c{i}", name, [0, i * 50, 60, 40])
        for i, name in enumerate(seven_names)
    ]
    screen = fallback_screen(snapshot(controls))
    labels = {
        item["label"]
        for section in screen["sections"]
        for item in section["items"]
    }
    assert "Square" in labels
    assert "x\u00b2" not in labels

    eight_names = seven_names + ["Zero"]
    controls = [
        control(f"c{i}", name, [0, i * 50, 60, 40])
        for i, name in enumerate(eight_names)
    ]
    screen = fallback_screen(snapshot(controls))
    by_id = {
        item["control"]: item["label"]
        for section in screen["sections"]
        for item in section["items"]
    }
    assert by_id["c6"] == "x\u00b2"
    assert by_id["c7"] == "0"


def test_calculator_labels_use_short_signs_and_confirmation_real_names():
    snap = snapshot(calculator_controls())
    screen = fallback_screen(snap)
    by_name = {
        item["label"]
        for section in screen["sections"]
        for item in section["items"]
    }
    for sign in [
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
        "+", "\u2212", "\u00d7", "\u00f7", "=", ".", "%",
        "\u00b1", "\u221a", "x\u00b2", "1/x", "\u232b",
    ]:
        assert sign in by_name

    # Exact, case-insensitive names only.
    assert labels_module.short_label("pLuS") == "+"
    assert labels_module.short_label("Multiply by") == "\u00d7"
    assert labels_module.short_label("Square root of") is None
    assert labels_module.short_label("Square") == "x\u00b2"

    # Confirmation rules still use the real name from the snapshot.
    controls = [
        control("x1", "Clear all history", [0, 0, 60, 40]),
        control("x2", "Multiply by", [0, 50, 60, 40]),
    ]
    assert needs_confirmation(controls[0]) is True
    assert needs_confirmation(controls[1]) is False
    result = fallback_screen(snapshot(controls))
    items = {
        item["control"]: item
        for section in result["sections"]
        for item in section["items"]
    }
    assert items["x1"]["emphasis"] == "danger"
    assert items["x2"]["emphasis"] == "normal"
    assert items["x2"]["label"] == "Multiply by"  # fewer than 8 known names


# D. Page rules --------------------------------------------------------------


def test_page_has_004_layout_css_and_plain_confirmation():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere" not in html
    assert "hyphens: manual" in html
    assert "overflow-wrap: normal" in html
    assert "data-columns" in html
    assert "fitGrids" in html
    assert "display-bar" in html
    assert "text-align: right" in html
    assert "position: sticky" not in html
    assert "background: #ffffff" in html
    assert "color: #b3261e" in html
    assert "border-color: #b3261e" in html
    assert "background: var(--primary)" in html
    assert '"Press " + name + "?"' in html
    assert "Press it" in html
    assert "Arranged by AI in " in html
    assert "Standard layout" in html
    assert 'el("details"' in html
    assert 'aria-label' in html
    assert "/api/status" in html
    start = html.index("async function start()")
    assert "/api/status" in html[start:]
    assert "/api/windows" not in html[start:]
