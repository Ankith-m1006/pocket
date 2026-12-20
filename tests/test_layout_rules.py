import http.client
import json
import threading
from pathlib import Path

from pocket import check_screen, fallback_screen
from pocket.checker import FULL_WIDTH_TYPES
from pocket.reader import ReaderError
from pocket.server import build_server
from pocket.writer import write_screen


FIXTURES = Path(__file__).resolve().parent / "fixtures"
CALCULATOR = json.loads(
    (FIXTURES / "calculator.json").read_text(encoding="utf-8")
)
CHARMAP = json.loads((FIXTURES / "charmap.json").read_text(encoding="utf-8"))
NOTEPAD = json.loads((FIXTURES / "notepad.json").read_text(encoding="utf-8"))
PAGE = (
    Path(__file__).resolve().parent.parent
    / "pocket"
    / "static"
    / "index.html"
).read_text(encoding="utf-8")


def by_id(snapshot):
    return {control["id"]: control for control in snapshot["controls"]}


def flat_items(screen):
    return [
        item for section in screen["sections"] for item in section["items"]
    ]


def section_of(screen, control_id):
    for section in screen["sections"]:
        if any(item["control"] == control_id for item in section["items"]):
            return section
    return None


# 1. Calculator --------------------------------------------------------------


def test_calculator_memory_buttons_are_short_and_in_one_row_of_five():
    snap = CALCULATOR[0]
    screen = write_screen(snap)
    assert check_screen(snap, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }
    controls = by_id(snap)
    memory_sections = [
        section
        for section in screen["sections"]
        if any(
            controls[item["control"]]["name"]
            in {
                "Clear all memory",
                "Memory recall",
                "Memory add",
                "Memory subtract",
                "Memory store",
            }
            for item in section["items"]
        )
    ]
    assert len(memory_sections) == 1
    memory = memory_sections[0]
    assert memory["layout"] == "row" and memory["columns"] == 5
    assert [item["label"] for item in memory["items"]] == [
        "MC",
        "MR",
        "M+",
        "M\u2212",
        "MS",
    ]
    assert len(memory["items"]) == 5
    # All five sit on the same visual row in the real window.
    ys = {controls[item["control"]]["rect"][1] for item in memory["items"]}
    assert len(ys) == 1


# 2. Documents, Edits, ComboBoxes -------------------------------------------


def test_documents_edits_and_comboboxes_are_never_in_a_grid_cell():
    for snap in (
        CALCULATOR[0],
        CHARMAP[0],
        CHARMAP[1],
        NOTEPAD[0],
        NOTEPAD[1],
    ):
        screen = write_screen(snap)
        assert check_screen(snap, screen)["ok"] is True
        controls = by_id(snap)
        for section in screen["sections"]:
            if section["layout"] != "grid":
                continue
            for item in section["items"]:
                assert controls[item["control"]]["type"] not in FULL_WIDTH_TYPES
        for item in flat_items(screen):
            control = controls[item["control"]]
            if control["type"] in FULL_WIDTH_TYPES:
                section = section_of(screen, item["control"])
                assert section["layout"] != "grid"


def test_notepad_document_and_tabs_layout():
    snap = NOTEPAD[0]
    screen = write_screen(snap)
    assert check_screen(snap, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }
    controls = by_id(snap)
    ids = [item["control"] for item in flat_items(screen)]

    document = next(
        control for control in snap["controls"] if control["type"] == "Document"
    )
    document_index = ids.index(document["id"])
    assert document_index >= 0
    document_section = section_of(screen, document["id"])
    assert document_section["layout"] == "list"
    assert document_section["columns"] == 1

    # Child Text controls already said by their TabItem are dropped.
    for control in snap["controls"]:
        if control["type"] == "Text" and control.get("parent") in {
            c["id"] for c in snap["controls"] if c["type"] == "TabItem"
        }:
            assert control["id"] not in ids

    tabs = [section for section in screen["sections"] if section["role"] == "tabs"]
    assert len(tabs) == 1
    tab_ids = [item["control"] for item in tabs[0]["items"]]
    expected_tabs = [
        control["id"]
        for control in sorted(
            (
                c
                for c in snap["controls"]
                if c["type"] == "TabItem"
                or c["name"] in {"Close Tab", "Add New Tab"}
            ),
            key=lambda c: (c["rect"][0], c["rect"][1]),
        )
    ]
    assert tab_ids == expected_tabs
    assert len(tab_ids) == 14
    assert screen["sections"].index(tabs[0]) < screen["sections"].index(
        document_section
    )

    # Shortcut hints are gone from labels.
    labels = {item["control"]: item["label"] for item in flat_items(screen)}
    by_name = {control["name"]: control["id"] for control in snap["controls"]}
    assert labels[by_name["Bold (Ctrl+B)"]] == "Bold"
    assert labels[by_name["Italic (Ctrl+I)"]] == "Italic"
    assert labels[by_name["Strikethrough (Ctrl+Shift+X)"]] == "Strikethrough"
    assert labels[by_name["Link (Ctrl+K)"]] == "Link"
    assert labels[by_name["Clear formatting (Ctrl+Space)"]] == "Clear formatting"


def test_captions_are_short_and_system_menu_goes_in_window():
    for snap in (CHARMAP[0], NOTEPAD[0]):
        screen = write_screen(snap)
        assert check_screen(snap, screen)["ok"] is True
        controls = by_id(snap)
        window = screen["sections"][0]
        assert window["role"] == "titlebar"
        names = [controls[item["control"]]["name"] for item in window["items"]]
        labels = [item["label"] for item in window["items"]]
        assert "System" in names
        assert set(labels) == {"System", "Minimize", "Maximize", "Close"}
        assert all(len(label) <= 8 for label in labels if label != "System")


def test_text_children_are_dropped_only_when_parent_already_has_the_words():
    controls = [
        {
            "id": "p1",
            "type": "MenuItem",
            "name": "New tab",
            "enabled": True,
            "rect": [0, 0, 100, 30],
            "actions": ["press"],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": "t1",
            "type": "Text",
            "name": "New tab",
            "enabled": True,
            "rect": [5, 5, 80, 20],
            "actions": [],
            "value": None,
            "parent": "p1",
            "sensitive": False,
        },
        {
            "id": "p2",
            "type": "TabItem",
            "name": "notes 1.txt. Unmodified.",
            "enabled": True,
            "rect": [0, 40, 100, 30],
            "actions": ["select"],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": "t2",
            "type": "Text",
            "name": "notes 1.txt",
            "enabled": True,
            "rect": [5, 45, 80, 20],
            "actions": [],
            "value": None,
            "parent": "p2",
            "sensitive": False,
        },
        {
            "id": "p3",
            "type": "Button",
            "name": "Bold",
            "enabled": True,
            "rect": [0, 80, 100, 30],
            "actions": ["toggle"],
            "value": None,
            "parent": None,
            "sensitive": False,
        },
        {
            "id": "t3",
            "type": "Text",
            "name": "Different words",
            "enabled": True,
            "rect": [5, 85, 80, 20],
            "actions": [],
            "value": None,
            "parent": "p3",
            "sensitive": False,
        },
    ]
    snap = {
        "snapshot_id": "s1",
        "window": {"title": "Test", "process": "test.exe"},
        "controls": controls,
        "truncated": False,
        "read_ms": 1,
    }
    screen = fallback_screen(snap)
    ids = {item["control"] for item in flat_items(screen)}
    assert "t1" not in ids
    assert "t2" not in ids
    assert "t3" in ids
    assert "p1" in ids and "p2" in ids and "p3" in ids


# 3. Open menus and lists ----------------------------------------------------


def test_charmap_expand_puts_new_fonts_in_choices_with_close_menu():
    idle, opened = CHARMAP[0], CHARMAP[1]
    expanded = next(c for c in idle["controls"] if c["id"] == "c9")
    screen = write_screen(
        opened, previous_snapshot=idle, expanded_control=expanded
    )
    assert check_screen(opened, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }
    assert screen["sections"][0]["role"] == "titlebar"
    first = screen["sections"][1]
    assert first["heading"] == "Choices"
    assert first["layout"] == "list"
    assert first["columns"] == 1

    controls = by_id(opened)
    labels = [item["label"] for item in first["items"]]
    assert "Arial" in labels
    assert "Bahnschrift" in labels
    assert "Bookshelf Symbol 7" in labels
    assert len(labels) == 31  # 30 fonts plus Close menu

    close_items = [
        item for item in first["items"] if item.get("action") == "collapse"
    ]
    assert len(close_items) == 1
    close_item = close_items[0]
    assert close_item["label"] == "Close menu"
    assert controls[close_item["control"]]["type"] == "ComboBox"
    assert controls[close_item["control"]]["name"] == "Font :"
    assert controls[close_item["control"]]["rect"] == expanded["rect"]

    all_items = flat_items(screen)
    ids = [item["control"] for item in all_items]
    assert len(ids) == len(set(ids))
    assert ids.count(close_item["control"]) == 1
    new_font_ids = {
        control["id"]
        for control in opened["controls"]
        if control["type"] == "ListItem"
    }
    assert new_font_ids <= set(ids)
    assert all(
        item["control"] in new_font_ids or item.get("action") == "collapse"
        for item in first["items"]
    )


def test_notepad_expand_puts_file_menu_items_in_choices_with_close_menu():
    idle, opened = NOTEPAD[0], NOTEPAD[1]
    expanded = next(c for c in idle["controls"] if c["id"] == "c28")
    screen = write_screen(
        opened, previous_snapshot=idle, expanded_control=expanded
    )
    assert check_screen(opened, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }
    assert screen["sections"][0]["role"] == "titlebar"
    first = screen["sections"][1]
    assert first["heading"] == "Choices"
    assert first["layout"] == "list"
    assert first["columns"] == 1
    labels = [item["label"] for item in first["items"]]
    for label in (
        "New tab",
        "New window",
        "New Markdown tab",
        "Open",
        "Recent",
        "Save",
        "Save as",
        "Save all",
        "Page setup",
        "Print",
        "Close tab",
        "Close window",
        "Exit",
        "Close menu",
    ):
        assert label in labels
    assert len(first["items"]) == 14

    controls = by_id(opened)
    close_items = [
        item for item in first["items"] if item.get("action") == "collapse"
    ]
    assert len(close_items) == 1
    close_item = close_items[0]
    assert close_item["label"] == "Close menu"
    assert controls[close_item["control"]]["type"] == "MenuItem"
    assert controls[close_item["control"]]["name"] == "File"
    assert controls[close_item["control"]]["rect"] == expanded["rect"]

    # Text children of the File menu items are not repeated on the page.
    ids = [item["control"] for item in flat_items(screen)]
    assert len(ids) == len(set(ids))
    for control in opened["controls"]:
        if control["type"] == "Text" and control.get("parent") in {
            c["id"]
            for c in opened["controls"]
            if c["type"] == "MenuItem"
        }:
            assert control["id"] not in ids


def test_no_choices_when_there_are_no_new_menu_or_list_items():
    idle = CHARMAP[0]
    screen = write_screen(idle)
    assert all(section["heading"] != "Choices" for section in screen["sections"])

    opened = CHARMAP[1]
    expanded = next(c for c in opened["controls"] if c["id"] == "c9")
    screen = write_screen(
        opened, previous_snapshot=opened, expanded_control=expanded
    )
    assert all(section["heading"] != "Choices" for section in screen["sections"])


class FixtureSession:
    def __init__(self, handle, snapshot_id):
        self.handle = handle
        self.snapshot_id = snapshot_id
        self.calls = []

    def act(self, snapshot_id, control_id, action, value=None):
        if snapshot_id != self.snapshot_id:
            raise ReaderError("old snapshot id")
        self.calls.append((snapshot_id, control_id, action, value))


class FixtureBackend:
    def __init__(self, snapshots):
        self.snapshots = list(snapshots)
        self.index = 0
        self.sessions = {}

    def list_windows(self):
        return [{"handle": 101, "title": "Fixture", "process": "fixture.exe"}]

    def read_window(self, handle):
        snap = self.snapshots[min(self.index, len(self.snapshots) - 1)]
        self.index += 1
        self.sessions[snap["snapshot_id"]] = FixtureSession(
            handle, snap["snapshot_id"]
        )
        return snap

    def session_for(self, snapshot_id):
        return self.sessions.get(snapshot_id)


def _request(port, method, path, body=None, cookie=None):
    headers = {"Host": f"127.0.0.1:{port}"}
    if method == "POST":
        headers["Origin"] = f"http://127.0.0.1:{port}"
        headers["Content-Type"] = "application/json"
    if cookie:
        headers["Cookie"] = cookie
    data = json.dumps(body).encode("utf-8") if body is not None else None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        response_headers = {
            name.lower(): value for name, value in response.getheaders()
        }
        status = response.status
    finally:
        conn.close()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = raw
    return status, response_headers, payload


def test_server_expand_then_collapse_flow_uses_choices():
    backend = FixtureBackend([CHARMAP[0], CHARMAP[1], CHARMAP[0]])
    httpd = build_server(
        port=0, lan=False, backend=backend, pairing_code="123456"
    )
    serving = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    serving.start()
    port = httpd.server_address[1]
    try:
        status, headers, payload = _request(
            port, "POST", "/api/pair", {"code": "123456"}
        )
        assert status == 200
        cookie = headers["set-cookie"].split(";", 1)[0]

        status, _, payload = _request(
            port, "GET", "/api/screen?handle=101", cookie=cookie
        )
        assert status == 200
        idle_id = payload["snapshot"]["snapshot_id"]
        assert all(
            section["heading"] != "Choices"
            for section in payload["screen"]["sections"]
        )

        status, _, payload = _request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": idle_id,
                "control": "c9",
                "action": "expand",
                "confirmed": False,
            },
            cookie=cookie,
        )
        assert status == 200
        screen = payload["screen"]
        assert screen["sections"][0]["role"] == "titlebar"
        assert screen["sections"][1]["heading"] == "Choices"
        close_items = [
            item
            for item in screen["sections"][1]["items"]
            if item.get("action") == "collapse"
        ]
        assert len(close_items) == 1
        close_id = close_items[0]["control"]
        open_id = payload["snapshot"]["snapshot_id"]

        status, _, payload = _request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": open_id,
                "control": close_id,
                "action": "collapse",
                "confirmed": False,
            },
            cookie=cookie,
        )
        assert status == 200
        assert all(
            section["heading"] != "Choices"
            for section in payload["screen"]["sections"]
        )
        assert payload["snapshot"]["snapshot_id"] == CHARMAP[0]["snapshot_id"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        serving.join(timeout=2)


# 4. Page rules --------------------------------------------------------------


def test_page_renders_multiline_documents_full_width_and_values_in_full():
    assert "textarea" in PAGE
    assert "45vh" in PAGE
    assert "Set text" in PAGE
    assert "normalizeBreaks" in PAGE
    assert ".replace(/\\r\\n/g" in PAGE
    assert ".replace(/\\r/g" in PAGE
    assert "white-space: pre-wrap" in PAGE
    assert "document-wrap" in PAGE
    assert "document-text" in PAGE
    # Control values are shown in full, never sliced or shortened.
    assert "String(control.value)" in PAGE
    assert "String(control.value).slice" not in PAGE
    assert "control.value.slice" not in PAGE


def test_page_renders_combobox_as_full_width_expand_button():
    assert 'type === "ComboBox"' in PAGE
    assert "combo-button" in PAGE
    assert "combo-value" in PAGE
    assert "comboAction" in PAGE
    assert 'actions.indexOf("expand") !== -1' in PAGE


def test_page_shows_checked_and_selected_with_aria_pressed_and_mark():
    assert "control.checked" in PAGE
    assert "control.selected" in PAGE
    assert "aria-pressed" in PAGE
    assert "\u2713" in PAGE
    assert "check-mark" in PAGE


def test_page_has_one_button_per_control_and_action_priority():
    assert "primaryAction" in PAGE
    assert 'actions.indexOf("toggle") !== -1' in PAGE
    assert 'actions.indexOf("expand") !== -1' in PAGE
    assert 'actions.indexOf("select") !== -1' in PAGE
    assert 'actions.indexOf("press") !== -1' in PAGE
    # The action priority order is toggle, expand, select, press.
    toggle_at = PAGE.index('if (actions.indexOf("toggle") !== -1) return "toggle";')
    expand_at = PAGE.index('if (actions.indexOf("expand") !== -1) return "expand";')
    select_at = PAGE.index('if (actions.indexOf("select") !== -1) return "select";')
    press_at = PAGE.index('if (actions.indexOf("press") !== -1) return "press";')
    assert toggle_at < expand_at < select_at < press_at
    assert "item-actions" not in PAGE
    assert ' - " + actionName(action)' not in PAGE


def test_page_keeps_typed_text_and_offers_refresh_when_value_changed():
    assert 'res.data.error === "changed"' in PAGE
    assert "showChanged" in PAGE
    assert "It changed on the computer." in PAGE
    assert 'el("button", "", "Refresh")' in PAGE
    changed_at = PAGE.index("showChanged();")
    assert "renderScreen" not in PAGE[changed_at : changed_at + 120]


def test_page_footer_has_no_ai_wording():
    assert "Arranged by Pocket's layout rules, " in PAGE
    assert "controls checked" in PAGE
    assert "Arranged by AI" not in PAGE
    assert "Standard layout" not in PAGE
    assert "Why this layout?" not in PAGE
    assert "Fireworks" not in PAGE
