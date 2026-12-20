Read SPEC.md, docs/build-log/004.review.md and look at docs/screens/004-first-phone-page.png.

A. Truth of displayed text
1. A Text control always shows its current name from the snapshot. The model may only place it, never reword it; write_screen overwrites the label for Text items, cached or not. Test: the model says "Result: 0", the window then shows 15, the screen must say 15.

B. Built-in layout from real positions (pocket/checker.py fallback_screen)
1. Use rects. Controls whose rows overlap vertically by more than half form a row, ordered left to right. Neighbouring rows with the same number of columns (2 to 5) and similar widths form one grid section, so Calculator gets its real number pad order: 7 8 9, 4 5 6, 1 2 3.
2. Text above the controls stays above them. No headings named after control types; leave the heading empty unless a visible text belongs to the group.
3. Window caption buttons (Minimize, Maximize, Restore, Close on the top row of the window) go to a last section "Window". The same for the AI writer: add this rule to the system prompt and enforce it in code after the answer.
4. Everything usable must still be there: check_screen reports nothing missing.

C. Labels
Add `pocket/labels.py`: short signs for names that are exact matches, case-insensitive: Zero-Nine to 0-9, Plus +, Minus −, Multiply by ×, Divide by ÷, Equals =, Decimal separator ".", Percent %, Positive negative ±, Square root √, Square x², Reciprocal 1/x, Backspace ⌫. Only when at least 8 of these names are in the same window, so "Square" in a drawing program stays "Square". The button keeps the full name as aria-label. Confirmation rules always use the real name, never the short one.

D. Page
1. Never break inside a word: use hyphens manual and overflow-wrap normal. If a word doesn't fit, that grid uses fewer columns, measured in the page after layout.
2. The first text with a changing value (a display) is large, right-aligned, and stays visible at the top while scrolling. Choose it by position and by having changed after an action, not by the word "Display".
3. Danger buttons: white with red text and border, not solid red. Primary: solid blue. Equal height within a row.
4. Confirm text in plain words: "Press Close Calculator?" with buttons "Cancel" and "Press it".
5. The technical line at the bottom of the page: "Arranged by AI in 310 ms" or "Standard layout", with the reason in a details element.
6. On load, a 401 is normal before pairing; don't cause it: add GET /api/status, which returns {"paired": bool} without a cookie and nothing else.

Tests for A, B (with rects copied from a 4-column calculator), C and the status call. Run the tests three times and report each real result. Do not commit; do not edit SPEC.md or docs/.
