"""Short signs for Calculator-like controls.

The short signs are only used when a window clearly looks like a calculator:
at least eight of the known control names must be present in the same window.
A lone "Square" in a drawing program must stay "Square".
"""

SHORT_SIGNS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "plus": "+",
    "minus": "\u2212",
    "multiply by": "\u00d7",
    "divide by": "\u00f7",
    "equals": "=",
    "decimal separator": ".",
    "percent": "%",
    "positive negative": "\u00b1",
    "square root": "\u221a",
    "square": "x\u00b2",
    "reciprocal": "1/x",
    "backspace": "\u232b",
}

MIN_SHORT_NAMES = 8


def normalize_name(name):
    """Case-insensitive, whitespace-normalized control name."""
    return " ".join(str(name or "").split()).casefold()


def short_label(name):
    """The short sign for an exact (case-insensitive) name, or None."""
    return SHORT_SIGNS.get(normalize_name(name))


def uses_short_labels(controls):
    """True when at least eight known names appear in the same window."""
    found = set()
    for control in controls or []:
        if not isinstance(control, dict):
            continue
        key = normalize_name(control.get("name"))
        if key in SHORT_SIGNS:
            found.add(key)
    return len(found) >= MIN_SHORT_NAMES


def short_labels(controls):
    """Return {control_id: short_sign} when the window uses short signs."""
    if not uses_short_labels(controls):
        return {}
    labels = {}
    for control in controls or []:
        if not isinstance(control, dict):
            continue
        sign = short_label(control.get("name"))
        if sign is not None and control.get("id") is not None:
            labels[control.get("id")] = sign
    return labels
