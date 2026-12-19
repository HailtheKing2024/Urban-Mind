"""Google Maps JS renderer with a secure API-key lookup."""

import html
import json

import streamlit.components.v1 as components

from data.google_client import google_api_key


def google_map(center: tuple[float, float], zoom: int = 15, height: int = 520,
               geojson: dict | None = None) -> None:
    api_key = google_api_key()
    if not api_key:
        raise RuntimeError("Google Maps API key is not configured")
    center_lat, center_lon = center
    map_id = "urbanmind-google-map"
    geojson_json = json.dumps(geojson or {"type": "FeatureCollection", "features": []})
    script = f"""
<div id="{map_id}" style="height:{height}px;width:100%;border-radius:16px;"></div>
<script>
  const map = new google.maps.Map(document.getElementById("{map_id}"), {{
    center: {{ lat: {center_lat}, lng: {center_lon} }},
    zoom: {zoom},
    mapTypeControl: true,
    streetViewControl: false,
    fullscreenControl: true
  }});
  map.data.addGeoJson({geojson_json});
  map.data.setStyle(function(feature) {{
    return {{
      fillColor: feature.getProperty("fill") || "#2563eb",
      strokeColor: feature.getProperty("stroke") || "#1d4ed8",
      fillOpacity: feature.getProperty("fill-opacity") || 0.25,
      strokeWeight: feature.getProperty("stroke-width") || 2
    }};
  }});
</script>
"""
    loader = f"""
<script src="https://maps.googleapis.com/maps/api/js?key={html.escape(api_key, quote=True)}"></script>
{script}
"""
    components.html(loader, height=height + 12)
