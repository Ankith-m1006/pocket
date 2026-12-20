# Pocket

Use any Windows program from your phone as a clean phone screen, instead of a tiny copy of the desktop.

## How it works
1. **Reader** lists the real controls of one window through Windows UI Automation (COM, UIA3).
2. **Screen writer**: plain layout rules arrange those controls into a phone screen (JSON only). No model call at runtime (changed 19 Dec 2026).
3. **Checker** (plain code, not AI) rejects any control that is not in the window and adds any usable one that was left out.
4. **Phone page** shows the screen. A tap goes back to the real control.

## Rules
- The phone only gets JSON that passes the checker, never code or HTML from a window.
- Every item on the phone refers to a real control id from the current snapshot.
- Password fields are never read.
- Controls that look like delete, send, pay or close ask for confirmation on the phone.
- A phone must pair with a one-time code. The server listens on the local network only after the user starts it.
- Programs running as administrator cannot be read. Say so plainly; never ask for admin rights.

## Data shapes
Control: {"id": "c12", "type": "Button", "name": "Seven", "enabled": true, "rect": [x,y,w,h], "actions": ["press"], "value": null, "parent": "c3", "sensitive": false}
Snapshot: {"snapshot_id": "...", "window": {"title": "...", "process": "..."}, "controls": [...], "truncated": false, "read_ms": 0}
Screen: {"snapshot_id": "...", "title": "...", "sections": [{"heading": "...", "layout": "grid|list|row", "columns": 4, "items": [{"control": "c12", "label": "7", "emphasis": "normal|primary|danger"}]}]}
