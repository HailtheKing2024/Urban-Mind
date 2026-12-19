"""Shared Google Maps Platform access helpers."""

import os

import requests
import streamlit as st


def google_api_key() -> str:
    key = os.getenv("URBANMIND_GOOGLE_MAPS_KEY", "").strip()
    if key:
        return key
    try:
        section = st.secrets.get("google_maps", {})
        return str(section.get("api_key", "") or "").strip()
    except (FileNotFoundError, KeyError):
        return ""


def google_engine_enabled() -> bool:
    return bool(google_api_key())


def google_get(url: str, *, params: dict, timeout: int = 20) -> dict:
    response = requests.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "Google Maps request failed"))
    if payload.get("errorMessage"):
        raise RuntimeError(payload["errorMessage"])
    return payload


def google_post(url: str, *, key: str, payload: dict, field_mask: str = "", timeout: int = 20) -> dict:
    headers = {"Content-Type": "application/json", "X-Goog-Api-Key": key}
    if field_mask:
        headers["X-Goog-FieldMask"] = field_mask
    response = requests.post(url, headers=headers, json=payload, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    if data.get("error"):
        raise RuntimeError(data["error"].get("message", "Google Maps request failed"))
    return data
