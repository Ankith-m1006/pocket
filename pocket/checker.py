"""Plain-code checks on screens written by the model, plus a built-in fallback."""

import re

LAYOUTS = {"grid", "list", "row"}
EMPHASIS = {"normal", "primary", "danger"}
MAX_COLUMNS = 5
MAX_LABEL = 40
MAX_ITEMS = 60

CONFIRM_WORDS = (
    "delete",
    "remove",
    "uninstall",
    "erase",
    "clear",
    "reset",
    "discard",
    "send",
    "submit",
    "pay",
    "payment",
    "purchase",
    "buy",
    "checkout",
    "close",
    "quit",
    "exit",
    "sign out",
    "signout",
    "log out",
    "logout",
    "disconnect",
    "shut down",
    "shutdown",
    "restart",
    "format",
)

GRID_TYPES = {"Button", "CheckBox", "RadioButton"}

# Calculator's "Clear" and "Clear entry" are ordinary edits, not destructive.
SAFE_NAMES = {"clear", "clear entry"}


def _confirm_pattern():
    parts = []
    for word in sorted(CONFIRM_WORDS, key=len, reverse=True):
        parts.append(r"\s+".join(re.escape(part) for part in word.split()))
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b", re.IGNORECASE)


_CONFIRM_RE = _confirm_pattern()


def check_screen(snapshot, screen):
    """Return {"ok", "errors", "missing"} for a screen against its snapshot."""
    errors = []
    controls = snapshot.get("controls", [])
    known = {c["id"]: c for c in controls}

    if screen.get("snapshot_id") != snapshot.get("snapshot_id"):
        errors.append("wrong snapshot_id")

    used = []
    item_count = 0
    for number, section in enumerate(screen.get("sections", []), 1):
        layout = section.get("layout")
        if layout not in LAYOUTS:
            errors.append(f"unknown layout {layout!r} in section {number}")
        columns = section.get("columns")
        if (
            not isinstance(columns, int)
            or isinstance(columns, bool)
            or not 1 <= columns <= MAX_COLUMNS
        ):
            errors.append(f"columns {columns!r} outside 1-5 in section {number}")
        items = section.get("items", [])
        item_count += len(items)
        if len(items) > MAX_ITEMS:
            errors.append(f"more than 60 items in section {number}")
        for item in items:
            control_id = item.get("control")
            if control_id not in known:
                errors.append(f"invented id {control_id!r}")
            used.append(control_id)
            emphasis = item.get("emphasis")
            if emphasis not in EMPHASIS:
                errors.append(f"unknown emphasis {emphasis!r}")
            label = item.get("label")
            if not isinstance(label, str):
                errors.append(f"label for {control_id!r} must be text")
            elif len(label) > MAX_LABEL:
                errors.append(f"label over 40 characters for {control_id!r}")

    seen = set()
    for control_id in used:
        if control_id in seen:
            errors.append(f"duplicate id {control_id!r}")
        seen.add(control_id)

    if item_count == 0:
        errors.append("screen has no items")

    missing = [
        c["id"]
        for c in controls
        if c.get("enabled") and c.get("actions") and c["id"] not in seen
    ]
    return {"ok": not errors, "errors": errors, "missing": missing}


def _label(control):
    text = control.get("name") or ""
    if not text and not control.get("sensitive"):
        text = str(control.get("value") or "")
    if not text:
        text = control.get("type") or "Control"
    if len(text) > MAX_LABEL:
        text = text[: MAX_LABEL - 3] + "..."
    return text


def _order(control):
    rect = control.get("rect")
    if not rect or len(rect) < 2:
        return (float("inf"), float("inf"))
    return (rect[1], rect[0])


def fallback_screen(snapshot):
    """A valid plain screen built with no AI, grouped by control type."""
    groups = {}
    for control in snapshot.get("controls", []):
        groups.setdefault(control.get("type") or "Control", []).append(control)

    sections = []
    for control_type, items in groups.items():
        items = sorted(items, key=_order)
        layout = "grid" if control_type in GRID_TYPES else "list"
        columns = 4 if layout == "grid" else 1
        for start in range(0, len(items), MAX_ITEMS):
            chunk = items[start : start + MAX_ITEMS]
            sections.append(
                {
                    "heading": control_type,
                    "layout": layout,
                    "columns": columns,
                    "items": [
                        {
                            "control": c["id"],
                            "label": _label(c),
                            "emphasis": "danger" if needs_confirmation(c) else "normal",
                        }
                        for c in chunk
                    ],
                }
            )
    return {
        "snapshot_id": snapshot.get("snapshot_id"),
        "title": (snapshot.get("window") or {}).get("title") or "",
        "sections": sections,
    }


def needs_confirmation(control):
    """True when a control's name looks like delete, send, pay, close and similar."""
    name = str(control.get("name") or "")
    normalized = " ".join(name.casefold().split())
    if normalized in SAFE_NAMES:
        return False
    return bool(_CONFIRM_RE.search(name))
