Read SPEC.md first. Build the first part of Pocket: the reader and the checker. Python 3, package folder `pocket/`, tests in `tests/`. Only dependencies: comtypes (runtime), pytest (tests). Use `.venv/Scripts/python`. Keep the code small and plain.

1. `pocket/reader.py`
   - Use the native COM UI Automation client (UIAutomationCore through comtypes, CUIAutomation8, falling back to CUIAutomation). Not the old .NET client.
   - `list_windows()` returns visible top-level windows: handle, title, process name.
   - `read_window(handle, limit=400, budget_s=2.0)` returns a Snapshot as in SPEC.md. Use a CacheRequest so properties come in bulk. Stop at the limit or time budget and set `truncated`.
   - Keep controls a person can use or read: Button, CheckBox, RadioButton, ComboBox, Edit, Document, Hyperlink, ListItem, MenuItem, TabItem, TreeItem, Slider, Text. Skip offscreen and empty ones.
   - `actions` comes from the patterns that are really supported: press (Invoke), toggle, select, expand, set_value.
   - Password fields (IsPassword): sensitive=true, value=null, never read.
   - Keep the live element for each id inside a `WindowSession`, so `session.act(snapshot_id, control_id, action, value=None)` acts on the real control. Refuse unknown ids, an old snapshot id, unsupported actions, disabled controls, and sensitive fields.
   - Plain errors: window is gone; access denied (program runs as administrator).
2. `pocket/checker.py`
   - `check_screen(snapshot, screen)` returns {"ok", "errors", "missing"}. Errors: invented ids, duplicate ids, wrong snapshot_id, unknown layout or emphasis, columns outside 1-5, labels over 40 characters, more than 60 items per section. `missing` lists usable enabled controls that were left out.
   - `fallback_screen(snapshot)` makes a valid plain screen with no AI, grouped by control type and keeping left-to-right, top-to-bottom order. It must always pass `check_screen` with nothing missing.
   - `needs_confirmation(control)` for names that mean delete, send, pay, close and similar.
3. `python -m pocket list` and `python -m pocket read <handle>` print JSON.

Tests: everything in checker.py, and reader logic with fake elements. Do not open, close or press anything in real programs. Run the tests and report the real result. Do not commit; do not edit SPEC.md or docs/.
