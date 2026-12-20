"""Choose the pinned display control by matching text controls by position.

Control ids shift when a window adds or removes a control, so the same id can
belong to a different control in the next snapshot. Text controls are matched
between snapshots by their nearest rect instead. The display is the changed
text with the largest height; once chosen it stays pinned to that position.
"""

import math


def _rect(control):
    rect = control.get("rect") if isinstance(control, dict) else None
    if not isinstance(rect, (list, tuple)) or len(rect) < 4:
        return None
    try:
        x, y, width, height = (float(rect[index]) for index in range(4))
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return (x, y, width, height)


def _center(rect):
    return (rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)


def _distance(first, second):
    first_x, first_y = _center(first)
    second_x, second_y = _center(second)
    return math.hypot(first_x - second_x, first_y - second_y)


def _text_controls(controls):
    return [
        control
        for control in (controls or [])
        if isinstance(control, dict)
        and str(control.get("type") or "") == "Text"
        and _rect(control) is not None
    ]


def match_text_controls(old_controls, new_controls):
    """Pair old and new Text controls by nearest rect, one to one.

    Returns a list of (old_control, new_control) pairs. The closest pairs are
    assigned first, so an unchanged control at the same rect always matches
    itself before a nearby newly appeared text can take its place.
    """
    old_texts = _text_controls(old_controls)
    new_texts = _text_controls(new_controls)
    candidates = []
    for old_index, old in enumerate(old_texts):
        old_rect = _rect(old)
        for new_index, new in enumerate(new_texts):
            distance = _distance(old_rect, _rect(new))
            candidates.append((distance, old_index, new_index, old, new))
    candidates.sort(key=lambda entry: (entry[0], entry[1], entry[2]))

    used_old = set()
    used_new = set()
    pairs = []
    for _, old_index, new_index, old, new in candidates:
        if old_index in used_old or new_index in used_new:
            continue
        used_old.add(old_index)
        used_new.add(new_index)
        pairs.append((old, new))
    return pairs


def find_display(old_snapshot, new_snapshot):
    """The Text control with the largest height whose name changed, or None."""
    old_controls = (old_snapshot or {}).get("controls") or []
    new_controls = (new_snapshot or {}).get("controls") or []
    changed = []
    for old, new in match_text_controls(old_controls, new_controls):
        if str(old.get("name") or "") == str(new.get("name") or ""):
            continue
        rect = _rect(new)
        height = rect[3] if rect is not None else 0.0
        changed.append((height, new))
    if not changed:
        return None
    changed.sort(
        key=lambda entry: (
            -entry[0],
            _rect(entry[1])[1],
            _rect(entry[1])[0],
        )
    )
    return changed[0][1]


def _nearest_text(control, controls):
    rect = _rect(control)
    if rect is None:
        return None
    best = None
    best_distance = None
    for candidate in _text_controls(controls):
        distance = _distance(rect, _rect(candidate))
        if best_distance is None or distance < best_distance:
            best = candidate
            best_distance = distance
    return best


def pin_display(old_snapshot, new_snapshot, pinned_control=None):
    """The display control in new_snapshot, keeping a previous pin by position.

    A newly changed display wins. Otherwise the previously pinned control is
    followed to its nearest Text rect in the new snapshot, even if its id moved.
    """
    new_controls = (new_snapshot or {}).get("controls") or []
    if any(
        isinstance(control, dict)
        and str(control.get("type") or "") == "Document"
        for control in new_controls
    ):
        return None
    changed = find_display(old_snapshot, new_snapshot)
    if changed is not None:
        return changed
    if not isinstance(pinned_control, dict):
        return None
    new_controls = (new_snapshot or {}).get("controls") or []
    return _nearest_text(pinned_control, new_controls)
