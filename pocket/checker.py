"""Plain-code checks on screens, plus a built-in layout fallback."""

import re
import statistics

from .labels import (
    caption_label,
    normalize_name,
    short_labels,
    strip_shortcut_hint,
)

LAYOUTS = {"grid", "list", "row"}
SECTION_ROLES = {
    "titlebar",
    "tabs",
    "toolbar",
    "document",
    "status",
    "keypad",
    "choices",
    "side",
    "body",
}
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
PACK_TYPES = {"Button", "MenuItem", "Hyperlink", "CheckBox"}
PACK_COLUMNS = 3
PACK_MAX_LABEL = 16

FULL_WIDTH_TYPES = {"Document", "Edit", "ComboBox"}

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
    ignored = _ignored_control_ids(controls)

    if screen.get("snapshot_id") != snapshot.get("snapshot_id"):
        errors.append("wrong snapshot_id")

    used = []
    item_count = 0
    for number, section in enumerate(screen.get("sections", []), 1):
        role = section.get("role") or "body"
        if role not in SECTION_ROLES:
            errors.append(f"unknown role {role!r} in section {number}")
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
            elif len(label) > MAX_LABEL and not _label_is_value(
                known.get(control_id), label
            ):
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
        and c["id"] not in ignored
    ]
    return {"ok": not errors, "errors": errors, "missing": missing}


def _label(control):
    name = strip_shortcut_hint(control.get("name") or "")
    if name:
        text = name
        from_value = False
    else:
        value = "" if control.get("sensitive") else str(control.get("value") or "")
        if value:
            text = value
            from_value = True
        else:
            text = control.get("type") or "Control"
            from_value = False
    if not from_value and len(text) > MAX_LABEL:
        text = text[: MAX_LABEL - 3] + "..."
    return text


def _label_is_value(control, label):
    """True when a label is a control's full value (values are never shortened)."""
    if not isinstance(control, dict) or control.get("sensitive"):
        return False
    value = str(control.get("value") or "")
    return bool(value) and label == value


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


_NOT_TITLE_SUFFIXES = {
    "tab",
    "tabs",
    "window",
    "windows",
    "document",
    "file",
    "menu",
    "all",
    "page",
}


def _is_caption_name(name, title=None):
    """True for Minimize, Maximize, Restore or Close, with or without a title.

    Real UIA names include the window title: "Minimize Calculator",
    "Restore Calculator", "Close Calculator". Other buttons such as
    "Close Tab" must not be mistaken for a caption.
    """
    normalized = normalize_name(name)
    if normalized in CAPTION_NAMES:
        return True
    parts = normalized.split(" ", 1)
    if len(parts) != 2 or parts[0] not in CAPTION_NAMES:
        return False
    rest = parts[1]
    if title is not None:
        wanted = normalize_name(title)
        return bool(wanted) and (rest == wanted or wanted.endswith(rest))
    return rest not in _NOT_TITLE_SUFFIXES


def caption_controls(controls, title=None):
    """Caption buttons on the window's top row, left to right."""
    rows, _ = _rows(controls)
    if not rows:
        return []
    return [
        control
        for control, _ in rows[0]
        if _is_caption_name(control.get("name"), title)
    ]


def caption_control_ids(snapshot):
    """Ids of the window caption buttons in this snapshot."""
    controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    title = (snapshot.get("window") or {}).get("title")
    return {
        control.get("id")
        for control in caption_controls(controls, title)
        if control.get("id") is not None
    }


def _is_system_menu(control):
    return (
        str(control.get("type") or "") == "MenuItem"
        and normalize_name(control.get("name")) == "system"
    )


def _xy(control):
    rect = _rect_values(control)
    if rect is None:
        return (float("inf"), float("inf"))
    return (rect[0], rect[1])


def _position(control):
    rect = _rect_values(control)
    if rect is None:
        return (float("inf"), float("inf"))
    return (rect[1], rect[0])


def window_controls(controls, title=None):
    """Window caption buttons plus the System menu item, left to right."""
    items = []
    seen = set()
    for control in list(caption_controls(controls, title)) + [
        control
        for control in controls
        if isinstance(control, dict) and _is_system_menu(control)
    ]:
        key = control.get("id")
        if key is not None and key in seen:
            continue
        if key is not None:
            seen.add(key)
        items.append(control)
    items.sort(key=_xy)
    return items


def window_control_ids(snapshot):
    """Ids of caption buttons and the System menu item in this snapshot."""
    controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    title = (snapshot.get("window") or {}).get("title")
    return {
        control.get("id")
        for control in window_controls(controls, title)
        if control.get("id") is not None
    }


def _ignored_control_ids(controls):
    """Ids of controls that are deliberately not shown in the layout."""
    by_id = {
        control.get("id"): control
        for control in controls
        if control.get("id") is not None
    }
    ignored = set()
    for control in controls:
        if not isinstance(control, dict) or control.get("id") is None:
            continue
        parent = by_id.get(control.get("parent"))
        if (
            str(control.get("type") or "") == "Button"
            and parent is not None
            and str(parent.get("type") or "") == "ComboBox"
        ):
            ignored.add(control["id"])
    return ignored


def _drop_child_text(controls):
    """Drop a Text whose parent TabItem/Button/ListItem/MenuItem has its words."""
    by_id = {
        control.get("id"): control
        for control in controls
        if control.get("id") is not None
    }
    kept = []
    for control in controls:
        if str(control.get("type") or "") == "Text":
            parent = by_id.get(control.get("parent"))
            if parent is not None and str(parent.get("type") or "") in {
                "TabItem",
                "Button",
                "ListItem",
                "MenuItem",
            }:
                words = normalize_name(control.get("name"))
                parent_words = normalize_name(parent.get("name"))
                if words and words in parent_words:
                    continue
        kept.append(control)
    return kept


def _append_sections(sections, heading, layout, columns, items, role="body"):
    for start in range(0, len(items), MAX_ITEMS):
        chunk = items[start : start + MAX_ITEMS]
        if chunk:
            sections.append(
                {
                    "heading": heading,
                    "role": role,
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


def _packed_button_groups(controls, make_item):
    """Groups of short button-like controls that become a three-column grid."""
    rows, _ = _rows(controls)

    def packable(row):
        return all(
            str(control.get("type") or "") in PACK_TYPES
            and len(make_item(control)["label"]) <= PACK_MAX_LABEL
            for control, _ in row
        )

    groups = []
    index = 0
    while index < len(rows):
        row = rows[index]
        if packable(row) and len(row) > MAX_COLUMNS:
            groups.append([control for control, _ in row])
            index += 1
            continue
        if (
            packable(row)
            and len(row) == 1
            and index + 1 < len(rows)
            and len(rows[index + 1]) == 1
            and packable(rows[index + 1])
        ):
            group = [row[0][0]]
            index += 1
            while index < len(rows):
                candidate = rows[index]
                if len(candidate) != 1 or not packable(candidate):
                    break
                group.append(candidate[0][0])
                index += 1
            groups.append(group)
            continue
        index += 1
    return groups


def _region_sections(region_controls, make_item, caption_ids):
    controls = [
        control
        for control in region_controls
        if control.get("id") not in caption_ids
    ]
    full_width = [
        control
        for control in controls
        if str(control.get("type") or "") in FULL_WIDTH_TYPES
    ]
    normal = [
        control
        for control in controls
        if str(control.get("type") or "") not in FULL_WIDTH_TYPES
    ]
    rows, loose = _rows(normal)
    for control in full_width:
        loose.append((control, _rect_values(control)))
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


def _row_top(row):
    return min(rect[1] for _, rect in row)


def _row_is_toolbar(row):
    if len(row) > 5:
        return all(
            str(control.get("type") or "")
            in {"Button", "MenuItem", "Hyperlink", "CheckBox", "RadioButton"}
            for control, _ in row
        )
    return bool(row) and all(
        str(control.get("type") or "") == "MenuItem" for control, _ in row
    )


def _keypad_groups(rows):
    """Runs of at least three button rows with 3-5 similar columns."""
    groups = []
    index = 0
    while index < len(rows):
        row = rows[index]
        count = len(row)
        if not (
            3 <= count <= 5
            and all(str(c.get("type") or "") == "Button" for c, _ in row)
        ):
            index += 1
            continue
        width = _row_width(row)
        run = [row]
        next_index = index + 1
        while next_index < len(rows):
            candidate = rows[next_index]
            if (
                len(candidate) != count
                or not all(
                    str(c.get("type") or "") == "Button"
                    for c, _ in candidate
                )
                or not _similar_width(width, _row_width(candidate))
            ):
                break
            run.append(candidate)
            next_index += 1
        if len(run) >= 3:
            groups.append(run)
        index = next_index
    return groups


def fallback_screen(snapshot):
    """A valid screen built from roles and the controls' real positions."""
    raw_controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    signs = short_labels(raw_controls)
    controls = _drop_child_text(raw_controls)
    ignored_ids = _ignored_control_ids(raw_controls)
    controls = [
        control for control in controls if control.get("id") not in ignored_ids
    ]
    by_id = {
        control.get("id"): control
        for control in controls
        if control.get("id") is not None
    }

    title = (snapshot.get("window") or {}).get("title")
    window = window_controls(controls, title)
    window_ids = {
        control.get("id")
        for control in window
        if control.get("id") is not None
    }
    caption_ids = {
        control.get("id")
        for control in window
        if not _is_system_menu(control)
    }

    def make_item(control):
        control_id = control["id"]
        if control_id in caption_ids:
            label = caption_label(control.get("name")) or _label(control)
        else:
            label = signs.get(control_id) or _label(control)
        return {
            "control": control_id,
            "label": label,
            "emphasis": "danger" if needs_confirmation(control) else "normal",
        }

    layout_controls = [
        control
        for control in controls
        if control.get("id") not in window_ids
    ]
    regions = _regions(layout_controls)
    if regions:
        main_region = list(regions[0])
        # Merge touching side strips (for example two adjacent tabs).
        strips = []
        for region in regions[1:]:
            rects = [r for r in (_rect_values(c) for c in region) if r]
            if not rects:
                continue
            left = min(r[0] for r in rects)
            right = max(r[0] + r[2] for r in rects)
            if strips and left <= strips[-1][1] + 1:
                strips[-1][0] = min(strips[-1][0], left)
                strips[-1][1] = max(strips[-1][1], right)
                strips[-1][2].extend(region)
            else:
                strips.append([left, right, list(region)])
        side_regions = []
        for left, right, region in strips:
            # A side panel is a real panel, not a small gap between buttons.
            if right - left >= 120:
                side_regions.append(region)
            else:
                main_region.extend(region)
    else:
        main_region = []
        side_regions = []
    main_rows_all, _ = _rows(main_region)

    tab_ids = set()
    for row in main_rows_all:
        if any(str(c.get("type") or "") == "TabItem" for c, _ in row):
            for control, _ in row:
                if str(control.get("type") or "") in {"TabItem", "Button"}:
                    tab_ids.add(control.get("id"))
    tabs = [
        control
        for control in layout_controls
        if control.get("id") in tab_ids
    ]
    tabs.sort(key=lambda control: (_xy(control), control.get("id") or ""))

    toolbar_ids = set()
    for row in main_rows_all:
        if any(control.get("id") in tab_ids for control, _ in row):
            continue
        if _row_is_toolbar(row):
            toolbar_ids.update(control.get("id") for control, _ in row)
    toolbar = [
        control
        for control in layout_controls
        if control.get("id") in toolbar_ids
    ]
    toolbar.sort(key=lambda control: (_position(control), _xy(control)))

    documents = [
        control
        for control in layout_controls
        if str(control.get("type") or "") == "Document"
    ]
    documents.sort(key=_position)
    document_ids = {control.get("id") for control in documents}
    document_bottom = max(
        (
            rect[1] + rect[3]
            for control in documents
            for rect in [_rect_values(control)]
            if rect is not None
        ),
        default=None,
    )

    status_ids = set()
    if document_bottom is not None:
        for control in layout_controls:
            if str(control.get("type") or "") != "Text":
                continue
            rect = _rect_values(control)
            if rect is not None and rect[1] >= document_bottom - 1:
                status_ids.add(control.get("id"))
    status = [
        control
        for control in layout_controls
        if control.get("id") in status_ids
    ]
    status_rows, status_loose = _rows(status)
    status = [
        control for row in status_rows for control, _ in row
    ] + [control for control, _ in status_loose]

    def remaining(region_controls, skip_ids):
        return [
            control
            for control in region_controls
            if control.get("id") not in window_ids
            and control.get("id") not in skip_ids
        ]

    main_remaining = remaining(
        main_region,
        tab_ids | toolbar_ids | document_ids | status_ids,
    )
    main_rows, main_loose = _rows(main_remaining)
    keypad_rows = _keypad_groups(main_rows)
    keypad_ids = {
        control.get("id")
        for group in keypad_rows
        for row in group
        for control, _ in row
    }
    body_rows = []
    for row in main_rows:
        if row and row[0][0].get("id") in keypad_ids:
            continue
        body_rows.append(row)
    body_loose = [
        (control, rect)
        for control, rect in main_loose
        if control.get("id") not in keypad_ids
    ]

    sections = []

    if window:
        _append_sections(
            sections,
            "",
            "row",
            min(MAX_COLUMNS, max(1, len(window))),
            [make_item(control) for control in window],
            role="titlebar",
        )

    if tabs:
        _append_sections(
            sections,
            "",
            "row",
            min(MAX_COLUMNS, max(1, len(tabs))),
            [make_item(control) for control in tabs],
            role="tabs",
        )

    if toolbar:
        _append_sections(
            sections,
            "",
            "row",
            min(MAX_COLUMNS, max(1, len(toolbar))),
            [make_item(control) for control in toolbar],
            role="toolbar",
        )

    if documents:
        _append_sections(
            sections,
            "",
            "list",
            1,
            [make_item(control) for control in documents],
            role="document",
        )

    if status:
        _append_sections(
            sections,
            "",
            "row",
            min(MAX_COLUMNS, max(1, len(status))),
            [make_item(control) for control in status],
            role="status",
        )

    for group in keypad_rows:
        items = [
            make_item(control)
            for row in group
            for control, _ in row
        ]
        columns = len(group[0])
        _append_sections(
            sections, "", "grid", columns, items, role="keypad"
        )

    for row in body_rows:
        items = [make_item(control) for control, _ in row]
        _append_sections(
            sections,
            "",
            "row",
            min(MAX_COLUMNS, max(1, len(items))),
            items,
            role="body",
        )
    for control, _ in body_loose:
        _append_sections(
            sections, "", "row", 1, [make_item(control)], role="body"
        )

    side_sections = []
    for region in side_regions:
        side_controls = remaining(region, set())
        rows, loose = _rows(side_controls)
        for row in rows:
            items = [make_item(control) for control, _ in row]
            _append_sections(
                side_sections,
                "",
                "row",
                min(MAX_COLUMNS, max(1, len(items))),
                items,
                role="side",
            )
        for control, _ in loose:
            _append_sections(
                side_sections, "", "row", 1, [make_item(control)], role="side"
            )

    def section_top(section):
        positions = [
            _position(by_id[item.get("control")])
            for item in section.get("items") or []
            if isinstance(by_id.get(item.get("control")), dict)
        ]
        return min(positions) if positions else (float("inf"), float("inf"))

    titlebar = [s for s in sections if s.get("role") == "titlebar"]
    rest = [s for s in sections if s.get("role") != "titlebar"]
    rest.sort(key=section_top)
    side_sections.sort(key=section_top)
    ordered = titlebar + rest + side_sections

    return {
        "snapshot_id": snapshot.get("snapshot_id"),
        "title": (snapshot.get("window") or {}).get("title") or "",
        "sections": ordered,
    }


def needs_confirmation(control):
    """True when a control's name looks like delete, send, pay, close and similar."""
    name = str(control.get("name") or "")
    normalized = " ".join(name.casefold().split())
    if normalized in SAFE_NAMES:
        return False
    return bool(_CONFIRM_RE.search(name))
