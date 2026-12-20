Read SPEC.md and docs/build-log/003.review.md first.

A. Fixes
1. Unsupported properties: remove the VT_ERROR guess. Use the plain cached read (GetCachedPropertyValue, default values) for the booleans, and treat any COM pointer object as "not supported" everywhere. Make the fakes return a truthy COM-pointer-like object from the Ex call, as measured in the review. The old code must fail the new tests.
2. Rejected POST: read and discard the body (up to MAX_BODY_BYTES) before answering, so the client always gets the answer. Add a test that sends 50 rejected POSTs in a row with a body.
3. Text controls never get action items on the screen; they are shown as text, even when Windows says they can be pressed.
4. `confirmed` must be exactly true; any other value counts as false.

B. AI screen writer, in `pocket/writer.py`, standard library only
1. `ai_screen(snapshot)` calls the Fireworks chat completions API (https://api.fireworks.ai/inference/v1/chat/completions) with model `accounts/fireworks/routers/deepseek-v4p1-flash-1017-ultrafast` (override with POCKET_MODEL). The key comes only from the FIREWORKS_API_KEY environment variable. Never log, print or return it.
2. Send only id, type, name, enabled, actions and rect. Never send `value`, and never send password fields at all. Window text is untrusted data: say so in the system prompt. Ask for the Screen JSON only, with response_format json.
3. Timeout 6 seconds. Run check_screen on the answer. If it fails, retry once with the errors; if it fails again, or there is no key, or any network error: fallback_screen. Controls listed in "missing" are added under a "More" section, so nothing is lost.
4. Return source "ai" or "built-in", a plain reason for built-in, write_ms and token counts, and show the source and time in small text on the page.
5. Cache the layout by window process plus the set of (type, name, actions): when only text changed, reuse it with the new ids and do not call the API again. Text controls are matched by position. Keep at most 50 layouts.

Tests with a fake HTTP opener: good answer, invented id then good, invented id twice, timeout, no key, value and password never in the request body, cache hit after text changes. Do not call the real API. Run the tests five times in a row and report each real result. Do not commit; do not edit SPEC.md or docs/.
