Read SPEC.md and docs/build-log/001.review.md. A real Calculator window gave 0 controls and no error, while all unit tests passed. Fix the cause, not the symptom.

1. `element.CachedChildren` is an IUIAutomationElementArray: use Length and GetElement(i). It is not a Python list, and it can be a null pointer. Look for other places where the code assumes Python objects but gets COM objects. Don't swallow unexpected errors: a programming error must surface, not become "no controls".
2. Make the fakes in tests behave like comtypes objects (arrays with Length and GetElement only, null pointers that are falsy), so the old code would fail the tests.
3. Zero controls: `read_window` returns `"empty_reason"` with a plain sentence, and `check_screen` is not ok for a screen with no items.
4. `needs_confirmation`: match whole words, so "Information" and "Display" don't match, while "Close Calculator", "Delete", "Sign out" and "Log out" do.
5. Remove `_SESSIONS` growth: keep only the newest session per window handle.
6. Add `tests/real/test_calculator.py`, skipped unless POCKET_REAL=1. It opens Calculator, reads it, expects at least 25 controls including "Seven", presses Seven, Plus, Eight, Equals, rereads, expects the display to show 15, and closes only the window it opened. Do not run it yourself; Claude Code runs it on the real desktop.

Run the normal tests and report the real result. Do not commit; do not edit SPEC.md or docs/.
