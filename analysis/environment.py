"""Environmental indicators from mapped OpenStreetMap features."""


def summarize_environment(features: dict | None, population: int | None = None) -> dict:
    features = features or {}
    green_area = max(0.0, float(features.get("green_area_m2", 0)))
    population = int(population or 0)
    return {
        "mapped_green_area_m2": green_area,
        "mapped_green_area_ha": green_area / 10_000,
        "mapped_green_m2_per_resident": green_area / population if population > 0 else None,
        "green_feature_count": int((features.get("counts") or {}).get("green", 0)),
        "source_note": "Mapped green features only; this is not a complete ecological inventory.",
    }
