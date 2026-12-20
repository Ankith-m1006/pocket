"""Write a checked phone screen from a snapshot using plain layout rules.

Plain code arranges the controls. The checker verifies every item against the
snapshot, missing controls are appended, and the result is checked again. If
the screen still fails, a ReaderError is raised. Standard library only.
"""

import math

from .checker import (
    MAX_ITEMS,
    _label,
    _rect_values,
    check_screen,
    fallback_screen,
    needs_confirmation,
)
from .labels import normalize_name, short_labels
from .reader import ReaderError


def write_screen(snapshot, previous_snapshot=None, expanded_control=None):
    """Return a checked screen for the snapshot, with source "built-in"."""
    screen = fallback_screen(snapshot)
    if previous_snapshot is not None and expanded_control is not None:
        screen = _with_choices(
            snapshot, screen, previous_snapshot, expanded_control
        )
    checked = check_screen(snapshot, screen)
    if checked["missing"]:
        screen = _add_missing(snapshot, screen, checked["missing"])
    checked = check_screen(snapshot, screen)
    if not checked["ok"]:
        errors = "; ".join(str(error) for error in checked["errors"])
        raise ReaderError(f"screen failed checks: {errors}")
    result = dict(screen)
    result["source"] = "built-in"
    return result


def _add_missing(snapshot, screen, missing):
    if not missing:
        return screen
    by_id = {
        control.get("id"): control
        for control in snapshot.get("controls") or []
        if isinstance(control, dict)
    }
    items = []
    for control_id in missing:
        control = by_id.get(control_id)
        if control is None:
            continue
        items.append(
            {
                "control": control_id,
                "label": _label(control),
                "emphasis": "danger" if needs_confirmation(control) else "normal",
            }
        )
    if not items:
        return screen
    result = dict(screen)
    sections = list(result.get("sections") or [])
    for start in range(0, len(items), MAX_ITEMS):
        sections.append(
            {
                "heading": "More",
                "role": "body",
                "layout": "list",
                "columns": 1,
                "items": items[start : start + MAX_ITEMS],
            }
        )
    result["sections"] = sections
    return result


def _position(control):
    rect = _rect_values(control)
    if rect is None:
        return (float("inf"), float("inf"))
    return (rect[1], rect[0])


def _center(control):
    rect = _rect_values(control)
    if rect is None:
        return None
    return (rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)


def _distance(first, second):
    first_center = _center(first)
    second_center = _center(second)
    if first_center is None or second_center is None:
        return float("inf")
    return math.hypot(
        first_center[0] - second_center[0],
        first_center[1] - second_center[1],
    )


def find_expanded_control(controls, old_control):
    """Find the expanded control again by type, name and nearest position."""
    if not isinstance(old_control, dict):
        return None
    control_type = str(old_control.get("type") or "")
    name = normalize_name(old_control.get("name"))
    candidates = [
        control
        for control in controls
        if str(control.get("type") or "") == control_type
        and normalize_name(control.get("name")) == name
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda control: _distance(old_control, control))
    return candidates[0]


def _new_menu_items(previous_snapshot, snapshot):
    """MenuItem/ListItem controls in snapshot that were not in the previous one."""
    old_controls = [
        control
        for control in (previous_snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    previous_counts = {}
    for control in old_controls:
        key = (
            str(control.get("type") or ""),
            normalize_name(control.get("name")),
        )
        previous_counts[key] = previous_counts.get(key, 0) + 1
    fresh = []
    for index, control in enumerate(snapshot.get("controls") or []):
        if not isinstance(control, dict):
            continue
        if str(control.get("type") or "") not in ("MenuItem", "ListItem"):
            continue
        if control.get("sensitive"):
            continue
        key = (
            str(control.get("type") or ""),
            normalize_name(control.get("name")),
        )
        if previous_counts.get(key, 0) > 0:
            previous_counts[key] -= 1
            continue
        fresh.append((index, control))
    fresh.sort(key=lambda pair: (_position(pair[1]), pair[0]))
    return [control for _, control in fresh]


def _with_choices(snapshot, screen, previous_snapshot, expanded_control):
    """Put newly opened menu/list items first in a Choices section."""
    controls = [
        control
        for control in (snapshot.get("controls") or [])
        if isinstance(control, dict)
    ]
    choices = _new_menu_items(previous_snapshot, snapshot)
    if not choices:
        return screen
    if isinstance(expanded_control, str):
        old_by_id = {
            control.get("id"): control
            for control in (previous_snapshot.get("controls") or [])
            if isinstance(control, dict)
        }
        expanded_control = old_by_id.get(expanded_control)
    expanded_new = find_expanded_control(controls, expanded_control)
    signs = short_labels(controls)

    items = []
    if expanded_new is not None:
        items.append(
            {
                "control": expanded_new["id"],
                "label": "Close menu",
                "emphasis": "normal",
                "action": "collapse",
            }
        )
    for control in choices:
        items.append(
            {
                "control": control["id"],
                "label": signs.get(control["id"]) or _label(control),
                "emphasis": "danger" if needs_confirmation(control) else "normal",
            }
        )
    choice_ids = {item["control"] for item in items}

    remaining = []
    for section in screen.get("sections") or []:
        if not isinstance(section, dict):
            continue
        kept = [
            item
            for item in section.get("items") or []
            if isinstance(item, dict) and item.get("control") not in choice_ids
        ]
        if kept:
            new_section = dict(section)
            new_section["items"] = kept
            remaining.append(new_section)

    choice_sections = []
    for start in range(0, len(items), MAX_ITEMS):
        choice_sections.append(
            {
                "heading": "Choices",
                "role": "choices",
                "layout": "list",
                "columns": 1,
                "items": items[start : start + MAX_ITEMS],
            }
        )
    result = dict(screen)
    insert_at = 1 if remaining and remaining[0].get("role") == "titlebar" else 0
    remaining[insert_at:insert_at] = choice_sections
    result["sections"] = remaining
    return result
