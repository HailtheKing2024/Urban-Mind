"""Trip-level comparison dashboard."""

import streamlit as st


def render(before: dict, after: dict):
    old_min, new_min = before["seconds"] / 60, after["seconds"] / 60
    delta = new_min - old_min
    cols = st.columns(4)
    cols[0].metric("Baseline time", f"{old_min:.1f} min", border=True)
    cols[1].metric("Rerouted time", f"{new_min:.1f} min", f"{delta:+.1f} min", border=True)
    cols[2].metric("Distance", f"{before['distance_m'] / 1000:.2f} → {after['distance_m'] / 1000:.2f} km", border=True)
    cols[3].metric("Tailpipe CO₂ estimate", f"{before['co2_g']:.0f} → {after['co2_g']:.0f} g", border=True)
    st.caption(
        f"Mode: {before['mode']} · source: {before['source']} · "
        f"retrieved at: {before['retrieved_at'] or 'not applicable (modeled)'} · observed: {before['observed']}"
    )
    st.caption(
        "Modeled route times use posted speeds where available and road-class defaults otherwise. "
        "The emissions estimate uses a fixed passenger-car tailpipe factor; neither value is an observation or forecast."
    )
