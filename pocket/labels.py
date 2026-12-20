"""Short signs for Calculator-like controls, plus label cleanup helpers.

The short signs are only used when a window clearly looks like a calculator:
at least eight of the known control names must be present in the same window.
A lone "Square" in a drawing program must stay "Square".
"""

import re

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
    "clear all memory": "MC",
    "memory recall": "MR",
    "memory add": "M+",
    "memory subtract": "M\u2212",
    "memory store": "MS",
}

CAPTION_LABELS = {
    "minimize": "Minimize",
    "maximize": "Maximize",
    "restore": "Restore",
    "close": "Close",
}

# A trailing keyboard shortcut hint such as " (Ctrl+B)" or " (Ctrl+Shift+X)".
_SHORTCUT_HINT = re.compile(
    r"\s*\((?=[^)]*(?:ctrl|alt|shift|win|cmd|f\d+|\+))[^)]*\)\s*$",
    re.IGNORECASE,
)

MIN_SHORT_NAMES = 8


def normalize_name(name):
    """Case-insensitive, whitespace-normalized control name."""
    return " ".join(str(name or "").split()).casefold()


def strip_shortcut_hint(name):
    """Drop a trailing keyboard shortcut hint like ' (Ctrl+B)'."""
    text = str(name or "")
    stripped = _SHORTCUT_HINT.sub("", text).strip()
    return stripped or text


def caption_label(name):
    """The short caption label for Minimize/Maximize/Restore/Close, or None."""
    normalized = normalize_name(name)
    if not normalized:
        return None
    if normalized in CAPTION_LABELS:
        return CAPTION_LABELS[normalized]
    first = normalized.split(" ", 1)[0]
    return CAPTION_LABELS.get(first)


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
