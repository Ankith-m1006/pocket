import ctypes

import pytest

from pocket import reader
from pocket.reader import (
    ACCESS_DENIED_MSG,
    PAT_EXPAND_COLLAPSE,
    PAT_INVOKE,
    PAT_SELECTION_ITEM,
    PAT_TOGGLE,
    PAT_VALUE,
    ReaderError,
    ValueChangedError,
    WindowSession,
    read_window,
    session_for,
)


class FakePattern:
    def __init__(self, current_value=None):
        self.calls = []
        self.CurrentValue = current_value

    def Invoke(self):
        self.calls.append("Invoke")

    def Toggle(self):
        self.calls.append("Toggle")

    def Select(self):
        self.calls.append("Select")

    def Expand(self):
        self.calls.append("Expand")

    def Collapse(self):
        self.calls.append("Collapse")

    def SetValue(self, value):
        self.calls.append(("SetValue", value))


class FakeNullPointer:
    """Like a null COM interface pointer: falsy, but not None."""

    def __bool__(self):
        return False


class FakeNotSupported:
    """Like comtypes' POINTER(IUnknown) for an unsupported property.

    Measured on real Windows UIA: GetCachedPropertyValueEx(prop, True) returns
    IUIAutomation.ReservedNotSupportedValue, a truthy COM pointer object (not a
    VT_ERROR VARIANT).
    """

    __com_interface__ = object

    def __bool__(self):
        return True

    def __repr__(self):
        return "<POINTER(IUnknown)>"


class FakeElementArray:
    """Like IUIAutomationElementArray: only Length and GetElement(i)."""

    def __init__(self, elements):
        self._elements = list(elements)

    @property
    def Length(self):
        return len(self._elements)

    def GetElement(self, index):
        return self._elements[index]


class FakeRect:
    """Like the RECT structure returned by COM."""

    def __init__(self, left, top, right, bottom):
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom


class FakeElement:
    BOOLEAN_PROPS = {
        reader.P_IS_ENABLED,
        reader.P_IS_OFFSCREEN,
        reader.P_IS_PASSWORD,
        reader.P_HAS_INVOKE,
        reader.P_HAS_TOGGLE,
        reader.P_HAS_SELECTION_ITEM,
        reader.P_HAS_EXPAND_COLLAPSE,
        reader.P_HAS_VALUE,
        reader.P_VALUE_IS_READ_ONLY,
        reader.P_SELECTION_ITEM_IS_SELECTED,
    }

    def __init__(self, name="", control_type=None, rect=None, children=None, props=None):
        not_supported = FakeNotSupported
        self.props = {
            reader.P_NAME: name,
            reader.P_CONTROL_TYPE: control_type,
            reader.P_BOUNDING_RECT: rect,
            reader.P_IS_ENABLED: True,
            reader.P_IS_OFFSCREEN: False,
            reader.P_IS_PASSWORD: False,
            reader.P_PROCESS_ID: 4242,
            reader.P_VALUE: not_supported(),
            reader.P_VALUE_IS_READ_ONLY: not_supported(),
            reader.P_HAS_INVOKE: not_supported(),
            reader.P_HAS_TOGGLE: not_supported(),
            reader.P_HAS_SELECTION_ITEM: not_supported(),
            reader.P_HAS_EXPAND_COLLAPSE: not_supported(),
            reader.P_HAS_VALUE: not_supported(),
            reader.P_SELECTION_ITEM_IS_SELECTED: not_supported(),
            reader.P_TOGGLE_STATE: not_supported(),
        }
        if props:
            self.props.update(props)
        self.children = children or []
        self.patterns = {}

    def GetCachedChildren(self):
        if not self.children:
            return FakeNullPointer()
        return FakeElementArray(self.children)

    def GetCachedPropertyValueEx(self, prop, ignore_default):
        return self.props.get(prop)

    def GetCachedPropertyValue(self, prop):
        value = self.props.get(prop)
        if isinstance(value, FakeNotSupported):
            return False if prop in self.BOOLEAN_PROPS else None
        return value

    def BuildUpdatedCache(self, request):
        self.cache_request = request
        return self

    def GetCurrentPattern(self, pattern_id):
        return self.patterns.get(pattern_id, FakeNullPointer())


class FakeAutomation:
    def __init__(self, root):
        self.root = root

    def ElementFromHandle(self, handle):
        return self.root if self.root else FakeNullPointer()

    def CreateCacheRequest(self):
        return FakeCacheRequest()


class FakeCacheRequest:
    def __init__(self):
        self.properties = []
        self.TreeScope = None

    def AddProperty(self, prop):
        self.properties.append(prop)


class FakeUser32:
    def __init__(self, alive=True, pid=4242):
        self.alive = alive
        self.pid = pid

    def IsWindow(self, hwnd):
        return self.alive

    def GetWindowThreadProcessId(self, hwnd, out_pid):
        out_pid._obj.value = self.pid
        return 7

    def GetWindowTextW(self, hwnd, buf, size):
        buf.value = "Fake Window"
        return 12


def make_root(children):
    return FakeElement(
        name="Test Window",
        control_type=50032,
        rect=FakeRect(0, 0, 400, 300),
        children=children,
    )


@pytest.fixture
def fake_user32(monkeypatch):
    user32 = FakeUser32()
    monkeypatch.setattr(reader, "_user32", lambda: user32)
    return user32


@pytest.fixture(autouse=True)
def clear_sessions():
    reader._SESSIONS.clear()
    yield
    reader._SESSIONS.clear()


def test_read_window_uses_cache_request_and_builds_controls(fake_user32):
    button = FakeElement(
        name="Seven",
        control_type=50000,
        rect=FakeRect(10, 20, 60, 60),
        props={reader.P_HAS_INVOKE: True},
    )
    edit = FakeElement(
        name="",
        control_type=50004,
        rect=FakeRect(0, 100, 200, 130),
        props={reader.P_HAS_VALUE: True, reader.P_VALUE: "123"},
    )
    hidden = FakeElement(
        name="Offstage",
        control_type=50000,
        rect=FakeRect(0, 0, 20, 20),
        props={reader.P_IS_OFFSCREEN: True},
    )
    empty = FakeElement(name="", control_type=50020, rect=FakeRect(0, 0, 20, 20))
    ignored = FakeElement(name="Pane", control_type=50012, rect=FakeRect(0, 0, 400, 300))
    root = make_root([button, hidden, empty, edit, ignored])

    snapshot = read_window(12345, automation=FakeAutomation(root))

    assert snapshot["window"] == {"title": "Test Window", "process": ""}
    assert snapshot["truncated"] is False
    assert snapshot["read_ms"] >= 0
    assert [c["id"] for c in snapshot["controls"]] == ["c1", "c2"]
    assert snapshot["controls"][0] == {
        "id": "c1",
        "type": "Button",
        "name": "Seven",
        "enabled": True,
        "rect": [10, 20, 50, 40],
        "actions": ["press"],
        "value": None,
        "parent": None,
        "sensitive": False,
    }
    assert snapshot["controls"][1]["actions"] == ["set_value"]
    assert snapshot["controls"][1]["value"] == "123"
    assert root.cache_request.properties == list(reader.CACHE_PROPERTIES)
    assert root.cache_request.TreeScope == reader.TREE_SCOPE_SUBTREE
    assert session_for(snapshot["snapshot_id"]) is not None


def test_password_field_is_sensitive_and_value_is_never_read(fake_user32):
    password = FakeElement(
        name="Password",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={
            reader.P_IS_PASSWORD: True,
            reader.P_HAS_VALUE: True,
            reader.P_VALUE: "secret",
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([password])))
    assert snapshot["controls"][0]["sensitive"] is True
    assert snapshot["controls"][0]["value"] is None
    assert snapshot["controls"][0]["actions"] == ["set_value"]


def test_parent_ids_and_nested_controls(fake_user32):
    child = FakeElement(name="Child", control_type=50007, rect=FakeRect(0, 10, 100, 30))
    child.props[reader.P_HAS_SELECTION_ITEM] = True
    parent = FakeElement(
        name="Files",
        control_type=50024,
        rect=FakeRect(0, 0, 100, 200),
        children=[child],
        props={reader.P_HAS_EXPAND_COLLAPSE: True},
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([parent])))
    controls = {c["id"]: c for c in snapshot["controls"]}
    assert controls["c1"]["type"] == "TreeItem"
    assert controls["c1"]["actions"] == ["expand", "collapse"]
    assert controls["c2"]["parent"] == "c1"
    assert controls["c2"]["actions"] == ["select"]


def test_limit_and_time_budget_set_truncated(fake_user32):
    children = [
        FakeElement(name=f"B{i}", control_type=50000, rect=FakeRect(i, 0, i + 20, 20))
        for i in range(10)
    ]
    snapshot = read_window(12345, limit=3, automation=FakeAutomation(make_root(children)))
    assert len(snapshot["controls"]) == 3
    assert snapshot["truncated"] is True

    snapshot = read_window(
        12345, budget_s=0, automation=FakeAutomation(make_root(list(children)))
    )
    assert snapshot["controls"] == []
    assert snapshot["truncated"] is True


def test_exact_limit_with_nothing_left_is_not_truncated(fake_user32):
    children = [FakeElement(name="Only", control_type=50000, rect=FakeRect(0, 0, 20, 20))]
    snapshot = read_window(12345, limit=1, automation=FakeAutomation(make_root(children)))
    assert snapshot["truncated"] is False


def test_all_pattern_actions(fake_user32):
    element = FakeElement(
        name="Do everything",
        control_type=50003,
        rect=FakeRect(0, 0, 100, 30),
        props={
            reader.P_HAS_INVOKE: True,
            reader.P_HAS_TOGGLE: True,
            reader.P_HAS_SELECTION_ITEM: True,
            reader.P_HAS_EXPAND_COLLAPSE: True,
            reader.P_HAS_VALUE: True,
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([element])))
    assert snapshot["controls"][0]["actions"] == [
        "press",
        "toggle",
        "select",
        "expand",
        "collapse",
        "set_value",
    ]


def test_window_gone(fake_user32):
    fake_user32.alive = False
    with pytest.raises(ReaderError, match="window is gone"):
        read_window(12345, automation=FakeAutomation(make_root([])))


def test_elevated_window_is_access_denied(fake_user32):
    root = FakeElement(
        name="Admin",
        control_type=50032,
        rect=FakeRect(0, 0, 100, 100),
        props={reader.P_PROCESS_ID: 999},
    )
    session = WindowSession(12345, automation=FakeAutomation(root))
    with pytest.raises(ReaderError, match=ACCESS_DENIED_MSG):
        session.read()


def make_session():
    def element(name, control_type, props=None):
        return FakeElement(
            name=name, control_type=control_type, rect=FakeRect(0, 0, 100, 30), props=props
        )

    button = element("Seven", 50000, {reader.P_HAS_INVOKE: True})
    button.patterns[PAT_INVOKE] = FakePattern()
    toggle = element("Sound", 50002, {reader.P_HAS_TOGGLE: True})
    toggle.patterns[PAT_TOGGLE] = FakePattern()
    select = element("Item", 50007, {reader.P_HAS_SELECTION_ITEM: True})
    select.patterns[PAT_SELECTION_ITEM] = FakePattern()
    tree = element("Files", 50024, {reader.P_HAS_EXPAND_COLLAPSE: True})
    tree.patterns[PAT_EXPAND_COLLAPSE] = FakePattern()
    edit = element("Notes", 50004, {reader.P_HAS_VALUE: True})
    edit.patterns[PAT_VALUE] = FakePattern()
    disabled = element(
        "Frozen", 50000, {reader.P_HAS_INVOKE: True, reader.P_IS_ENABLED: False}
    )
    disabled.patterns[PAT_INVOKE] = FakePattern()
    password = element(
        "Password", 50004, {reader.P_IS_PASSWORD: True, reader.P_HAS_VALUE: True}
    )
    password.patterns[PAT_VALUE] = FakePattern()
    root = make_root([button, toggle, select, tree, edit, disabled, password])
    session = WindowSession(12345, automation=FakeAutomation(root))
    return session, session.read()


def test_act_uses_live_elements(fake_user32):
    session, snapshot = make_session()
    sid = snapshot["snapshot_id"]
    session.act(sid, "c1", "press")
    session.act(sid, "c2", "toggle")
    session.act(sid, "c3", "select")
    session.act(sid, "c4", "expand")
    session.act(sid, "c4", "collapse")
    session.act(sid, "c5", "set_value", value="hello")

    assert session._elements["c1"].patterns[PAT_INVOKE].calls == ["Invoke"]
    assert session._elements["c2"].patterns[PAT_TOGGLE].calls == ["Toggle"]
    assert session._elements["c3"].patterns[PAT_SELECTION_ITEM].calls == ["Select"]
    assert session._elements["c4"].patterns[PAT_EXPAND_COLLAPSE].calls == [
        "Expand",
        "Collapse",
    ]
    assert session._elements["c5"].patterns[PAT_VALUE].calls == [("SetValue", "hello")]


def test_act_refuses_bad_requests(fake_user32):
    session, first = make_session()
    old = first["snapshot_id"]
    current = session.read()["snapshot_id"]

    with pytest.raises(ReaderError, match="unknown snapshot id"):
        session.act("snope", "c1", "press")
    with pytest.raises(ReaderError, match="old snapshot id"):
        session.act(old, "c1", "press")
    with pytest.raises(ReaderError, match="unknown control id 'c99'"):
        session.act(current, "c99", "press")
    with pytest.raises(ReaderError, match="unsupported action 'expand' for 'c1'"):
        session.act(current, "c1", "expand")
    with pytest.raises(ReaderError, match="disabled"):
        session.act(current, "c6", "press")
    with pytest.raises(ReaderError, match="password field"):
        session.act(current, "c7", "set_value", value="no")
    with pytest.raises(ReaderError, match="set_value needs a value"):
        session.act(current, "c5", "set_value")


def test_act_refuses_action_without_a_pattern(fake_user32):
    element = FakeElement(
        name="Liar",
        control_type=50000,
        rect=FakeRect(0, 0, 10, 10),
        props={reader.P_HAS_INVOKE: True},
    )
    session = WindowSession(12345, automation=FakeAutomation(make_root([element])))
    snapshot = session.read()
    with pytest.raises(ReaderError, match="press is not supported"):
        session.act(snapshot["snapshot_id"], "c1", "press")


def test_cached_children_array_only_has_length_and_get_element():
    child = FakeElement(name="Seven", control_type=50000, rect=FakeRect(0, 0, 10, 10))
    array = FakeElementArray([child])
    assert not hasattr(array, "__iter__")
    assert not hasattr(array, "__getitem__")
    assert array.Length == 1
    assert array.GetElement(0) is child


def test_cached_children_property_still_works(fake_user32):
    class PropertyChildrenElement(FakeElement):
        GetCachedChildren = None

        @property
        def CachedChildren(self):
            if not self.children:
                return FakeNullPointer()
            return FakeElementArray(self.children)

    button = PropertyChildrenElement(
        name="Seven", control_type=50000, rect=FakeRect(0, 0, 10, 10)
    )
    root = PropertyChildrenElement(
        name="Test Window",
        control_type=50032,
        rect=FakeRect(0, 0, 100, 100),
        children=[button],
    )
    snapshot = read_window(12345, automation=FakeAutomation(root))
    assert [c["name"] for c in snapshot["controls"]] == ["Seven"]


def test_uia_double_array_rect_is_left_top_width_height(fake_user32):
    button = FakeElement(
        name="Seven",
        control_type=50000,
        props={reader.P_BOUNDING_RECT: (10.0, 20.0, 50.0, 40.0)},
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([button])))
    assert snapshot["controls"][0]["rect"] == [10, 20, 50, 40]


def test_zero_controls_reports_empty_reason(fake_user32):
    snapshot = read_window(12345, automation=FakeAutomation(make_root([])))
    assert snapshot["controls"] == []
    assert snapshot["empty_reason"] == "no controls were found in this window"

    button = FakeElement(name="Seven", control_type=50000, rect=FakeRect(0, 0, 10, 10))
    snapshot = read_window(12345, automation=FakeAutomation(make_root([button])))
    assert "empty_reason" not in snapshot

    snapshot = read_window(
        12345, budget_s=0, automation=FakeAutomation(make_root([button]))
    )
    assert snapshot["controls"] == []
    assert snapshot["truncated"] is True
    assert "empty_reason" in snapshot


def test_programming_error_in_property_surfaces(fake_user32):
    class BrokenElement(FakeElement):
        def GetCachedPropertyValueEx(self, prop, ignore_default):
            if prop == reader.P_NAME:
                raise TypeError("broken property")
            return super().GetCachedPropertyValueEx(prop, ignore_default)

    element = BrokenElement(name="x", control_type=50000, rect=FakeRect(0, 0, 10, 10))
    with pytest.raises(TypeError, match="broken property"):
        read_window(12345, automation=FakeAutomation(make_root([element])))


def test_programming_error_in_children_surfaces(fake_user32):
    class BrokenElement(FakeElement):
        GetCachedChildren = None

        @property
        def CachedChildren(self):
            raise RuntimeError("broken walk")

    root = BrokenElement(
        name="Test Window", control_type=50032, rect=FakeRect(0, 0, 100, 100)
    )
    with pytest.raises(RuntimeError, match="broken walk"):
        read_window(12345, automation=FakeAutomation(root))


def test_null_root_pointer_is_window_gone(fake_user32):
    with pytest.raises(ReaderError, match="window is gone"):
        read_window(12345, automation=FakeAutomation(None))


def test_sessions_keep_only_newest_per_window_handle(fake_user32):
    root = make_root(
        [FakeElement(name="Seven", control_type=50000, rect=FakeRect(0, 0, 10, 10))]
    )
    first = read_window(12345, automation=FakeAutomation(root))
    second = read_window(12345, automation=FakeAutomation(root))
    other = read_window(999, automation=FakeAutomation(root))

    assert session_for(first["snapshot_id"]) is None
    assert session_for(second["snapshot_id"]) is not None
    assert session_for(other["snapshot_id"]) is not None
    assert len(reader._SESSIONS) == 2


def test_not_supported_properties_are_not_treated_as_values(fake_user32):
    not_supported = FakeNotSupported
    text = FakeElement(
        name="Display is 0",
        control_type=50020,
        rect=FakeRect(0, 0, 200, 30),
        props={
            reader.P_IS_OFFSCREEN: not_supported(),
            reader.P_IS_PASSWORD: not_supported(),
            reader.P_VALUE: not_supported(),
            reader.P_HAS_INVOKE: not_supported(),
            reader.P_HAS_TOGGLE: not_supported(),
            reader.P_HAS_SELECTION_ITEM: not_supported(),
            reader.P_HAS_EXPAND_COLLAPSE: not_supported(),
            reader.P_HAS_VALUE: not_supported(),
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([text])))
    assert len(snapshot["controls"]) == 1
    control = snapshot["controls"][0]
    assert control["name"] == "Display is 0"
    assert control["actions"] == []
    assert control["sensitive"] is False
    assert control["value"] is None
    assert control["enabled"] is True


def test_not_supported_value_does_not_become_a_string(fake_user32):
    edit = FakeElement(
        name="Notes",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={
            reader.P_HAS_VALUE: True,
            reader.P_VALUE: FakeNotSupported(),
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([edit])))
    assert snapshot["controls"][0]["value"] is None
    assert snapshot["controls"][0]["actions"] == ["set_value"]


def test_fakes_return_truthy_com_pointer_from_ex_and_plain_default_from_cached_read():
    element = FakeElement(
        name="Seven", control_type=50000, rect=FakeRect(0, 0, 40, 40)
    )
    ex_value = element.GetCachedPropertyValueEx(reader.P_HAS_INVOKE, True)
    assert isinstance(ex_value, FakeNotSupported)
    assert bool(ex_value) is True
    assert element.GetCachedPropertyValue(reader.P_HAS_INVOKE) is False


def test_any_com_pointer_property_value_is_not_supported(fake_user32):
    pointer = ctypes.c_void_p(1)  # truthy, like comtypes' POINTER(IUnknown)
    assert bool(pointer) is True
    button = FakeElement(
        name="Seven",
        control_type=50000,
        rect=FakeRect(0, 0, 40, 40),
        props={
            reader.P_IS_OFFSCREEN: pointer,
            reader.P_HAS_INVOKE: True,
            reader.P_HAS_TOGGLE: pointer,
            reader.P_IS_PASSWORD: pointer,
            reader.P_VALUE: pointer,
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([button])))
    control = snapshot["controls"][0]
    assert control["actions"] == ["press"]
    assert control["sensitive"] is False
    assert control["value"] is None


def test_read_only_value_does_not_offer_set_value(fake_user32):
    edit = FakeElement(
        name="Result",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={
            reader.P_HAS_VALUE: True,
            reader.P_VALUE: "15",
            reader.P_VALUE_IS_READ_ONLY: True,
        },
    )
    snapshot = read_window(12345, automation=FakeAutomation(make_root([edit])))
    control = snapshot["controls"][0]
    assert control["value"] == "15"
    assert "set_value" not in control["actions"]
    assert control["actions"] == []


class SequenceAutomation(FakeAutomation):
    def __init__(self, roots):
        super().__init__(roots[0] if roots else None)
        self.roots = list(roots)
        self.calls = 0

    def ElementFromHandle(self, handle):
        self.calls += 1
        index = min(self.calls - 1, len(self.roots) - 1)
        root = self.roots[index]
        return root if root else FakeNullPointer()


def test_read_window_waits_for_content_when_first_read_is_empty(fake_user32):
    button = FakeElement(
        name="Seven", control_type=50000, rect=FakeRect(0, 0, 40, 40)
    )
    empty = make_root([])
    ready = make_root([button])
    automation = SequenceAutomation([empty, empty, ready])
    snapshot = read_window(
        12345, automation=automation, wait_s=1.0, interval_s=0.01
    )
    assert automation.calls == 3
    assert [c["name"] for c in snapshot["controls"]] == ["Seven"]
    assert "empty_reason" not in snapshot


def test_read_window_returns_empty_reason_after_waiting(fake_user32):
    automation = SequenceAutomation([make_root([])])
    snapshot = read_window(
        12345, automation=automation, wait_s=0.05, interval_s=0.01
    )
    assert automation.calls >= 2
    assert snapshot["controls"] == []
    assert snapshot["empty_reason"] == "no controls were found in this window"


def test_read_window_default_wait_is_two_seconds_every_200ms():
    assert reader.EMPTY_WAIT_S == 2.0
    assert reader.EMPTY_RETRY_S == 0.2


def test_toggle_state_and_selection_are_optional_control_fields(fake_user32):
    checked = FakeElement(
        name="Bold",
        control_type=50002,
        rect=FakeRect(0, 0, 40, 40),
        props={reader.P_HAS_TOGGLE: True, reader.P_TOGGLE_STATE: 1},
    )
    unchecked = FakeElement(
        name="Italic",
        control_type=50002,
        rect=FakeRect(0, 50, 40, 90),
        props={reader.P_HAS_TOGGLE: True, reader.P_TOGGLE_STATE: 0},
    )
    selected = FakeElement(
        name="Arial",
        control_type=50007,
        rect=FakeRect(0, 100, 100, 120),
        props={
            reader.P_HAS_SELECTION_ITEM: True,
            reader.P_SELECTION_ITEM_IS_SELECTED: True,
        },
    )
    plain = FakeElement(
        name="Seven", control_type=50000, rect=FakeRect(0, 150, 40, 190)
    )
    snapshot = read_window(
        12345,
        automation=FakeAutomation(
            make_root([checked, unchecked, selected, plain])
        ),
    )
    controls = {c["name"]: c for c in snapshot["controls"]}
    assert controls["Bold"]["checked"] is True
    assert controls["Italic"]["checked"] is False
    assert controls["Arial"]["selected"] is True
    assert "checked" not in controls["Seven"]
    assert "selected" not in controls["Seven"]
    assert "selected" not in controls["Bold"]


def test_act_collapses_the_expandable_control(fake_user32):
    session, snapshot = make_session()
    session.act(snapshot["snapshot_id"], "c4", "collapse")
    assert session._elements["c4"].patterns[PAT_EXPAND_COLLAPSE].calls == [
        "Collapse"
    ]


def test_set_value_re_reads_live_value_and_rejects_a_change(fake_user32):
    edit = FakeElement(
        name="Notes",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={reader.P_HAS_VALUE: True, reader.P_VALUE: "old text"},
    )
    edit.patterns[PAT_VALUE] = FakePattern()
    session = WindowSession(12345, automation=FakeAutomation(make_root([edit])))
    snapshot = session.read()
    session.live_value = lambda control_id: "changed on the computer"

    with pytest.raises(ValueChangedError, match="changed"):
        session.act(
            snapshot["snapshot_id"], "c1", "set_value", value="typed text"
        )
    assert edit.patterns[PAT_VALUE].calls == []


def test_set_value_ignores_line_break_style_differences(fake_user32):
    edit = FakeElement(
        name="Notes",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={reader.P_HAS_VALUE: True, reader.P_VALUE: "line one\r\nline two"},
    )
    edit.patterns[PAT_VALUE] = FakePattern()
    session = WindowSession(12345, automation=FakeAutomation(make_root([edit])))
    snapshot = session.read()
    session.live_value = lambda control_id: "line one\nline two"

    session.act(snapshot["snapshot_id"], "c1", "set_value", value="new")
    assert edit.patterns[PAT_VALUE].calls == [("SetValue", "new")]


def test_live_value_reads_the_value_pattern_current_value(fake_user32):
    edit = FakeElement(
        name="Notes",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={reader.P_HAS_VALUE: True, reader.P_VALUE: "old"},
    )
    edit.patterns[PAT_VALUE] = FakePattern(current_value="live text")
    session = WindowSession(12345, automation=FakeAutomation(make_root([edit])))
    snapshot = session.read()
    assert session.live_value("c1") == "live text"
    assert snapshot["controls"][0]["value"] == "old"


def test_live_value_falls_back_to_current_property(fake_user32):
    class LiveElement(FakeElement):
        def GetCurrentPropertyValue(self, prop):
            if prop == reader.P_VALUE:
                return "property value"
            return None

    edit = LiveElement(
        name="Notes",
        control_type=50004,
        rect=FakeRect(0, 0, 200, 30),
        props={reader.P_HAS_VALUE: True, reader.P_VALUE: "old"},
    )
    session = WindowSession(12345, automation=FakeAutomation(make_root([edit])))
    session.read()
    assert session.live_value("c1") == "property value"


def test_list_windows_skips_cloaked_and_system_windows(monkeypatch):
    class ListUser32:
        def IsWindowVisible(self, hwnd):
            return True

        def EnumWindows(self, callback, lparam):
            for hwnd in (1, 2, 3, 4, 5, 6):
                callback(hwnd, lparam)
            return True

    titles = {
        1: "Calculator",
        2: "Cloaked",
        3: "Program Manager",
        4: "Windows Input Experience",
        5: "Pop-upHost",
        6: "Notepad",
    }
    monkeypatch.setattr(reader, "_user32", lambda: ListUser32())
    monkeypatch.setattr(reader, "_window_title", lambda hwnd: titles[int(hwnd)])
    monkeypatch.setattr(reader, "_window_pid", lambda hwnd: int(hwnd))
    monkeypatch.setattr(reader, "_process_name", lambda pid: "app.exe")
    monkeypatch.setattr(reader, "_is_cloaked", lambda hwnd: int(hwnd) == 2)

    windows = reader.list_windows()
    assert [window["handle"] for window in windows] == [1, 6]
    assert [window["title"] for window in windows] == ["Calculator", "Notepad"]
