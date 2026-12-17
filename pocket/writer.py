"""Write a phone screen from a snapshot.

The AI writer is not connected yet. ``ai_screen`` is the one function to fill
in later; ``write_screen`` checks whatever it returns and falls back to the
plain built-in layout when there is no model screen or it breaks the rules.
"""

from .checker import check_screen, fallback_screen


def write_screen(snapshot):
    """Return a checked screen for the snapshot, with its source marked."""
    screen = ai_screen(snapshot)
    if isinstance(screen, dict):
        result = check_screen(snapshot, screen)
        if result["ok"]:
            screen = dict(screen)
            screen["source"] = "ai"
            return screen
    return _built_in_screen(snapshot)


def ai_screen(snapshot):
    """Ask the open model on Fireworks for a screen. Not implemented yet."""
    return None


def _built_in_screen(snapshot):
    screen = fallback_screen(snapshot)
    screen["source"] = "built-in"
    return screen
