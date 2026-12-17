"""Plain-code checks on screens written by the model, plus a built-in fallback."""

import re

from .labels import normalize_name, short_labels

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

CAPTION_NAMES = {"minimize", "maximize", "restore", "close"}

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


def _rect_values(control):
    rect = control.get("rect")
    if not isinstance(rect, (list, tuple)) or len(rect) < 4:
        return None
    try:
        x, y, width, height = (float(rect[index]) for index in range(4))
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return (x, y, width, height)


def _same_row(first, second):
    """True when two rects overlap vertically by more than half a row."""
    first_top, first_bottom = first[1], first[1] + first[3]
    second_top, second_bottom = second[1], second[1] + second[3]
    overlap = min(first_bottom, second_bottom) - max(first_top, second_top)
    return overlap > 0.5 * min(first[3], second[3])


def _rows(controls):
    """Group controls into visual rows by their rects, top to bottom."""
    positioned = []
    unpositioned = []
    for index, control in enumerate(controls):
        if not isinstance(control, dict):
            continue
        rect = _rect_values(control)
        if rect is None:
            unpositioned.append(control)
        else:
            positioned.append((index, control, rect))
    positioned.sort(key=lambda entry: (entry[2][1], entry[2][0], entry[0]))

    rows = []
    for index, control, rect in positioned:
        matched = None
        for row in reversed(rows):
            if _same_row(rect, row[0][2]):
                matched = row
                break
        if matched is None:
            rows.append([(index, control, rect)])
        else:
            matched.append((index, control, rect))

    result = []
    for row in rows:
        row.sort(key=lambda entry: (entry[2][0], entry[2][1], entry[0]))
        result.append([(entry[1], entry[2]) for entry in row])
    result.sort(
        key=lambda row: (
            min(rect[1] for _, rect in row),
            min(rect[0] for _, rect in row),
        )
    )
    return result, unpositioned


def _row_width(row):
    left = min(rect[0] for _, rect in row)
    right = max(rect[0] + rect[2] for _, rect in row)
    return right - left


def _similar_width(first, second):
    wider = max(first, second)
    if wider <= 0:
        return True
    return abs(first - second) <= 0.25 * wider


def caption_controls(controls):
    """Caption buttons on the window's top row, left to right."""
    rows, _ = _rows(controls)
    if not rows:
        return []
    return [
        control
        for control, _ in rows[0]
        if normalize_name(control.get("name")) in CAPTION_NAMES
    ]


def caption_control_ids(snapshot):
    """Ids of the window caption buttons in this snapshot."""
    controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    return {
        control.get("id")
        for control in caption_controls(controls)
        if control.get("id") is not None
    }


def _append_sections(sections, heading, layout, columns, items):
    for start in range(0, len(items), MAX_ITEMS):
        chunk = items[start : start + MAX_ITEMS]
        if chunk:
            sections.append(
                {
                    "heading": heading,
                    "layout": layout,
                    "columns": columns,
                    "items": chunk,
                }
            )


def fallback_screen(snapshot):
    """A valid plain screen built from the controls' real positions."""
    controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    signs = short_labels(controls)

    def make_item(control):
        return {
            "control": control["id"],
            "label": signs.get(control["id"]) or _label(control),
            "emphasis": "danger" if needs_confirmation(control) else "normal",
        }

    rows, unpositioned = _rows(controls)
    caption = caption_controls(controls)
    caption_ids = {control.get("id") for control in caption}
    if caption_ids:
        rows = [
            [(control, rect) for control, rect in row if control.get("id") not in caption_ids]
            for row in rows
        ]
        rows = [row for row in rows if row]

    sections = []
    index = 0
    while index < len(rows):
        row = rows[index]
        count = len(row)
        if 2 <= count <= MAX_COLUMNS:
            width = _row_width(row)
            run = [row]
            next_index = index + 1
            while next_index < len(rows):
                candidate = rows[next_index]
                if len(candidate) != count:
                    break
                if not _similar_width(width, _row_width(candidate)):
                    break
                run.append(candidate)
                next_index += 1
            items = [
                make_item(control)
                for run_row in run
                for control, _ in run_row
            ]
            _append_sections(sections, "", "grid", count, items)
            index = next_index
        else:
            items = [make_item(control) for control, _ in row]
            _append_sections(sections, "", "list", 1, items)
            index += 1

    if unpositioned:
        items = [make_item(control) for control in unpositioned]
        _append_sections(sections, "", "list", 1, items)

    if caption:
        items = [make_item(control) for control in caption]
        columns = min(MAX_COLUMNS, max(1, len(items)))
        _append_sections(sections, "Window", "row", columns, items)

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
