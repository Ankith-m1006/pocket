import json
from pathlib import Path

import pocket.server as server_module
from pocket import check_screen, write_screen


FIXTURES = Path(__file__).resolve().parent / "fixtures"
CALCULATOR = json.loads((FIXTURES / "calculator.json").read_text(encoding="utf-8"))
CHARMAP = json.loads((FIXTURES / "charmap.json").read_text(encoding="utf-8"))
NOTEPAD = json.loads((FIXTURES / "notepad.json").read_text(encoding="utf-8"))
PAGE = (
    Path(__file__).resolve().parent.parent
    / "pocket"
    / "static"
    / "index.html"
).read_text(encoding="utf-8")


def flat_ids(screen):
    return [
        item["control"]
        for section in screen["sections"]
        for item in section["items"]
    ]


def section_of(screen, control_id):
    return next(
        section
        for section in screen["sections"]
        if any(item["control"] == control_id for item in section["items"])
    )


def test_check_screen_defaults_missing_role_to_body_and_rejects_unknown_role():
    snap = NOTEPAD[0]
    screen = write_screen(snap)
    screen = dict(screen)
    screen["sections"] = [dict(section) for section in screen["sections"]]
    screen["sections"][0].pop("role", None)
    assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}
    screen["sections"][0]["role"] = "spaceship"
    result = check_screen(snap, screen)
    assert result["ok"] is False
    assert "unknown role 'spaceship' in section 1" in result["errors"]


def test_notepad_roles_and_top_to_bottom_order():
    snap = NOTEPAD[0]
    screen = write_screen(snap)
    assert [section["role"] for section in screen["sections"]] == [
        "titlebar",
        "tabs",
        "toolbar",
        "document",
        "status",
    ]
    ids = flat_ids(screen)
    assert ids.index("c52") < ids.index("c27") < ids.index("c42") < ids.index("c1") < ids.index("c43")
    document = section_of(screen, "c1")
    assert document["role"] == "document"
    status = section_of(screen, "c43")
    assert status["role"] == "status"
    assert {item["control"] for item in status["items"]} == {
        "c43", "c44", "c45", "c46", "c47", "c48"
    }


def test_tabs_include_tab_items_and_buttons_on_the_same_row():
    screen = write_screen(NOTEPAD[0])
    tabs = next(section for section in screen["sections"] if section["role"] == "tabs")
    ids = [item["control"] for item in tabs["items"]]
    assert ids[:12] == [f"c{i}" for i in range(2, 26, 2)]
    assert ids[-2:] == ["c26", "c27"]
    assert tabs["layout"] == "row"


def test_toolbar_is_one_flat_left_to_right_strip():
    screen = write_screen(NOTEPAD[0])
    toolbar = next(
        section for section in screen["sections"] if section["role"] == "toolbar"
    )
    assert toolbar["layout"] == "row"
    assert [item["control"] for item in toolbar["items"]] == [
        f"c{i}" for i in range(28, 43)
    ]
    labels = {item["control"]: item["label"] for item in toolbar["items"]}
    assert labels["c33"] == "Bold"
    assert labels["c34"] == "Italic"
    assert labels["c35"] == "Strikethrough"


def test_calculator_roles_side_keypad_and_flat_memory_row():
    snap = CALCULATOR[0]
    screen = write_screen(snap)
    roles = [section["role"] for section in screen["sections"]]
    assert roles[0] == "titlebar"
    assert roles.count("keypad") == 1
    assert roles[-1] == "side"
    side = screen["sections"][-1]
    assert {item["control"] for item in side["items"]} == {"c36", "c38"}
    keypad = next(
        section for section in screen["sections"] if section["role"] == "keypad"
    )
    assert keypad["layout"] == "grid"
    assert keypad["columns"] == 4
    assert len(keypad["items"]) == 24
    memory = section_of(screen, "c7")
    assert memory["role"] == "body"
    assert memory["layout"] == "row"
    assert [item["label"] for item in memory["items"]] == [
        "MC", "MR", "M+", "M\u2212", "MS"
    ]


def test_charmap_label_edit_and_buttons_share_one_body_row():
    screen = write_screen(CHARMAP[0])
    section = section_of(screen, "c2")
    assert section["role"] == "body"
    assert section["layout"] == "row"
    ids = [item["control"] for item in section["items"]]
    assert ids == ["c1", "c2", "c3", "c4"]
    font = section_of(screen, "c9")
    assert font["role"] == "body"
    assert font["layout"] == "row"
    assert [item["control"] for item in font["items"][:2]] == ["c8", "c9"]


def test_open_menu_choices_section_has_choices_role():
    idle, opened = NOTEPAD
    expanded = next(c for c in idle["controls"] if c["name"] == "File")
    screen = write_screen(opened, previous_snapshot=idle, expanded_control=expanded)
    assert screen["sections"][0]["role"] == "titlebar"
    assert screen["sections"][1]["role"] == "choices"
    assert screen["sections"][1]["heading"] == "Choices"


def test_windows_theme_reads_light_dark_and_abgr_accent(monkeypatch):
    values = {
        "AppsUseLightTheme": 0,
        "AccentColor": 0x00FF7A00,  # ABGR: R=00, G=7a, B=ff
    }

    def fake_registry(root, path, name):
        return values.get(name)

    monkeypatch.setattr(server_module, "_registry_value", fake_registry)
    assert server_module.windows_theme() == {"dark": True, "accent": "#007aff"}
    values["AppsUseLightTheme"] = 1
    assert server_module.windows_theme() == {"dark": False, "accent": "#007aff"}
    monkeypatch.setattr(server_module, "_registry_value", lambda *args: None)
    assert server_module.windows_theme() == {"dark": False, "accent": "#0067c0"}


def test_page_has_fluent_roles_theme_and_touch_rules():
    assert 'node.setAttribute("data-role", role);' in PAGE
    assert '"Segoe UI Variable", "Segoe UI", system-ui' in PAGE
    assert "--win: #202020" in PAGE
    assert "--control: #323232" in PAGE
    assert "--digit: #3b3b3b" in PAGE
    assert "--win: #f3f3f3" in PAGE
    assert "--control: #fbfbfb" in PAGE
    assert "--digit: #ffffff" in PAGE
    assert "border-radius: 4px" in PAGE
    assert "border-radius: 8px" in PAGE
    assert "contrastText" in PAGE
    assert "min-height: 44px" in PAGE
    assert "min-height: 52px" in PAGE
    assert "gap: 2px" in PAGE
    assert "overflow-x: hidden" in PAGE
    assert "overflow-x: auto" in PAGE


def test_page_draws_one_window_with_titlebar_tabs_toolbar_and_calculator():
    assert "‹ Windows" in PAGE
    assert "↻ Refresh" in PAGE
    assert "CAPTION_ICONS" in PAGE
    assert "─" in PAGE and "▢" in PAGE and "❐" in PAGE and "✕" in PAGE and "⋮" in PAGE
    assert "scrollIntoView" in PAGE
    assert 'el("button", "tab"' in PAGE
    assert '"×"' in PAGE and '"+"' in PAGE
    assert "styled-bold" in PAGE and "styled-italic" in PAGE and "styled-strike" in PAGE
    assert "height: 45vh" in PAGE
    assert 'el("button", "accent", "Set text")' in PAGE
    assert "status-line" in PAGE
    assert 'el("details", "side")' in PAGE
    assert 'el("summary", "", "More")' in PAGE
    assert 'displayWithoutWords' in PAGE
    assert 'expressionWithoutWords' in PAGE
    assert 'setAttribute("aria-label", control.name' in PAGE
