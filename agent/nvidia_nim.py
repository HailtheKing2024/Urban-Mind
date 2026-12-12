"""Small, on-demand client for NVIDIA's OpenAI-compatible NIM API."""

import json
import os
import re
import math

import requests

DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"


def api_key() -> str | None:
    """Read the key without displaying it or requiring secrets.toml to exist."""
    try:
        import streamlit as st
    except ImportError:
        return os.getenv("NVIDIA_API_KEY")
    try:
        value = st.secrets.get("NVIDIA_API_KEY")
    except FileNotFoundError:
        return os.getenv("NVIDIA_API_KEY")
    return str(value) if value else os.getenv("NVIDIA_API_KEY")
    return os.getenv("NVIDIA_API_KEY")


def review_scenario(*, model: str, baseline: dict, scenario: dict, timeout: float = 45) -> str:
    """Ask the selected NIM model to review anonymized trip metrics."""
    key = api_key()
    if not key:
        raise RuntimeError("Add NVIDIA_API_KEY to .streamlit/secrets.toml or your environment to use NVIDIA NIM.")
    base_url = os.getenv("NVIDIA_NIM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 500,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an urban mobility planning assistant. Review a modeled route closure scenario. "
                    "State the measured inputs versus assumptions, likely trade-offs, and concrete data needed "
                    "before a decision. Do not claim causal effects or treat modeled values as forecasts."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Review these anonymized trip-level metrics. No coordinates, place names, road names, or "
                    "personal data are included.\n"
                    f"Baseline modeled distance: {baseline['distance_m']:.0f} m; time: {baseline['seconds']:.0f} s.\n"
                    f"Scenario modeled distance: {scenario['distance_m']:.0f} m; time: {scenario['seconds']:.0f} s.\n"
                    "Road speeds are typical estimates from OpenStreetMap posted speeds or road-class defaults. "
                    "The scenario removes one directed road segment and recalculates a shortest modeled-time path. "
                    "Provide a short planning review with uncertainty and next validation steps."
                ),
            },
        ],
    }
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The model returned an empty review.")
        return content.strip()
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("NVIDIA NIM returned an unexpected response.") from exc


def suggest_segment(*, model: str, route: dict, candidates: list[dict], timeout: float = 45) -> dict:
    """Ask NIM to select a route edge for a hypothetical closure test."""
    key = api_key()
    if not key:
        raise RuntimeError("Add NVIDIA_API_KEY to .streamlit/secrets.toml or your environment to use NVIDIA NIM.")
    if not candidates:
        raise ValueError("No route segments are available to suggest.")
    base_url = os.getenv("NVIDIA_NIM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    prompt = (
        "Select one segment index from the supplied candidate list for a hypothetical network-closure test. "
        "Do not claim the closure is beneficial; it is an exploratory stress test. Consider road class, length, "
        "and modeled speed. Return only a JSON object with integer segment_index and a short rationale.\n"
        f"Baseline modeled trip: {route['distance_m']:.0f} m and {route['seconds']:.0f} seconds.\n"
        f"Candidates: {candidates}"
    )
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.1,
                "max_tokens": 300,
                "messages": [
                    {"role": "system", "content": "You assist with urban mobility analysis. Do not invent data."},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        index_match = re.search(r'"segment_index"\s*:\s*(\d+)', content)
        rationale_match = re.search(r'"rationale"\s*:\s*"((?:[^"\\]|\\.)*)"', content)
        if not index_match:
            raise ValueError("The model did not return a valid segment index.")
        index = int(index_match.group(1))
        valid_indexes = {int(candidate["index"]) for candidate in candidates}
        if index not in valid_indexes:
            raise ValueError("The model selected a segment outside the candidate list.")
        rationale = rationale_match.group(1) if rationale_match else "Suggested as a scenario to explore."
        if rationale_match:
            rationale = json.loads(f'"{rationale}"')
        return {"segment_index": index, "rationale": rationale}
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("NVIDIA NIM returned an invalid segment suggestion.") from exc


def rank_designs(*, model: str, designs: list[dict], objectives: list[str], timeout: float = 45) -> dict:
    """Ask NIM to rank bounded alternatives; no place names, geometry, or keys leave the app."""
    key = api_key()
    if not key:
        raise RuntimeError("Add NVIDIA_API_KEY to .streamlit/secrets.toml or your environment to use NVIDIA NIM.")
    if not designs:
        raise ValueError("Generate design alternatives before asking for an AI review.")
    safe_candidates = []
    for design in designs:
        quantities = design.get("quantities", {})
        cost = design.get("cost", {})
        safe_candidates.append({"id": design.get("id"), "name": design.get("name"),
                                "rationale": design.get("rationale", ""),
                                "quantities": {key: round(float(value), 2) for key, value in quantities.items()},
                                "expected_cost_usd": round(float(cost.get("expected_total_usd", 0)))})
    base_url = os.getenv("NVIDIA_NIM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    prompt = ("Rank only the supplied urban-planning alternatives for the selected objectives. "
              "Do not invent traffic, safety, health, or environmental outcomes. Return JSON with "
              "ranked_ids (all candidate ids exactly once) and a concise rationale.\n"
              f"Objectives: {objectives}\nCandidates: {safe_candidates}")
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model, "temperature": 0.1, "max_tokens": 700,
                  "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": "You are a cautious urban-planning review assistant. Use only provided evidence."},
                               {"role": "user", "content": prompt}]},
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        result = json.loads(content)
        ids = [str(item) for item in result.get("ranked_ids", [])]
        valid_ids = [str(item.get("id")) for item in designs]
        if len(ids) != len(valid_ids) or set(ids) != set(valid_ids):
            raise ValueError("The model ranking did not match the supplied candidates.")
        rationale = str(result.get("rationale", "AI ranking provided without an explanation."))[:1200]
        return {"ranked_ids": ids, "rationale": rationale, "model": model}
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("NVIDIA NIM returned an invalid design ranking.") from exc


def generate_design_proposals(*, model: str, candidates: list[dict], objectives: list[str],
                              project_type: str, budget_usd: float, timeout: float = 60) -> list[dict]:
    """Generate bounded candidate variations and validate every quantity locally."""
    key = api_key()
    if not key:
        raise RuntimeError("Add NVIDIA_API_KEY to .streamlit/secrets.toml or your environment to use NVIDIA NIM.")
    if len(candidates) < 2:
        raise ValueError("Generate at least two local alternatives before requesting AI proposals.")
    allowed_keys = sorted({key for item in candidates for key in item.get("quantities", {})})
    quantity_caps = {quantity: max(float(item.get("quantities", {}).get(quantity, 0)) for item in candidates) * 1.5
                     for quantity in allowed_keys}
    safe_candidates = [{"id": item.get("id"), "name": item.get("name"),
                        "quantities": {name: round(float(value), 2) for name, value in item.get("quantities", {}).items()},
                        "expected_cost_usd": round(float((item.get("cost") or {}).get("expected_total_usd", 0)))}
                       for item in candidates]
    prompt = ("Create two or three distinct early-stage urban-planning alternatives by varying only the supplied "
              "quantity keys within the supplied maximums. Each output must cite a source_id from the candidate list. "
              "Do not claim measured traffic, safety, health, emissions, environmental, or ridership effects. "
              "Return only JSON: {\"designs\":[{\"source_id\":\"candidate id\",\"name\":\"short name\","
              "\"rationale\":\"short explanation\",\"quantities\":{\"known_key\":0}}]}.\n"
              f"Project type: {project_type}; objectives: {objectives}; budget USD: {budget_usd:.0f}.\n"
              f"Quantity upper bounds: {quantity_caps}\nCandidates: {safe_candidates}")
    base_url = os.getenv("NVIDIA_NIM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model, "temperature": 0.4, "max_tokens": 1400,
                  "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": "You are an urban-planning design assistant. Use only supplied candidate scope and assumptions."},
                               {"role": "user", "content": prompt}]},
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        payload = json.loads(content)
        raw_designs = payload.get("designs", [])
        valid_sources = {str(item.get("id")) for item in candidates}
        if not isinstance(raw_designs, list) or not 2 <= len(raw_designs) <= 3:
            raise ValueError("The model must return two or three alternatives.")
        proposals = []
        for index, item in enumerate(raw_designs, 1):
            source_id = str(item.get("source_id", ""))
            if source_id not in valid_sources:
                raise ValueError("The model referenced a candidate outside the supplied list.")
            quantities = item.get("quantities")
            if not isinstance(quantities, dict) or not quantities:
                raise ValueError("A generated design is missing its quantity list.")
            clean_quantities = {}
            for quantity, value in quantities.items():
                if quantity not in allowed_keys:
                    raise ValueError("The model returned an unsupported quantity.")
                number = float(value)
                if not math.isfinite(number) or number < 0 or number > quantity_caps[quantity]:
                    raise ValueError("A generated quantity fell outside the local planning bounds.")
                clean_quantities[quantity] = number
            name = str(item.get("name", "AI planning alternative")).strip()[:80] or "AI planning alternative"
            rationale = str(item.get("rationale", "Alternative assembled from the supplied planning quantities."))[:800]
            proposals.append({"id": f"nim-proposal-{index}-{source_id}", "name": name,
                              "kind": "ai_proposal", "source_candidate_id": source_id,
                              "rationale": rationale, "quantities": clean_quantities,
                              "ai_generated": True,
                              "assumptions": ["Generated by NVIDIA NIM from local alternatives and bounded quantity ranges.",
                                              "Review the suggested scope and cost assumptions before use."]})
        return proposals
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"NVIDIA NIM returned an invalid design proposal: {exc}") from exc

