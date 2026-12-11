"""Before/after trip comparison."""


def compare(before: dict, after: dict) -> dict:
    return {
        "before_minutes": before["seconds"] / 60,
        "after_minutes": after["seconds"] / 60,
        "minutes_saved": (before["seconds"] - after["seconds"]) / 60,
        "percent_change": (after["seconds"] / before["seconds"] - 1) * 100 if before["seconds"] else 0,
    }

