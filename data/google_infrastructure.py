"""Google Street View and Vision-assisted sidewalk/bicycle screening."""

from __future__ import annotations

import base64
import math
from typing import Iterable

import networkx as nx
import requests
import streamlit as st

from data.google_client import google_api_key, google_get


SIDEWALK_TERMS = (
    "sidewalk", "pavement", "pedestrian path", "footpath",
    "walkway", "curb", "pedestrian sidewalk",
)
BICYCLE_TERMS = (
    "bicycle", "bicycle lane", "bike lane", "cyclist",
    "cycle lane", "cycling", "bicycle path",
)


def _edge_samples(graph: nx.MultiDiGraph, limit: int = 12) -> list[dict]:
    samples = []
    seen = set()
    for u, v, key, data in graph.edges(keys=True, data=True):
        signature = (min(str(u), str(v)), max(str(u), str(v)))
        if signature in seen:
            continue
        seen.add(signature)
        u_data = graph.nodes.get(u, {})
        v_data = graph.nodes.get(v, {})
        ux, uy = u_data.get("x"), u_data.get("y")
        vx, vy = v_data.get("x"), v_data.get("y")
        if ux is None or uy is None or vx is None or vy is None:
            continue
        ux, uy, vx, vy = map(float, (ux, uy, vx, vy))
        lat = (uy + vy) / 2
        lon = (ux + vx) / 2
        heading = math.degrees(math.atan2(vx - ux, vy - uy)) % 360
        samples.append({
            "lat": lat,
            "lng": lon,
            "heading": heading,
            "road_class": str(data.get("highway", "road")),
            "length_m": float(data.get("length", 0)),
        })
        if len(samples) >= limit:
            break
    return samples


def _label_score(labels: Iterable[dict], terms: tuple[str, ...]) -> tuple[bool, list[dict]]:
    evidence = []
    for label in labels:
        name = str(label.get("name", "")).lower()
        score = float(label.get("score", 0))
        if any(term in name for term in terms) and score >= 0.55:
            evidence.append({"name": name, "confidence": round(score, 3)})
    return bool(evidence), evidence


def _vision_annotations(image_bytes: bytes, key: str) -> dict:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    response = requests.post(
        "https://vision.googleapis.com/v1/images:annotate",
        params={"key": key},
        json={
            "requests": [{
                "image": {"content": encoded},
                "features": [
                    {"type": "LABEL_DETECTION", "maxResults": 25},
                    {"type": "OBJECT_LOCALIZATION", "maxResults": 25},
                ],
            }]
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "Google Vision request failed"))
    result = (payload.get("responses") or [{}])[0]
    if result.get("error"):
        raise RuntimeError(result["error"].get("message", "Google Vision request failed"))
    labels = result.get("labelAnnotations", [])
    objects = result.get("localizedObjectAnnotations", [])
    combined = list(labels)
    combined.extend(
        {"name": item.get("name", ""), "score": item.get("score", 0)}
        for item in objects
    )
    return {"labels": labels, "objects": objects, "combined": combined}


@st.cache_data(show_spinner=False, ttl="30d", max_entries=40)
def inspect_google_infrastructure(graph_items: tuple[dict, ...], limit: int = 12) -> dict:
    """Screen road samples with Google Street View and Vision; no exact counts are implied."""
    key = google_api_key()
    if not key:
        raise RuntimeError("Add [google_maps] api_key to enable Google visual infrastructure checks.")

    samples = list(graph_items)[:max(1, min(limit, 20))]
    if not samples:
        raise ValueError("No road samples are available.")

    inspected = []
    sidewalk_hits = 0
    bicycle_hits = 0
    no_imagery = 0

    for sample in samples:
        lat, lng = float(sample["lat"]), float(sample["lng"])
        metadata = google_get(
            "https://maps.googleapis.com/maps/api/streetview/metadata",
            params={"location": f"{lat},{lng}", "radius": "50", "key": key},
            timeout=20,
        )
        if str(metadata.get("status", "")) != "OK":
            no_imagery += 1
            inspected.append({
                "lat": lat,
                "lng": lng,
                "status": "no_imagery",
                "sidewalk": "unconfirmed",
                "bicycle": "unconfirmed",
            })
            continue

        image_response = requests.get(
            "https://maps.googleapis.com/maps/api/streetview",
            params={
                "location": f"{lat},{lng}",
                "size": "640x640",
                "heading": str(round(float(sample.get("heading", 0)), 1)),
                "pitch": "0",
                "fov": "90",
                "key": key,
            },
            timeout=30,
        )
        image_response.raise_for_status()
        content_type = str(image_response.headers.get("Content-Type", "")).lower()
        if not content_type.startswith("image/") or not image_response.content:
            no_imagery += 1
            inspected.append({
                "lat": lat,
                "lng": lng,
                "status": "no_imagery",
                "sidewalk": "unconfirmed",
                "bicycle": "unconfirmed",
            })
            continue

        annotations = _vision_annotations(image_response.content, key)
        sidewalk, sidewalk_evidence = _label_score(annotations["combined"], SIDEWALK_TERMS)
        bicycle, bicycle_evidence = _label_score(annotations["combined"], BICYCLE_TERMS)
        if sidewalk:
            sidewalk_hits += 1
        if bicycle:
            bicycle_hits += 1
        inspected.append({
            "lat": lat,
            "lng": lng,
            "status": "inspected",
            "sidewalk": "likely" if sidewalk else "not_visible",
            "bicycle": "likely" if bicycle else "not_visible",
            "sidewalk_evidence": sidewalk_evidence,
            "bicycle_evidence": bicycle_evidence,
            "pano_date": metadata.get("date"),
        })

    inspected_count = len(inspected) - no_imagery
    return {
        "available": inspected_count > 0,
        "source": "Google Street View imagery + Google Vision",
        "sample_count": len(inspected),
        "inspected_count": inspected_count,
        "no_imagery_count": no_imagery,
        "sidewalk_likely_count": sidewalk_hits,
        "bicycle_likely_count": bicycle_hits,
        "sidewalk_visual_coverage_pct": (sidewalk_hits / inspected_count * 100) if inspected_count else 0,
        "bicycle_visual_coverage_pct": (bicycle_hits / inspected_count * 100) if inspected_count else 0,
        "samples": inspected,
        "limitations": [
            "Visual labels are probabilistic and do not prove a physically usable facility.",
            "Street View coverage and capture date vary by road.",
            "Cyclists or bicycle markings may be visible but not indicate a continuous protected lane.",
        ],
    }


def inspect_graph_infrastructure(graph: nx.MultiDiGraph, limit: int = 12) -> dict:
    return inspect_google_infrastructure(tuple(_edge_samples(graph, limit)), limit)

