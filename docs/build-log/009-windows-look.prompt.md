Ankith tried Pocket on a real phone: everything worked, but each program should look like it does in Windows 11. Keep touch targets at least 44 px, no sideways page scroll at 360 px, and all pairing, confirm, changed-text, Choices and checker behaviour. General rules by role and position, no per-program pages. Fixtures in tests/fixtures are real; do not edit them.

A. Python (checker.py/writer.py/server.py). Every section gets "role"; check_screen rejects an unknown role (missing = "body"). Sections stay in real top-to-bottom order; undo "Document first" from 008.
- titlebar (first): caption buttons and the System menu item. It replaces the "Window" section at the end.
- tabs: TabItems plus buttons on the same row (Close Tab, Add New Tab).
- toolbar: a row with more than 5 controls, or a row of MenuItems; one section, real left-to-right order, not a grid.
- document: the Document. status: the Text controls in the bottom row(s) below a Document, one section.
- keypad: button grids of 3 or more rows and 3 to 5 columns. choices: the open menu.
- side: side-by-side regions after the biggest (Calculator's history). body: the rest; controls that share a row in Windows stay in one section with layout "row", also Edit or ComboBox with its Label and buttons (Character Map: "Characters to copy :" [box] [Select] [Copy]; "Font :" [box]).
- API screen/act responses get "theme": {"dark": bool, "accent": "#rrggbb"} from HKCU (Themes\Personalize AppsUseLightTheme; DWM AccentColor is ABGR), read with winreg, safe defaults light and #0067c0.

B. Page (static/index.html). Each section element has data-role="...". Fluent look: font "Segoe UI Variable","Segoe UI",system-ui; dark window #202020, controls #323232, digits #3b3b3b, light window #f3f3f3, controls #fbfbfb, digits #ffffff; radius 4 px keys, 8 px window; subtle 1 px borders. Accent via a CSS variable with black or white text, whichever contrasts more.
- Pocket's own bar is one slim row: "‹ Windows" and "↻ Refresh". Below it the program is drawn as one window.
- titlebar: title left (one line, ellipsis), on the right icon buttons ─, ▢ or ❐, ✕ (System is a small ⋮ on the left). Close has the normal confirm.
- tabs: one strip that scrolls sideways inside itself, selected tab highlighted and scrolled into view; Close Tab is ×, Add New Tab is +.
- toolbar: one flat strip that scrolls inside itself. Bold, Italic, Strikethrough show as styled B, I, S. Others keep their text.
- document: textarea without a visible label, about 45vh high, then "Set text" in accent. status: one small muted line that scrolls inside itself.
- keypad: 2 px gaps, keys at least 52 px high, digit keys in the digit colour, "Equals" in accent. Memory row flat.
- When short calculator signs are in use: the pinned display is right-aligned, large, without the words "Display is "; "Expression is ..." is a small right-aligned line above it without those words. Show the display from the first load, not only after a press. Keep full names for screen readers.
- side: a closed <details> named "More".
- icon-only buttons keep the full control name as aria-label. Confirm dialog and messages use the same look.

Work only in pocket/ and tests/ (new tests in tests/test_review_009.py; change older tests only where this contradicts them). Few, direct edits; aim for 8 minutes. Do not open real programs, edit docs/ or SPEC.md, or commit. At the end run .venv\Scripts\python.exe -m pytest -q and report the real result.
