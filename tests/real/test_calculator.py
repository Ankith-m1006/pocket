"""Real desktop check: read and use Windows Calculator.

Skipped unless POCKET_REAL=1. This opens a new Calculator window and closes
only that window when it is done.
"""

import ctypes
import os
import re
import subprocess
import time

import pytest

from pocket import list_windows, read_window, session_for


pytestmark = pytest.mark.skipif(
    os.environ.get("POCKET_REAL") != "1",
    reason="set POCKET_REAL=1 to run against the real desktop",
)

WM_CLOSE = 0x0010


def _is_calculator(window):
    process = (window.get("process") or "").lower()
    title = (window.get("title") or "").lower()
    return "calc" in process or "calculator" in title


def _open_calculator(before_handles, timeout=20.0):
    subprocess.Popen(["calc.exe"])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for window in list_windows():
            if window["handle"] not in before_handles and _is_calculator(window):
                return window["handle"]
        time.sleep(0.2)
    pytest.fail("Calculator window did not open")


def _close_window(handle, timeout=5.0):
    user32 = ctypes.windll.user32
    hwnd = ctypes.c_void_p(handle)
    if not user32.IsWindow(hwnd):
        return
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not user32.IsWindow(hwnd):
            return
        time.sleep(0.1)


def _pressable(controls, name):
    matches = [
        control
        for control in controls
        if (control.get("name") or "").casefold() == name.casefold()
        and control.get("enabled")
        and "press" in (control.get("actions") or [])
    ]
    assert matches, f"Calculator has no enabled pressable {name!r} control"
    return matches[0]


def _display_shows(snapshot, expected):
    number = re.compile(rf"(?<!\d){re.escape(expected)}(?!\d)")
    for control in snapshot.get("controls", []):
        name = str(control.get("name") or "")
        value = str(control.get("value") or "")
        text = f"{name} {value}"
        is_display = "display" in name.casefold() or control.get("type") in ("Text", "Edit")
        if is_display and number.search(text):
            return True
    return False


def test_calculator_reads_and_calculates():
    before = {window["handle"] for window in list_windows()}
    handle = None
    try:
        handle = _open_calculator(before)

        snapshot = read_window(handle, limit=400, budget_s=5.0)
        assert len(snapshot["controls"]) >= 25
        names = {control.get("name") for control in snapshot["controls"]}
        assert "Seven" in names

        session = session_for(snapshot["snapshot_id"])
        assert session is not None
        for name in ("Seven", "Plus", "Eight", "Equals"):
            control = _pressable(snapshot["controls"], name)
            session.act(snapshot["snapshot_id"], control["id"], "press")
            time.sleep(0.1)

        deadline = time.monotonic() + 5.0
        latest = None
        while time.monotonic() < deadline:
            latest = read_window(handle, limit=400, budget_s=5.0)
            if _display_shows(latest, "15"):
                break
            time.sleep(0.2)

        assert latest is not None
        assert _display_shows(latest, "15"), "Calculator display did not show 15"
    finally:
        if handle is not None:
            _close_window(handle)
