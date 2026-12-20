"""Read one window's controls through native Windows UI Automation (COM, UIA3)."""

import ctypes
import time
import uuid

try:
    from _ctypes import COMError as _COMError
except ImportError:  # pragma: no cover - Windows only
    _COMError = ()

# UIA property ids (UIAutomationClient.h)
P_CONTROL_TYPE = 30003
P_NAME = 30005
P_BOUNDING_RECT = 30001
P_IS_ENABLED = 30010
P_IS_OFFSCREEN = 30022
P_IS_PASSWORD = 30019
P_PROCESS_ID = 30002
P_VALUE = 30045
P_VALUE_IS_READ_ONLY = 30046
P_SELECTION_ITEM_IS_SELECTED = 30079
P_TOGGLE_STATE = 30086

# "Is <pattern> available" property ids
P_HAS_INVOKE = 30031
P_HAS_TOGGLE = 30041
P_HAS_SELECTION_ITEM = 30036
P_HAS_EXPAND_COLLAPSE = 30028
P_HAS_VALUE = 30043

# Pattern ids (for GetCurrentPattern)
PAT_INVOKE = 10000
PAT_VALUE = 10002
PAT_EXPAND_COLLAPSE = 10005
PAT_SELECTION_ITEM = 10010
PAT_TOGGLE = 10015

CACHE_PROPERTIES = (
    P_CONTROL_TYPE,
    P_NAME,
    P_BOUNDING_RECT,
    P_IS_ENABLED,
    P_IS_OFFSCREEN,
    P_IS_PASSWORD,
    P_PROCESS_ID,
    P_VALUE,
    P_VALUE_IS_READ_ONLY,
    P_SELECTION_ITEM_IS_SELECTED,
    P_TOGGLE_STATE,
    P_HAS_INVOKE,
    P_HAS_TOGGLE,
    P_HAS_SELECTION_ITEM,
    P_HAS_EXPAND_COLLAPSE,
    P_HAS_VALUE,
)

TREE_SCOPE_SUBTREE = 7

CONTROL_TYPES = {
    50000: "Button",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50007: "ListItem",
    50011: "MenuItem",
    50013: "RadioButton",
    50015: "Slider",
    50019: "TabItem",
    50020: "Text",
    50024: "TreeItem",
    50030: "Document",
}

ACCESS_DENIED_MSG = "access denied: the program runs as administrator, Pocket cannot read it"
WINDOW_GONE_MSG = "window is gone"
EMPTY_WAIT_S = 2.0
EMPTY_RETRY_S = 0.2

_SESSIONS = {}


class ReaderError(Exception):
    """A plain error meant to be shown to the user."""


class ValueChangedError(ReaderError):
    """The control's live value no longer matches the snapshot."""


def normalise_breaks(value):
    """Treat \\r\\n and \\r as the same line break as \\n."""
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def _com_error_text(exc):
    hresult = getattr(exc, "hresult", None)
    return f"{exc} (0x{hresult & 0xFFFFFFFF:08X})" if isinstance(hresult, int) else str(exc)


def _is_access_denied(exc):
    return getattr(exc, "hresult", None) == -2147024891  # E_ACCESSDENIED


def _is_com_error(exc):
    return isinstance(exc, _COMError)


def _automation_client():
    """Create the native UI Automation client, CUIAutomation8 then CUIAutomation."""
    import comtypes
    import comtypes.client

    try:
        comtypes.CoInitialize()
    except OSError:
        pass  # already initialized in this thread
    module = comtypes.client.GetModule("UIAutomationCore.dll")
    for coclass in (module.CUIAutomation8, module.CUIAutomation):
        try:
            client = comtypes.CoCreateInstance(
                coclass._reg_clsid_, interface=module.IUIAutomation
            )
            return client, module
        except OSError:
            continue
    raise ReaderError("could not start Windows UI Automation")


def _user32():
    return ctypes.windll.user32


def _window_pid(handle):
    pid = ctypes.c_ulong(0)
    _user32().GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(pid))
    return pid.value


def _window_title(handle):
    buf = ctypes.create_unicode_buffer(512)
    _user32().GetWindowTextW(ctypes.c_void_p(handle), buf, 512)
    return buf.value


def _process_name(pid):
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    proc = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not proc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(1024)
        ok = kernel32.QueryFullProcessImageNameW(
            ctypes.c_void_p(proc), 0, buf, ctypes.byref(size)
        )
        if not ok:
            return ""
        return buf.value.replace("/", "\\").rsplit("\\", 1)[-1]
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(proc))


SKIP_WINDOW_TITLES = {
    "program manager",
    "windows input experience",
    "pop-uphost",
}


def _is_cloaked(hwnd):
    """True when DWM reports the window as cloaked (attribute 14)."""
    try:
        dwmapi = ctypes.windll.dwmapi
        cloaked = ctypes.c_int(0)
        result = dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hwnd),
            14,
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return result == 0 and cloaked.value != 0
    except Exception:
        return False


def list_windows():
    """Visible top-level windows: handle, title, process name."""
    user32 = _user32()
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def collect(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            if _is_cloaked(hwnd):
                return True
            title = _window_title(hwnd)
            if title and title.strip().casefold() not in SKIP_WINDOW_TITLES:
                found.append(
                    {
                        "handle": int(hwnd),
                        "title": title,
                        "process": _process_name(_window_pid(hwnd)),
                    }
                )
        return True

    user32.EnumWindows(collect, 0)
    return found


def _rect(value):
    if _is_not_supported(value):
        return None
    if hasattr(value, "left") and hasattr(value, "top"):
        left, top = value.left, value.top
        if hasattr(value, "right") and hasattr(value, "bottom"):
            width, height = value.right - left, value.bottom - top
        elif hasattr(value, "width") and hasattr(value, "height"):
            width, height = value.width, value.height
        else:
            return None
    else:
        try:
            left, top, width, height = value
        except (TypeError, ValueError):
            return None
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        return None
    return [int(left), int(top), width, height]


def _is_com_pointer(value):
    """True for a COM pointer object, such as comtypes' POINTER(IUnknown).

    UIA returns IUIAutomation.ReservedNotSupportedValue (a COM pointer, not a
    VARIANT) from GetCachedPropertyValueEx when a property is not supported.
    A non-null pointer is truthy in Python, so property values must never be
    used as a bool or a string until this check has rejected them.
    """
    if value is None:
        return False
    if isinstance(value, ctypes.c_void_p):
        return True
    if hasattr(value, "__com_interface__"):
        return True
    for cls in type(value).__mro__:
        if cls.__name__ == "_compointer_base":
            return True
    return (
        hasattr(value, "QueryInterface")
        and hasattr(value, "AddRef")
        and hasattr(value, "Release")
    )


def _is_not_supported(value):
    """True when a cached property value means "not supported"."""
    if value is None or _is_com_pointer(value):
        return True
    if isinstance(
        value,
        (bool, int, float, str, bytes, bytearray, list, tuple, dict, set, frozenset),
    ):
        return False
    if hasattr(value, "left") and hasattr(value, "top"):
        return False  # RECT-like structure
    if hasattr(value, "width") and hasattr(value, "height"):
        return False
    # Any other object (for example a COM wrapper) is not a plain property value.
    return True


def _cached(element, prop):
    value = element.GetCachedPropertyValueEx(prop, True)
    if _is_not_supported(value):
        return None
    return value


def _cached_bool(element, prop):
    """Read a boolean property with the plain cached read (default values).

    GetCachedPropertyValue returns the property's default (False for booleans)
    when UIA does not support it, instead of the truthy COM pointer that
    GetCachedPropertyValueEx returns for unsupported properties.
    """
    getter = getattr(element, "GetCachedPropertyValue", None)
    if callable(getter):
        value = getter(prop)
    else:
        # Fall back to Ex with ignoreDefault=False, which also returns defaults.
        value = element.GetCachedPropertyValueEx(prop, False)
    if _is_not_supported(value):
        return False
    return bool(value)


def _cached_children(element):
    getter = getattr(element, "GetCachedChildren", None)
    if callable(getter):
        return getter()
    return element.CachedChildren


def _new_id(prefix):
    return prefix + uuid.uuid4().hex[:10]


def _make_control(element, control_id, parent_id):
    """Build a control dict from cached element data, or None to skip it."""
    try:
        control_type = CONTROL_TYPES.get(_cached(element, P_CONTROL_TYPE))
        if control_type is None:
            return None
        if _cached_bool(element, P_IS_OFFSCREEN):
            return None
        rect = _rect(_cached(element, P_BOUNDING_RECT))
        if rect is None:
            return None
        name = str(_cached(element, P_NAME) or "")
        sensitive = _cached_bool(element, P_IS_PASSWORD)
        value = None if sensitive else _cached(element, P_VALUE)
        value = None if value is None else str(value)
        if not name and not value and not sensitive:
            return None
        actions = []
        if _cached_bool(element, P_HAS_INVOKE):
            actions.append("press")
        if _cached_bool(element, P_HAS_TOGGLE):
            actions.append("toggle")
        if _cached_bool(element, P_HAS_SELECTION_ITEM):
            actions.append("select")
        if _cached_bool(element, P_HAS_EXPAND_COLLAPSE):
            actions.append("expand")
            actions.append("collapse")
        if _cached_bool(element, P_HAS_VALUE) and not _cached_bool(
            element, P_VALUE_IS_READ_ONLY
        ):
            actions.append("set_value")
        control = {
            "id": control_id,
            "type": control_type,
            "name": name,
            "enabled": _cached_bool(element, P_IS_ENABLED),
            "rect": rect,
            "actions": actions,
            "value": value,
            "parent": parent_id,
            "sensitive": sensitive,
        }
        toggle_state = _cached(element, P_TOGGLE_STATE)
        if toggle_state is not None:
            control["checked"] = bool(toggle_state)
        selected = _cached(element, P_SELECTION_ITEM_IS_SELECTED)
        if selected is not None:
            control["selected"] = bool(selected)
        return control
    except Exception as exc:
        if _is_access_denied(exc):
            raise ReaderError(ACCESS_DENIED_MSG) from exc
        if _is_com_error(exc):
            return None
        raise


def _walk(root, limit, deadline):
    """Walk cached children, keeping live elements; returns (controls, elements, truncated)."""
    controls = []
    elements = {}
    counter = 0
    truncated = False
    stack = [(root, None, True)]  # (element, parent id, is root)
    while stack:
        if len(controls) >= limit or time.perf_counter() > deadline:
            truncated = True
            break
        element, parent_id, is_root = stack.pop()
        control_id = parent_id
        if not is_root:
            counter += 1
            control_id = f"c{counter}"
            control = _make_control(element, control_id, parent_id)
            if control is None:
                counter -= 1
                control_id = parent_id
            else:
                controls.append(control)
                elements[control_id] = element
        children = _cached_children(element)
        if children:
            for index in range(int(children.Length) - 1, -1, -1):
                child = children.GetElement(index)
                if child:
                    stack.append((child, control_id, False))
    return controls, elements, truncated


def _pattern(element, pattern_id, interface=None):
    pattern = element.GetCurrentPattern(pattern_id)
    if not pattern:
        return None
    if interface is not None and hasattr(pattern, "QueryInterface"):
        pattern = pattern.QueryInterface(interface)
        if not pattern:
            return None
    return pattern


class WindowSession:
    """Keeps the live UIA elements for one snapshot so actions can reach them."""

    def __init__(self, handle, automation=None):
        self.handle = int(handle)
        self._automation = automation
        self._uia = None
        self.snapshot_id = None
        self._seen_snapshots = set()
        self._controls = {}
        self._elements = {}

    def _client(self):
        if self._automation is None:
            self._automation, self._uia = _automation_client()
        return self._automation

    def read(self, limit=400, budget_s=2.0):
        if not _user32().IsWindow(ctypes.c_void_p(self.handle)):
            raise ReaderError(WINDOW_GONE_MSG)
        automation = self._client()
        start = time.perf_counter()
        deadline = start + float(budget_s)
        pid = _window_pid(self.handle)
        try:
            root = automation.ElementFromHandle(self.handle)
            if not root:
                raise ReaderError(WINDOW_GONE_MSG)
            request = automation.CreateCacheRequest()
            for prop in CACHE_PROPERTIES:
                request.AddProperty(prop)
            request.TreeScope = TREE_SCOPE_SUBTREE
            root = root.BuildUpdatedCache(request)
            if not root:
                raise ReaderError(WINDOW_GONE_MSG)
            root_pid = _cached(root, P_PROCESS_ID)
            title = str(_cached(root, P_NAME) or "") or _window_title(self.handle)
        except ReaderError:
            raise
        except Exception as exc:
            if _is_access_denied(exc):
                raise ReaderError(ACCESS_DENIED_MSG) from exc
            if _is_com_error(exc):
                raise ReaderError(f"could not read window: {_com_error_text(exc)}") from exc
            raise
        if root_pid is not None and pid and int(root_pid) != int(pid):
            raise ReaderError(ACCESS_DENIED_MSG)

        try:
            controls, elements, truncated = _walk(root, int(limit), deadline)
        except ReaderError:
            raise
        except Exception as exc:
            if _is_access_denied(exc):
                raise ReaderError(ACCESS_DENIED_MSG) from exc
            if _is_com_error(exc):
                raise ReaderError(f"could not read window: {_com_error_text(exc)}") from exc
            raise
        self.snapshot_id = _new_id("s")
        self._seen_snapshots.add(self.snapshot_id)
        self._controls = {c["id"]: c for c in controls}
        self._elements = elements
        snapshot = {
            "snapshot_id": self.snapshot_id,
            "window": {"title": title, "process": _process_name(pid)},
            "controls": controls,
            "truncated": truncated,
            "read_ms": int((time.perf_counter() - start) * 1000),
        }
        if not controls:
            if truncated:
                snapshot["empty_reason"] = (
                    "no controls were found before the read limit or time budget was reached"
                )
            else:
                snapshot["empty_reason"] = "no controls were found in this window"
        return snapshot

    def live_value(self, control_id):
        """Re-read the control's current value from the live element."""
        element = self._elements.get(control_id)
        if element is None:
            raise ReaderError(f"unknown control id '{control_id}'")
        uia = self._uia
        try:
            pattern = _pattern(
                element,
                PAT_VALUE,
                getattr(uia, "IUIAutomationValuePattern", None),
            )
            if pattern is not None:
                value = getattr(pattern, "CurrentValue", None)
                if value is not None and not _is_not_supported(value):
                    return str(value)
            getter = getattr(element, "GetCurrentPropertyValue", None)
            if callable(getter):
                value = getter(P_VALUE)
                if not _is_not_supported(value):
                    return str(value)
        except Exception as exc:
            if _is_access_denied(exc):
                raise ReaderError(ACCESS_DENIED_MSG) from exc
            if not _is_com_error(exc):
                raise
        return self._controls.get(control_id, {}).get("value")

    def act(self, snapshot_id, control_id, action, value=None):
        if snapshot_id not in self._seen_snapshots:
            raise ReaderError("unknown snapshot id")
        if snapshot_id != self.snapshot_id:
            raise ReaderError("old snapshot id")
        if control_id not in self._controls:
            raise ReaderError(f"unknown control id '{control_id}'")
        control = self._controls[control_id]
        if action not in control["actions"] and not (
            action == "collapse" and "expand" in control["actions"]
        ):
            raise ReaderError(f"unsupported action '{action}' for '{control_id}'")
        if not control["enabled"]:
            raise ReaderError(f"control '{control_id}' is disabled")
        if control["sensitive"]:
            raise ReaderError(f"control '{control_id}' is a password field")
        if action == "set_value" and value is None:
            raise ReaderError("set_value needs a value")
        if action == "set_value":
            live = self.live_value(control_id)
            if normalise_breaks(live) != normalise_breaks(control.get("value")):
                raise ValueChangedError("value changed on the computer")
        element = self._elements[control_id]
        uia = self._uia
        try:
            if action == "press":
                pattern = _pattern(element, PAT_INVOKE, getattr(uia, "IUIAutomationInvokePattern", None))
                if pattern is None:
                    raise ReaderError("press is not supported")
                pattern.Invoke()
            elif action == "toggle":
                pattern = _pattern(element, PAT_TOGGLE, getattr(uia, "IUIAutomationTogglePattern", None))
                if pattern is None:
                    raise ReaderError("toggle is not supported")
                pattern.Toggle()
            elif action == "select":
                pattern = _pattern(element, PAT_SELECTION_ITEM, getattr(uia, "IUIAutomationSelectionItemPattern", None))
                if pattern is None:
                    raise ReaderError("select is not supported")
                pattern.Select()
            elif action == "expand":
                pattern = _pattern(element, PAT_EXPAND_COLLAPSE, getattr(uia, "IUIAutomationExpandCollapsePattern", None))
                if pattern is None:
                    raise ReaderError("expand is not supported")
                pattern.Expand()
            elif action == "collapse":
                pattern = _pattern(element, PAT_EXPAND_COLLAPSE, getattr(uia, "IUIAutomationExpandCollapsePattern", None))
                if pattern is None:
                    raise ReaderError("collapse is not supported")
                pattern.Collapse()
            elif action == "set_value":
                pattern = _pattern(element, PAT_VALUE, getattr(uia, "IUIAutomationValuePattern", None))
                if pattern is None:
                    raise ReaderError("set_value is not supported")
                pattern.SetValue(str(value))
        except ReaderError:
            raise
        except Exception as exc:
            if _is_access_denied(exc):
                raise ReaderError(ACCESS_DENIED_MSG) from exc
            if not _user32().IsWindow(ctypes.c_void_p(self.handle)):
                raise ReaderError(WINDOW_GONE_MSG) from exc
            raise ReaderError(f"action failed: {_com_error_text(exc)}") from exc


def read_window(
    handle,
    limit=400,
    budget_s=2.0,
    automation=None,
    wait_s=EMPTY_WAIT_S,
    interval_s=EMPTY_RETRY_S,
):
    """Read one window into a Snapshot and remember its session.

    A window that is still loading can report zero controls at first. When the
    read is empty (and not truncated), retry every interval_s for up to wait_s
    before returning the snapshot with its empty_reason.
    """
    session = WindowSession(handle, automation=automation)
    snapshot = session.read(limit=limit, budget_s=budget_s)
    if not snapshot["controls"] and not snapshot["truncated"] and wait_s > 0:
        deadline = time.monotonic() + float(wait_s)
        interval = max(0.001, float(interval_s))
        while time.monotonic() < deadline:
            time.sleep(min(interval, max(0.0, deadline - time.monotonic())))
            snapshot = session.read(limit=limit, budget_s=budget_s)
            if snapshot["controls"] or snapshot["truncated"]:
                break
    for snapshot_id, existing in list(_SESSIONS.items()):
        if existing.handle == session.handle:
            del _SESSIONS[snapshot_id]
    _SESSIONS[snapshot["snapshot_id"]] = session
    return snapshot


def session_for(snapshot_id):
    """The WindowSession that holds the live elements for a snapshot id."""
    return _SESSIONS.get(snapshot_id)
