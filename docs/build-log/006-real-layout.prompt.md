Read docs/build-log/005.review.md and docs/screens/005-number-pad.png. tests/fixtures/calculator.json is a list of real snapshots of a wide Calculator window: six while idle, then after pressing Seven, then after Plus. Use it in the tests; do not edit it.

1. Rows: two controls share a row only if their vertical centres are within half the height of the SMALLER one. A control more than 2.5 times as tall as the median control starts no row and joins none.
2. Regions: before making rows, split the window into side-by-side regions when an empty vertical line separates them (in the fixture: the history panel, x >= 1216). Biggest region first, side panels after it.
3. Expected from the fixture, as tests: a 4-column grid with exactly % / Clear entry / Clear / ⌫, 1/x / x² / √ / ÷, 7 8 9 ×, 4 5 6 −, 1 2 3 +, ± 0 . =; the five memory buttons in one row section; the display text before the number pad; Minimize, Restore and Close last, in "Window". Find out why caption detection misses them.
4. Long names like "There's no history yet. History" keep the full name, but a disabled control may go after the enabled ones in its own section.
5. Pinned display: match Text controls between two snapshots by position (nearest rect of the same type), not by id. The display is the text with the largest height among those whose name changed after an action. In the fixture this must be "Display is 7". Put this choice in Python (`pocket/display.py`), return `display_control` in the act response, and let the page only show it. A long display shrinks to fit 360 px and never runs off the screen; it doesn't cover the buttons when scrolling.
6. The header repeats the title twice on the page: show it once.

Run the tests three times and report each real result. Do not commit; do not edit SPEC.md or docs/.
