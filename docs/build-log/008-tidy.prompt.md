Small layout fixes, seen on the real programs. Work only in pocket/writer.py, pocket/checker.py, pocket/server.py, pocket/display.py and one new file tests/test_review_008.py (update an older test only if it contradicts this). Use tests/fixtures/charmap.json and notepad.json ([idle, menu open]); do not edit them. Finish within about 5 minutes: few, direct edits.

1. A Document with set_value is the first section, then the rest.
2. Pack buttons: a row of more than 5 buttons, or consecutive rows holding one button each, becomes one grid of 3 columns when every label is 16 characters or fewer. Only Button/MenuItem/Hyperlink/CheckBox; order stays. Calculator's layout must not change.
3. Drop a Text whose name equals the name of an Edit or ComboBox in the window ("Font :", "Characters to copy :"). Drop a Button whose parent is a ComboBox (its "Open"/"Close" arrow); check_screen must not count these arrow buttons as missing.
4. Choices: "Close menu" is the first item. The server remembers the open menu per window (the previous snapshot and expanded control), so Choices also stays first after Refresh, until its items are gone or collapse is used. When the phone selects a ListItem from an opened ComboBox, the server also collapses that ComboBox before reading the window again, so the list is gone.
5. Never pin a display in a window that has a Document.

Do not open real programs, do not edit SPEC.md or docs/, do not commit. Run only .venv\Scripts\python.exe -m pytest -q at the end and report the real result.
