from pathlib import Path

from pocket import check_screen, fallback_screen, needs_confirmation
from pocket import labels as labels_module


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


# Built-in layout from real positions ----------------------------------------


def test_fallback_uses_calculator_rects_for_grid_and_number_pad_order():
    snap = snapshot(calculator_controls())
    screen = fallback_screen(snap)
    checked = check_screen(snap, screen)

    assert checked == {"ok": True, "errors": [], "missing": []}
    sections = screen["sections"]
    roles = [section["role"] for section in sections]
    assert roles[0] == "titlebar"
    assert "keypad" in roles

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

    # The 5-column memory row is its own flat row with short signs.
    five_column = [
        section
        for section in sections
        if section["layout"] == "row" and section["columns"] == 5
    ]
    assert len(five_column) == 1
    assert [item["label"] for item in five_column[0]["items"]] == [
        "MR",
        "M+",
        "MS",
        "M\u2212",
        "MC",
    ]

    # Caption buttons are in the first titlebar section, left to right.
    last = sections[0]
    assert last["role"] == "titlebar"
    assert [by_id[item["control"]]["name"] for item in last["items"]] == [
        "Minimize",
        "Maximize",
        "Close",
    ]
    assert [item["label"] for item in last["items"]] == [
        "Minimize",
        "Maximize",
        "Close",
    ]


# Labels ---------------------------------------------------------------------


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
        "MC", "MR", "M+", "M\u2212", "MS",
    ]:
        assert sign in by_name

    # Exact, case-insensitive names only.
    assert labels_module.short_label("pLuS") == "+"
    assert labels_module.short_label("Multiply by") == "\u00d7"
    assert labels_module.short_label("Square root of") is None
    assert labels_module.short_label("Square") == "x\u00b2"
    assert labels_module.short_label("Memory subtract") == "M\u2212"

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


def test_shortcut_hints_are_dropped_from_labels():
    controls = [
        control("c1", "Bold (Ctrl+B)", [0, 0, 40, 40], actions=["toggle"]),
        control("c2", "Italic (Ctrl+I)", [0, 50, 40, 40], actions=["toggle"]),
        control(
            "c3",
            "Strikethrough (Ctrl+Shift+X)",
            [0, 100, 40, 40],
            actions=["toggle"],
        ),
        control("c4", "Link (Ctrl+K)", [0, 150, 40, 40], actions=["toggle"]),
        control(
            "c5",
            "Clear formatting (Ctrl+Space)",
            [0, 200, 40, 40],
            actions=["toggle"],
        ),
        control("c6", "Bold", [0, 250, 40, 40], actions=["toggle"]),
    ]
    screen = fallback_screen(snapshot(controls))
    labels = {
        item["control"]: item["label"]
        for section in screen["sections"]
        for item in section["items"]
    }
    assert labels["c1"] == "Bold"
    assert labels["c2"] == "Italic"
    assert labels["c3"] == "Strikethrough"
    assert labels["c4"] == "Link"
    assert labels["c5"] == "Clear formatting"
    assert labels["c6"] == "Bold"


# Page rules -----------------------------------------------------------------


def test_page_has_plain_layout_footer_and_confirmation():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere" not in html
    assert "overflow-wrap: normal" in html
    assert "fitGrids" in html
    assert "display" in html
    assert "text-align: right" in html
    assert "position: sticky" not in html
    assert '"Segoe UI Variable", "Segoe UI", system-ui' in html
    assert "--win: #f3f3f3" in html
    assert "--control: #fbfbfb" in html
    assert "--digit: #ffffff" in html
    assert "html[data-theme=\"dark\"]" in html
    assert "--accent: #0067c0" in html
    assert "background: var(--accent)" in html
    assert '"Press " + name + "?"' in html
    assert "Press it" in html
    assert "Arranged by Pocket's layout rules, " in html
    assert "controls checked" in html
    assert "Arranged by AI" not in html
    assert "Standard layout" not in html
    assert "Why this layout?" not in html
    assert "aria-label" in html
    assert "/api/status" in html
    start = html.index("async function start()")
    assert "/api/status" in html[start:]
    assert "/api/windows" not in html[start:]
