from pocket import check_screen, fallback_screen, needs_confirmation


def control(**kwargs):
    base = {
        "id": "c1",
        "type": "Button",
        "name": "Seven",
        "enabled": True,
        "rect": [10, 10, 30, 20],
        "actions": ["press"],
        "value": None,
        "parent": None,
        "sensitive": False,
    }
    base.update(kwargs)
    return base


def snapshot(controls, snapshot_id="s1"):
    return {
        "snapshot_id": snapshot_id,
        "window": {"title": "Calculator", "process": "calc"},
        "controls": controls,
        "truncated": False,
        "read_ms": 5,
    }


def item(control_id="c1", label="7", emphasis="normal"):
    return {"control": control_id, "label": label, "emphasis": emphasis}


def section(items, layout="grid", columns=4):
    return {"heading": "Numbers", "layout": layout, "columns": columns, "items": items}


def screen(sections, snapshot_id="s1"):
    return {"snapshot_id": snapshot_id, "title": "Calculator", "sections": sections}


def test_ok_screen():
    snap = snapshot([control()])
    result = check_screen(snap, screen([section([item()])]))
    assert result == {"ok": True, "errors": [], "missing": []}


def test_wrong_snapshot_id():
    result = check_screen(snapshot([control()]), screen([section([item()])], snapshot_id="old"))
    assert result["ok"] is False
    assert "wrong snapshot_id" in result["errors"]


def test_invented_and_duplicate_ids():
    snap = snapshot([control(id="c1"), control(id="c2", name="Eight")])
    result = check_screen(snap, screen([section([item("c99"), item("c1"), item("c1")])]))
    assert "invented id 'c99'" in result["errors"]
    assert "duplicate id 'c1'" in result["errors"]
    assert result["missing"] == ["c2"]


def test_missing_only_lists_usable_enabled_controls():
    snap = snapshot(
        [
            control(id="c1"),
            control(id="c2", enabled=False),
            control(id="c3", actions=[]),
        ]
    )
    result = check_screen(snap, screen([]))
    assert result["missing"] == ["c1"]


def test_unknown_layout_and_emphasis():
    snap = snapshot([control()])
    result = check_screen(snap, screen([section([item(emphasis="loud")], layout="spiral")]))
    assert "unknown layout 'spiral' in section 1" in result["errors"]
    assert "unknown emphasis 'loud'" in result["errors"]


def test_columns_outside_1_to_5():
    snap = snapshot([control()])
    for bad in (0, 6, "4", None):
        result = check_screen(snap, screen([section([item()], columns=bad)]))
        assert any("columns" in error for error in result["errors"])


def test_long_label_and_too_many_items():
    snap = snapshot([control(id=f"c{i}") for i in range(1, 62)])
    items = [item(f"c{i}", label="x" * 41 if i == 1 else str(i)) for i in range(1, 62)]
    result = check_screen(snap, screen([section(items)]))
    assert "more than 60 items in section 1" in result["errors"]
    assert "label over 40 characters for 'c1'" in result["errors"]


def test_fallback_screen_always_passes():
    controls = [
        control(id="c1", type="Button", name="Delete all", rect=[0, 100, 40, 30]),
        control(id="c2", type="Button", name="Very long button name past forty characters", rect=[50, 20, 40, 30]),
        control(id="c3", type="Edit", name="", value="hello", actions=["set_value"], rect=[0, 0, 200, 30]),
        control(id="c4", type="Edit", name="Password", value=None, sensitive=True, actions=["set_value"], rect=[0, 200, 200, 30]),
        control(id="c5", type="Text", name="Read me", actions=[], rect=[0, 300, 200, 30]),
    ]
    snap = snapshot(controls)
    result = fallback_screen(snap)
    checked = check_screen(snap, result)
    assert checked == {"ok": True, "errors": [], "missing": []}

    headings = [s["heading"] for s in result["sections"]]
    assert all(heading == "" for heading in headings)
    items = [item for section in result["sections"] for item in section["items"]]
    assert [item["control"] for item in items] == ["c3", "c2", "c1", "c4", "c5"]
    by_id = {item["control"]: item for item in items}
    assert by_id["c1"]["emphasis"] == "danger"
    assert len(by_id["c2"]["label"]) == 40
    assert by_id["c4"]["label"] == "Password"


def test_fallback_screen_splits_large_sections():
    snap = snapshot([control(id=f"c{i}", name=f"Button {i}") for i in range(1, 125)])
    result = check_screen(snap, fallback_screen(snap))
    assert result == {"ok": True, "errors": [], "missing": []}


def test_screen_with_no_items_is_not_ok():
    snap = snapshot([control()])
    result = check_screen(snap, screen([]))
    assert result["ok"] is False
    assert "screen has no items" in result["errors"]

    result = check_screen(snap, screen([section([])]))
    assert result["ok"] is False
    assert "screen has no items" in result["errors"]


def test_needs_confirmation():
    assert needs_confirmation(control(name="Delete row")) is True
    assert needs_confirmation(control(name="Send email")) is True
    assert needs_confirmation(control(name="Pay now")) is True
    assert needs_confirmation(control(name="Close window")) is True
    assert needs_confirmation(control(name="Sign Out")) is True
    assert needs_confirmation(control(name="Close Calculator")) is True
    assert needs_confirmation(control(name="Delete")) is True
    assert needs_confirmation(control(name="Log out")) is True
    assert needs_confirmation(control(name="Clear history")) is True
    assert needs_confirmation(control(name="Clear all")) is True
    assert needs_confirmation(control(name="Clear all history")) is True
    assert needs_confirmation(control(name="Clear")) is False
    assert needs_confirmation(control(name="Clear entry")) is False
    assert needs_confirmation(control(name="clear entry")) is False
    assert needs_confirmation(control(name="Information")) is False
    assert needs_confirmation(control(name="Display")) is False
    assert needs_confirmation(control(name="Seven")) is False
    assert needs_confirmation(control(name="")) is False
