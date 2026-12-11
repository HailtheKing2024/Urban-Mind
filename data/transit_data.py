"""Public-transport summaries from mapped OSM features (not schedules)."""


def summarize_transit(features: dict | None) -> dict:
    counts = (features or {}).get("counts", {})
    return {"mapped_stop_or_station_count": int(counts.get("transit", 0)),
            "timetable_available": False,
            "source_note": "Mapped stop and station features only; no timetable, frequency, or service-area feed is connected."}
