import http.client
import json
import threading
from pathlib import Path

from pocket import check_screen, fallback_screen
from pocket import checker, writer
from pocket.display import find_display, match_text_controls, pin_display
from pocket.reader import ReaderError
from pocket.server import build_server


FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "calculator.json"
SNAPSHOTS = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

GRID_LABELS = [
    ["%", "Clear entry", "Clear", "\u232b"],
    ["1/x", "x\u00b2", "\u221a", "\u00f7"],
    ["7", "8", "9", "\u00d7"],
    ["4", "5", "6", "\u2212"],
    ["1", "2", "3", "+"],
    ["\u00b1", "0", ".", "="],
]

MEMORY_NAMES = {
    "Clear all memory",
    "Memory recall",
    "Memory add",
    "Memory subtract",
    "Memory store",
}

CAPTION_NAMES = ["Minimize Calculator", "Restore Calculator", "Close Calculator"]


def by_id(snapshot):
    return {control["id"]: control for control in snapshot["controls"]}


def flat_items(screen):
    return [item for section in screen["sections"] for item in section["items"]]


def control(control_id, name, rect, control_type="Button", enabled=True):
    return {
        "id": control_id,
        "type": control_type,
        "name": name,
        "enabled": enabled,
        "rect": list(rect),
        "actions": ["press"] if control_type == "Button" else [],
        "value": None,
        "parent": None,
        "sensitive": False,
    }


def snapshot(controls):
    return {
        "snapshot_id": "s1",
        "window": {"title": "Test", "process": "test.exe"},
        "controls": controls,
        "truncated": False,
        "read_ms": 1,
    }


# 1. Rows -------------------------------------------------------------------


def test_row_uses_vertical_centres_within_half_the_smaller_height():
    controls = [
        control("a", "A", [0, 0, 40, 100]),
        control("b", "B", [50, 0, 40, 100]),
        # Centre 55: 5 px from A and B, within half of 20 px.
        control("c", "C", [100, 45, 40, 20]),
        # Centre 80: 25 px from C, more than half of 20 px.
        control("d", "D", [150, 70, 40, 20]),
    ]
    rows, loose = checker._rows(controls)
    assert loose == []
    assert [[c["id"] for c, _ in row] for row in rows] == [["a", "b", "c"], ["d"]]


def test_control_more_than_2_5_times_median_height_joins_no_row():
    controls = [
        control("a", "A", [0, 0, 20, 20]),
        control("b", "B", [25, 0, 20, 20]),
        control("c", "C", [50, 0, 20, 20]),
        control("d", "D", [75, 0, 20, 20]),
        # Same centre (80) as the small control below, but 100 > 2.5 * 20.
        control("tall", "Tall", [0, 30, 40, 100]),
        control("e", "E", [50, 70, 20, 20]),
    ]
    rows, loose = checker._rows(controls)
    assert [c["id"] for c, _ in loose] == ["tall"]
    row_ids = [[c["id"] for c, _ in row] for row in rows]
    assert all("tall" not in row for row in row_ids)
    assert any("e" in row for row in row_ids)

    screen = fallback_screen(snapshot(controls))
    tall_sections = [
        section
        for section in screen["sections"]
        if any(item["control"] == "tall" for item in section["items"])
    ]
    assert len(tall_sections) == 1
    assert [item["control"] for item in tall_sections[0]["items"]] == ["tall"]


# 2. Regions ----------------------------------------------------------------


def test_regions_split_at_empty_vertical_line_biggest_first():
    snap = SNAPSHOTS[0]
    regions = checker._regions(snap["controls"])
    assert len(regions) == 2
    main_ids = {c["id"] for c in regions[0]}
    side_ids = {c["id"] for c in regions[1]}
    assert {"c6", "c12", "c31", "c35"} <= main_ids
    assert {"c36", "c37", "c38"} <= side_ids
    # In the fixture the history panel starts at x >= 1216.
    assert all(control["rect"][0] >= 1216 for control in regions[1])
    assert all(
        control["rect"][0] + control["rect"][2] <= 1216
        for control in regions[0]
        if control["rect"][0] < 1216
    )

    screen = fallback_screen(snap)
    ids = [item["control"] for item in flat_items(screen)]
    main_positions = [ids.index("c6"), ids.index("c12"), ids.index("c35")]
    assert "c37" not in ids  # child Text of a TabItem that already says it
    side_positions = [ids.index("c36"), ids.index("c38")]
    window_positions = [ids.index("c1"), ids.index("c2"), ids.index("c3")]
    assert max(main_positions) < min(side_positions)
    assert max(window_positions) < min(main_positions)

    side = [section for section in screen["sections"] if section["role"] == "side"]
    assert len(side) == 1
    assert [item["control"] for item in side[0]["items"]] == ["c36", "c38"]


# 3. Expected wide-window layout -------------------------------------------


def test_wide_fixture_layout_grid_memory_display_and_captions():
    for snap in SNAPSHOTS:
        screen = fallback_screen(snap)
        assert check_screen(snap, screen) == {"ok": True, "errors": [], "missing": []}
        controls = by_id(snap)
        sections = screen["sections"]

        four_column = [
            section
            for section in sections
            if section["layout"] == "grid" and section["columns"] == 4
        ]
        assert len(four_column) == 1
        grid_items = four_column[0]["items"]
        assert len(grid_items) == 24
        rows = [
            [item["label"] for item in grid_items[start : start + 4]]
            for start in range(0, 24, 4)
        ]
        assert rows == GRID_LABELS
        # The grid is exactly the 24 number-pad buttons, in row order.
        assert {
            controls[item["control"]]["name"] for item in grid_items
        } == {
            "Percent",
            "Clear entry",
            "Clear",
            "Backspace",
            "Reciprocal",
            "Square",
            "Square root",
            "Divide by",
            "Multiply by",
            "Minus",
            "Plus",
            "Equals",
            "Zero",
            "One",
            "Two",
            "Three",
            "Four",
            "Five",
            "Six",
            "Seven",
            "Eight",
            "Nine",
            "Decimal separator",
            "Positive negative",
        }

        memory_sections = [
            section
            for section in sections
            if any(
                controls[item["control"]]["name"] in MEMORY_NAMES
                for item in section["items"]
            )
        ]
        assert len(memory_sections) == 1
        memory = memory_sections[0]
        assert len(memory["items"]) == 5
        assert {
            controls[item["control"]]["name"] for item in memory["items"]
        } == MEMORY_NAMES
        assert memory["layout"] == "row" and memory["columns"] == 5
        assert [item["label"] for item in memory["items"]] == [
            "MC",
            "MR",
            "M+",
            "M\u2212",
            "MS",
        ]

        flat = flat_items(screen)
        ids = [item["control"] for item in flat]
        display_indexes = [
            index
            for index, item in enumerate(flat)
            if controls[item["control"]]["name"].startswith("Display is ")
        ]
        assert len(display_indexes) == 1
        pad_indexes = [ids.index(item["control"]) for item in grid_items]
        assert display_indexes[0] < min(pad_indexes)

        first = sections[0]
        assert first["role"] == "titlebar"
        assert [
            controls[item["control"]]["name"] for item in first["items"]
        ] == CAPTION_NAMES


def test_caption_detection_finds_names_with_window_title_suffix():
    snap = SNAPSHOTS[0]
    captions = checker.caption_controls(snap["controls"])
    assert [control["name"] for control in captions] == CAPTION_NAMES
    assert checker.caption_control_ids(snap) == {"c1", "c2", "c3"}
    # Exact names still work too.
    exact = [
        control("x1", "Minimize", [0, 0, 20, 20]),
        control("x2", "Maximize", [25, 0, 20, 20]),
        control("x3", "Close", [50, 0, 20, 20]),
    ]
    assert checker.caption_control_ids(snapshot(exact)) == {"x1", "x2", "x3"}


# 4. Long names and disabled controls --------------------------------------


def test_long_names_keep_full_name_and_disabled_follow_enabled_in_section():
    for index in (0, 7):
        snap = SNAPSHOTS[index]
        screen = fallback_screen(snap)
        controls = by_id(snap)
        items = {item["control"]: item for item in flat_items(screen)}

        for cid, item in items.items():
            name = controls[cid]["name"]
            if len(name) > 30:
                assert item["label"] == name
                assert name in (
                    "There\u2019s no history yet. History",
                    "There\u2019s nothing saved in memory. Memory",
                )

        memory_names = {
            "Clear all memory",
            "Memory recall",
            "Memory add",
            "Memory subtract",
            "Memory store",
        }
        memory_sections = [
            section
            for section in screen["sections"]
            if any(
                controls[item["control"]]["name"] in memory_names
                for item in section["items"]
            )
        ]
        assert len(memory_sections) == 1
        memory_names_in_order = [
            controls[item["control"]]["name"]
            for item in memory_sections[0]["items"]
        ]
        assert memory_names_in_order == [
            "Clear all memory",
            "Memory recall",
            "Memory add",
            "Memory subtract",
            "Memory store",
        ]
        enabled_flags = [
            controls[item["control"]]["enabled"]
            for item in memory_sections[0]["items"]
        ]
        assert enabled_flags.count(False) == 2


def test_writer_keeps_long_tab_name_full():
    snap = SNAPSHOTS[0]
    screen = writer.write_screen(snap)
    items = {item["control"]: item for item in flat_items(screen)}
    assert items["c36"]["label"] == "There\u2019s no history yet. History"
    assert items["c38"]["label"] == "There\u2019s nothing saved in memory. Memory"
    side = [section for section in screen["sections"] if section["role"] == "side"]
    assert len(side) == 1
    assert [item["control"] for item in side[0]["items"]] == ["c36", "c38"]


# 5. Pinned display ---------------------------------------------------------


def test_display_is_largest_changed_text_matched_by_position():
    idle = SNAPSHOTS[5]
    after_seven = SNAPSHOTS[6]
    after_plus = SNAPSHOTS[7]

    display = find_display(idle, after_seven)
    assert display is not None
    assert display["name"] == "Display is 7"
    assert display["id"] == "c6"

    # After Plus the ids shift and a new "Expression is" text appears. Matching
    # by position keeps Display is 7 matched to Display is 7 (c6 -> c7), while
    # the new Expression text has no old match and is not a changed display.
    assert find_display(after_seven, after_plus) is None
    pinned = pin_display(after_seven, after_plus, display)
    assert pinned is not None
    assert pinned["id"] == "c7"
    assert pinned["name"] == "Display is 7"

    pairs = match_text_controls(after_seven["controls"], after_plus["controls"])
    matched = {
        (old["id"], new["id"], old["name"], new["name"]) for old, new in pairs
    }
    assert ("c6", "c7", "Display is 7", "Display is 7") in matched
    assert all(new["name"] != "Expression is 7 + " for _, new in pairs)


def test_display_picks_largest_changed_text_and_ignores_same_id_elsewhere():
    old = snapshot(
        [
            control("c1", "Display is 0", [0, 100, 200, 80], "Text"),
            control("c2", "Small note", [0, 10, 200, 20], "Text"),
        ]
    )
    new = snapshot(
        [
            # Same id as old display but now a different, moved control.
            control("c1", "Expression", [0, 0, 200, 20], "Text"),
            control("c2", "Small note changed", [0, 10, 200, 20], "Text"),
            control("c3", "Display is 15", [0, 100, 200, 80], "Text"),
        ]
    )
    display = find_display(old, new)
    assert display["id"] == "c3"
    assert display["name"] == "Display is 15"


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
        return [{"handle": 101, "title": "Calculator", "process": "calc.exe"}]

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


def test_act_response_returns_display_control_by_position():
    backend = FixtureBackend([SNAPSHOTS[5], SNAPSHOTS[6], SNAPSHOTS[7]])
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
        assert payload["display_control"] == "c6"
        idle_id = payload["snapshot"]["snapshot_id"]

        status, _, payload = _request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": idle_id,
                "control": "c31",  # Seven
                "action": "press",
                "confirmed": False,
            },
            cookie=cookie,
        )
        assert status == 200
        assert payload["display_control"] == "c6"
        after_seven_id = payload["snapshot"]["snapshot_id"]
        assert {
            c["id"]: c["name"] for c in payload["snapshot"]["controls"]
        }[payload["display_control"]] == "Display is 7"

        status, _, payload = _request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": after_seven_id,
                "control": "c22",  # Plus
                "action": "press",
                "confirmed": False,
            },
            cookie=cookie,
        )
        assert status == 200
        assert payload["display_control"] == "c7"
        assert {
            c["id"]: c["name"] for c in payload["snapshot"]["controls"]
        }[payload["display_control"]] == "Display is 7"
    finally:
        httpd.shutdown()
        httpd.server_close()
        serving.join(timeout=2)


# 6. Page rules -------------------------------------------------------------


def test_page_shows_python_display_control_and_fits_without_covering():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    assert "display_control" in html
    assert "findChangedDisplay" not in html
    assert "findDisplayControl" not in html
    assert "fitDisplay" in html
    assert "scrollWidth" in html
    assert "position: sticky" not in html
    assert "overflow-x: auto" in html
    assert "max-width: 100%" in html
    assert "text-overflow: ellipsis" in html


def test_page_shows_window_title_once():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    assert "sameTitle" in html
    assert "if (sameTitle(control, title)) return;" in html
