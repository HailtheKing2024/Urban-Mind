"""Evaluate an illustrative scenario against the baseline trip."""

from traffic.comparison import compare


def evaluate(before: dict, after: dict) -> dict:
    return compare(before, after)

