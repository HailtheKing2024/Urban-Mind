"""Low, expected, and high planning estimate multipliers."""

SCENARIO_FACTORS = {"low": 0.85, "expected": 1.0, "high": 1.25}


def scenario_label(key: str) -> str:
    return {"low": "Low", "expected": "Expected", "high": "High"}[key]
