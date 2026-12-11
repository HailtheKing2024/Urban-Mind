"""Pure helpers for editing saved design quantities."""


def apply_quantity_edits(design: dict, edits: dict) -> dict:
    updated = {**design, "quantities": dict(design.get("quantities", {}))}
    for key, value in edits.items():
        number = float(value)
        if number < 0:
            raise ValueError("Design quantities cannot be negative.")
        updated["quantities"][key] = number
    return updated
