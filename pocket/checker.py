"""Plain-code checks on screens written by the model, plus a built-in fallback."""

import re
import statistics

from .labels import normalize_name, short_labels

LAYOUTS = {"grid", "list", "row"}
EMPHASIS = {"normal", "primary", "danger"}
MAX_COLUMNS = 5
MAX_LABEL = 40
MAX_ITEMS = 60
HUGE_CONTROL_FACTOR = 2.5
ROW_CENTER_FRACTION = 0.5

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


def _center_y(rect):
    return rect[1] + rect[3] / 2.0


def _same_row(first, second):
    """Two controls share a row only when their vertical centres are close.

    The limit is half the height of the smaller control.
    """
    smaller = min(first[3], second[3])
    return abs(_center_y(first) - _center_y(second)) <= ROW_CENTER_FRACTION * smaller


def _regions(controls):
    """Split controls into side-by-side regions at empty vertical lines.

    A vertical line is empty when no control straddles it and there are
    controls on both sides. The biggest region comes first; side panels follow.
    """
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
    if not positioned:
        return [unpositioned] if unpositioned else []

    def split(entries):
        xs = sorted(
            {entry[2][0] for entry in entries}
            | {entry[2][0] + entry[2][2] for entry in entries}
        )
        for x in xs:
            left = [entry for entry in entries if entry[2][0] + entry[2][2] <= x]
            right = [entry for entry in entries if entry[2][0] >= x]
            if left and right and len(left) + len(right) == len(entries):
                return split(left) + split(right)
        return [entries]

    groups = split(positioned)

    def region_key(group):
        left = min(entry[2][0] for entry in group)
        right = max(entry[2][0] + entry[2][2] for entry in group)
        top = min(entry[2][1] for entry in group)
        bottom = max(entry[2][1] + entry[2][3] for entry in group)
        area = (right - left) * (bottom - top)
        return (-area, -len(group), left, top)

    groups.sort(key=region_key)
    result = [[entry[1] for entry in group] for group in groups]
    if unpositioned:
        result[0].extend(unpositioned)
    return result


def _rows(controls):
    """Group controls into visual rows by their rects, top to bottom.

    Returns (rows, loose). A row is a list of (control, rect). Controls more
    than 2.5 times as tall as the median control are not in any row: they come
    back in loose with their rect, as do controls without a usable rect.
    """
    positioned = []
    unpositioned = []
    for index, control in enumerate(controls):
        if not isinstance(control, dict):
            continue
        rect = _rect_values(control)
        if rect is None:
            unpositioned.append((control, None))
        else:
            positioned.append((index, control, rect))

    heights = [entry[2][3] for entry in positioned]
    median_height = statistics.median(heights) if heights else 0.0
    normal = []
    tall = []
    for entry in positioned:
        if median_height > 0 and entry[2][3] > HUGE_CONTROL_FACTOR * median_height:
            tall.append(entry)
        else:
            normal.append(entry)
    normal.sort(key=lambda entry: (entry[2][1], entry[2][0], entry[0]))

    rows = []
    for index, control, rect in normal:
        matched = None
        for row in reversed(rows):
            if all(_same_row(rect, member[2]) for member in row):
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
    loose = [(entry[1], entry[2]) for entry in tall] + unpositioned
    loose.sort(
        key=lambda pair: (
            pair[1][1] if pair[1] is not None else float("inf"),
            pair[1][0] if pair[1] is not None else float("inf"),
        )
    )
    return result, loose


def _row_width(row):
    left = min(rect[0] for _, rect in row)
    right = max(rect[0] + rect[2] for _, rect in row)
    return right - left


def _similar_width(first, second):
    wider = max(first, second)
    if wider <= 0:
        return True
    return abs(first - second) <= 0.25 * wider


def _is_caption_name(name):
    """True for Minimize, Maximize, Restore or Close, with or without a title.

    Real UIA names include the window title: "Minimize Calculator",
    "Restore Calculator", "Close Calculator". Exact-name matching missed them.
    """
    normalized = normalize_name(name)
    if normalized in CAPTION_NAMES:
        return True
    first = normalized.split(" ", 1)[0]
    return first in CAPTION_NAMES


def caption_controls(controls):
    """Caption buttons on the window's top row, left to right."""
    rows, _ = _rows(controls)
    if not rows:
        return []
    return [
        control
        for control, _ in rows[0]
        if _is_caption_name(control.get("name"))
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


def _region_blocks(rows, loose):
    """Rows and loose controls as one top-to-bottom list."""
    blocks = []
    for row in rows:
        top = min(rect[1] for _, rect in row)
        left = min(rect[0] for _, rect in row)
        blocks.append((top, left, 0, "row", row))
    for control, rect in loose:
        if rect is None:
            blocks.append((float("inf"), float("inf"), 1, "single", (control, None)))
        else:
            blocks.append((rect[1], rect[0], 1, "single", (control, rect)))
    blocks.sort(key=lambda block: (block[0], block[1], block[2]))
    return [(block[3], block[4]) for block in blocks]


def _region_sections(region_controls, make_item, caption_ids):
    controls = [
        control
        for control in region_controls
        if control.get("id") not in caption_ids
    ]
    rows, loose = _rows(controls)
    # Enabled controls may come before disabled ones inside their own section.
    rows = [
        sorted(
            row,
            key=lambda pair: 0 if pair[0].get("enabled", True) else 1,
        )
        for row in rows
    ]
    blocks = _region_blocks(rows, loose)
    sections = []
    index = 0
    while index < len(blocks):
        kind, payload = blocks[index]
        if kind == "row":
            row = payload
            count = len(row)
            if 2 <= count <= MAX_COLUMNS:
                width = _row_width(row)
                run = [row]
                next_index = index + 1
                while next_index < len(blocks):
                    next_kind, candidate = blocks[next_index]
                    if next_kind != "row":
                        break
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
        else:
            control, _ = payload
            items = [make_item(control)]
            _append_sections(sections, "", "list", 1, items)
            index += 1
    return sections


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

    caption = caption_controls(controls)
    caption_ids = {control.get("id") for control in caption}

    sections = []
    for region in _regions(controls):
        sections.extend(_region_sections(region, make_item, caption_ids))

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
