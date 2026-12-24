"""Text helpers for safe SQL LIKE/ILIKE patterns."""


def escape_like(term: str) -> str:
    """Escape LIKE/ILIKE wildcards so user input is matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
