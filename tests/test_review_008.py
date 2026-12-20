import json
import threading
from pathlib import Path

from pocket import check_screen, write_screen
from pocket.display import pin_display
from pocket.server import build_server


FIXTURES = Path(__file__).resolve().parent / "fixtures"
CHARMAP = json.loads((FIXTURES / "charmap.json").read_text(encoding="utf-8"))
NOTEPAD = json.loads((FIXTURES / "notepad.json").read_text(encoding="utf-8"))


def flat_ids(screen):
    return [item["control"] for section in screen["sections"] for item in section["items"]]


def test_notepad_sections_follow_the_real_window_order():
    snap = NOTEPAD[0]
    screen = write_screen(snap)
    document = next(c for c in snap["controls"] if c["type"] == "Document")
    roles = [section["role"] for section in screen["sections"]]
    assert roles == ["titlebar", "tabs", "toolbar", "document", "status"]
    assert screen["sections"][3]["items"][0]["control"] == document["id"]
    assert flat_ids(screen).count(document["id"]) == 1


def test_long_button_row_is_one_flat_toolbar_section():
    snap = NOTEPAD[0]
    screen = write_screen(snap)
    section = next(
        section
        for section in screen["sections"]
        if any(item["control"] == "c31" for item in section["items"])
    )
    ids = [item["control"] for item in section["items"]]
    assert section["role"] == "toolbar"
    assert section["layout"] == "row"
    assert ids == [f"c{i}" for i in range(28, 43)]


def test_combo_arrow_is_dropped_but_input_label_is_kept():
    snap = CHARMAP[0]
    screen = write_screen(snap)
    ids = set(flat_ids(screen))
    assert "c1" in ids  # Text label beside the Edit
    assert "c10" not in ids  # ComboBox arrow Button
    assert check_screen(snap, screen) == {
        "ok": True,
        "errors": [],
        "missing": [],
    }


def test_close_menu_is_the_first_choice():
    idle, opened = NOTEPAD
    expanded = next(c for c in idle["controls"] if c["name"] == "File")
    screen = write_screen(
        opened, previous_snapshot=idle, expanded_control=expanded
    )
    assert screen["sections"][0]["role"] == "titlebar"
    first = screen["sections"][1]
    assert first["heading"] == "Choices"
    assert first["items"][0]["label"] == "Close menu"
    assert first["items"][0]["action"] == "collapse"


def test_windows_with_documents_never_pin_a_display():
    old, new = NOTEPAD
    changed = dict(new)
    changed["controls"] = [dict(control) for control in new["controls"]]
    changed["controls"][0]["name"] = "Changed text"
    assert pin_display(old, changed, old["controls"][0]) is None


class FixtureSession:
    def __init__(self, handle, snapshot_id):
        self.handle = handle
        self.snapshot_id = snapshot_id
        self.calls = []

    def act(self, snapshot_id, control_id, action, value=None):
        self.calls.append((snapshot_id, control_id, action, value))


class FixtureBackend:
    def __init__(self, snapshots):
        self.snapshots = snapshots
        self.index = 0
        self.sessions = {}

    def list_windows(self):
        return [{"handle": 101, "title": "Fixture", "process": "fixture.exe"}]

    def read_window(self, handle):
        snap = self.snapshots[min(self.index, len(self.snapshots) - 1)]
        self.index += 1
        session = FixtureSession(handle, snap["snapshot_id"])
        self.sessions[snap["snapshot_id"]] = session
        return snap

    def session_for(self, snapshot_id):
        return self.sessions.get(snapshot_id)


def test_server_keeps_choices_on_refresh_and_collapses_after_list_choice():
    idle, opened = CHARMAP
    backend = FixtureBackend([idle, opened, opened, idle])
    server = build_server(port=0, backend=backend, pairing_code="123456")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        app = server.app
        app.try_pair("123456")
        first = app.screen(101)
        idle_id = first["snapshot"]["snapshot_id"]

        _, expanded = app.act(idle_id, "c9", "expand")
        assert expanded["screen"]["sections"][0]["role"] == "titlebar"
        assert expanded["screen"]["sections"][1]["heading"] == "Choices"
        opened_id = expanded["snapshot"]["snapshot_id"]

        refreshed = app.screen(101)
        assert refreshed["screen"]["sections"][1]["heading"] == "Choices"

        _, selected = app.act(opened_id, "c14", "select")
        assert all(
            section["heading"] != "Choices"
            for section in selected["screen"]["sections"]
        )
        calls = backend.sessions[opened_id].calls
        assert calls[-1] == (opened_id, "c9", "collapse", None)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_selecting_a_list_item_collapses_the_combo_box_even_if_ids_shifted():
    from pocket.server import PocketApp

    def control(control_id, kind, name, y, actions):
        return {
            "id": control_id, "type": kind, "name": name, "enabled": True,
            "rect": [0, y, 100, 20], "actions": actions, "value": None,
            "parent": None, "sensitive": False,
        }

    combo_actions = ["expand", "collapse"]
    snaps = [
        [control("c1", "ComboBox", "Font", 0, combo_actions)],
        [
            control("c1", "Text", "New text", 40, []),
            control("c2", "ComboBox", "Font", 0, combo_actions),
            control("c3", "ListItem", "Arial", 60, ["select"]),
        ],
        [control("c1", "ComboBox", "Font", 0, combo_actions)],
    ]
    calls = []

    class Backend:
        reads = 0

        def read_window(self, handle):
            number = self.reads
            self.reads += 1
            return {
                "snapshot_id": f"s{number}", "truncated": False,
                "window": {"title": "Demo", "process": "demo.exe"},
                "controls": snaps[number],
            }

        def session_for(self, snapshot_id):
            class Session:
                handle = 1

                def act(self, _snapshot_id, control_id, action, value=None):
                    calls.append((control_id, action))

            return Session()

    app = PocketApp(backend=Backend(), pairing_code="123456")
    try:
        app.screen(1)
        app.act("s0", "c1", "expand")
        status, payload = app.act("s1", "c3", "select")
    finally:
        app.close()
    assert status == 200
    assert calls == [("c1", "expand"), ("c3", "select"), ("c2", "collapse")]
    assert all(s["heading"] != "Choices" for s in payload["screen"]["sections"])
