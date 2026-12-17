# Pocket

Use any Windows program from your phone as a clean phone screen, instead of a tiny copy of the desktop.

## How it works
1. **Reader** lists the real controls of one window through Windows UI Automation (COM, UIA3).
2. **Screen writer**: an open model on Fireworks arranges those controls into a phone screen (JSON only).
3. **Checker** (plain code, not AI) rejects any control the model made up and lists any it left out.
4. **Phone page** shows the screen. A tap goes back to the real control.

## Rules
- The model never sends code or HTML to the phone, only JSON that passes the checker.
- Every item on the phone refers to a real control id from the current snapshot.
- If the model is slow, fails or breaks the rules, a plain built-in layout is used and the page says so.
- Password fields are never read out or sent to the model.
- Controls that look like delete, send, pay or close ask for confirmation on the phone.
- A phone must pair with a one-time code. The server listens on the local network only after the user starts it.
- Programs running as administrator cannot be read. Say so plainly; never ask for admin rights.

## Data shapes
Control: {"id": "c12", "type": "Button", "name": "Seven", "enabled": true, "rect": [x,y,w,h], "actions": ["press"], "value": null, "parent": "c3", "sensitive": false}
Snapshot: {"snapshot_id": "...", "window": {"title": "...", "process": "..."}, "controls": [...], "truncated": false, "read_ms": 0}
Screen: {"snapshot_id": "...", "title": "...", "sections": [{"heading": "...", "layout": "grid|list|row", "columns": 4, "items": [{"control": "c12", "label": "7", "emphasis": "normal|primary|danger"}]}]}
