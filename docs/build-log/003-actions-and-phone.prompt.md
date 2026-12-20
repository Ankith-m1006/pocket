Read SPEC.md and docs/build-log/002.review.md first.

A. Fix the reader
1. Every control claims all five actions. Find out why (GetCachedPropertyValueEx with ignoreDefault=True returns a "not supported" COM object, which is truthy in Python) and make every property read handle it, including IsPassword, IsOffscreen and Value. Set_value also needs the value not to be read-only. Add fakes that return such an object; the old code must fail the tests.
2. `read_window` waits up to 2 seconds for content when a window is empty, rereading every 200 ms, before it returns empty_reason.
3. "Clear" and "Clear entry" don't need confirmation; "Clear history" and "Clear all ..." do.

B. Server and phone page (standard library only)
1. `pocket/server.py`: ThreadingHTTPServer. UI Automation objects must be created and used on ONE worker thread; requests go to it through a queue.
2. `python -m pocket serve [--port 8765] [--lan]`: localhost by default; `--lan` listens on the local network. Prints the address and a 6-digit one-time pairing code.
3. Pairing: POST /api/pair with the code gives a random token in an HttpOnly, SameSite=Strict cookie. The code works once; 5 wrong tries lock pairing until restart. Every other /api call needs the cookie. Check the Host header and, for POST, the Origin. No CORS headers.
4. API: GET /api/windows, GET /api/screen?handle=..., POST /api/act {snapshot_id, control, action, value, confirmed}. The server, not the page, enforces needs_confirmation (409 "confirm"). After an action, return the new screen.
5. Screens come from `pocket/writer.py`: `write_screen(snapshot)` uses fallback_screen for now and says `"source": "built-in"`. The AI writer comes next; leave one clear function for it.
6. `pocket/static/index.html`, one file, no external requests: pair, choose a window, use it. Plain white, large touch targets (44 px or more), works at 360 px wide, dark mode by system setting. Use textContent only, never innerHTML with window text. Show text controls as readable text, not buttons. Confirm dialog inside the page, not window.confirm. Clear messages when the window is gone or the snapshot is old.

Tests for pairing, lockout, missing cookie, wrong Host and Origin, confirmation, and an act on an old snapshot, using a fake session. Run the tests and report the real result. Don't open real programs or a real network port beyond localhost. Do not commit; do not edit SPEC.md or docs/.
