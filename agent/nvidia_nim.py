"""Small, on-demand client for NVIDIA's OpenAI-compatible NIM API."""

import json
import os
import re
import math

import requests

DEFAULT_MODEL = "minimaxai/minimax-m3.1-flash"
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


def predict_traffic_impacts(*, model: str, outlook: dict, design: dict,
                           corridor_snapshots: list[dict], timeout: float = 60) -> dict:
    """Ask Minimax to interpret traffic snapshots and recommend mitigations."""
    key = api_key()
    if not key:
        raise RuntimeError("Add NVIDIA_API_KEY to .streamlit/secrets.toml or your environment to use NVIDIA NIM.")
    base_url = os.getenv("NVIDIA_NIM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")

    safe_quantities = {
        str(name): round(float(value), 2)
        for name, value in (design.get("quantities", {}) or {}).items()
    }
    safe_snapshots = [
        {
            "direction": item.get("direction"),
            "distance_km": round(float(item.get("distance_m", 0)) / 1000.0, 3),
            "current_route_minutes": round(float(item.get("seconds", 0)) / 60.0, 2),
            "source": item.get("source"),
        }
        for item in corridor_snapshots
    ]
    prompt = (
        "Analyze the supplied community traffic screening evidence. "
        "Do not invent measured traffic counts, exact property impacts, or calibrated congestion. "
        "Return only JSON with this shape: "
        "{\"affected_areas\":[{\"area\":\"short corridor or neighborhood label\","
        "\"impact\":\"low|moderate|high\",\"added_peak_vehicles_per_hour\":number,"
        "\"reason\":\"short evidence-based reason\"}],"
        "\"total_added_peak_vehicles_per_hour\":number,"
        "\"additional_designs_needed\":[\"short recommendation\"],"
        "\"confidence\":\"low|medium|high\","
        "\"assumptions\":[\"short assumption\"],"
        "\"summary\":\"2-3 sentence planning summary\"}\n"
        f"Selected design: {design.get('name', 'Community alternative')}\n"
        f"Proposed quantities: {safe_quantities}\n"
        f"Screening trip generation: {outlook['generation']}\n"
        f"Low/expected/high peak outlook: {outlook['scenarios']}\n"
        f"Baseline peak vehicles/hour: {outlook['baseline_peak_vph']}\n"
        f"Current corridor snapshots: {safe_snapshots}\n"
        "Identify likely affected approaches, not specific houses. Recommend additional road, transit, "
        "walking, cycling, or traffic-management designs only if the evidence supports them."
    )
    try:
        response = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.15,
                "max_tokens": 900,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a cautious transportation-planning screening assistant. "
                            "Use only supplied evidence. Clearly separate estimates from facts."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        result = json.loads(content)

        affected = result.get("affected_areas")
        recommendations = result.get("additional_designs_needed")
        if not isinstance(affected, list) or not isinstance(recommendations, list):
            raise ValueError("The model returned an invalid traffic-impact structure.")
        cleaned_affected = []
        for item in affected[:12]:
            if not isinstance(item, dict):
                continue
            impact = str(item.get("impact", "moderate")).lower()
            if impact not in {"low", "moderate", "high"}:
                impact = "moderate"
            try:
                added = max(0.0, float(item.get("added_peak_vehicles_per_hour", 0)))
            except (TypeError, ValueError):
                added = 0.0
            cleaned_affected.append({
                "area": str(item.get("area", "Unspecified approach"))[:120],
                "impact": impact,
                "added_peak_vehicles_per_hour": added,
                "reason": str(item.get("reason", "No reason supplied."))[:500],
            })
        if not cleaned_affected:
            cleaned_affected = [{
                "area": "Nearest community approach corridors",
                "impact": "low",
                "added_peak_vehicles_per_hour": 0.0,
                "reason": "The model did not identify a specific corridor from the supplied evidence.",
            }]
        try:
            total_added = max(0.0, float(result.get("total_added_peak_vehicles_per_hour", 0)))
        except (TypeError, ValueError):
            total_added = 0.0
        confidence = str(result.get("confidence", "low")).lower()
        if confidence not in {"low", "medium", "high"}:
            confidence = "low"
        return {
            "affected_areas": cleaned_affected,
            "total_added_peak_vehicles_per_hour": total_added,
            "additional_designs_needed": [
                str(item)[:300] for item in recommendations[:12]
            ],
            "confidence": confidence,
            "assumptions": [
                str(item)[:300] for item in (result.get("assumptions", []) or [])[:12]
            ],
            "summary": str(result.get("summary", "No summary returned."))[:1500],
            "model": model,
        }
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("NVIDIA NIM returned an invalid traffic-impact forecast.") from exc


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
              "quantity keys within supplied maximums and add a bounded spatial layout. Each output must cite a "
              "source_id from the candidate list. Do not claim measured traffic, safety, health, emissions, "
              "environmental, or ridership effects. The layout must describe a complete connected community grid: "
              "main_street_interval means blocks between arterials (2-6), block_spacing_m is 90-260, "
              "street_width_m is 12-24, grid_rotation_deg is -45 to 45, entrance_side is north/south/east/west, "
              "and zones maps residential/civic/commercial/green to north/south/east/west/center. "
              "Return only JSON: {\"designs\":[{\"source_id\":\"candidate id\",\"name\":\"short name\","
              "\"rationale\":\"short explanation\",\"quantities\":{\"known_key\":0},"
              "\"layout\":{\"grid_rotation_deg\":0,\"block_spacing_m\":180,\"street_width_m\":18,"
              "\"main_street_interval\":3,\"entrance_side\":\"south\","
              "\"zones\":{\"residential\":\"center\",\"civic\":\"north\",\"commercial\":\"south\",\"green\":\"east\"}}}]}.\n"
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
            layout = item.get("layout")
            if not isinstance(layout, dict):
                layout = {}
            try:
                rotation = float(layout.get("grid_rotation_deg", 0))
                block_spacing = float(layout.get("block_spacing_m", 180))
                street_width = float(layout.get("street_width_m", 18))
                main_interval = int(layout.get("main_street_interval", 3))
            except (TypeError, ValueError):
                raise ValueError("A generated spatial layout has invalid numeric fields.")
            if not math.isfinite(rotation) or not -45 <= rotation <= 45:
                raise ValueError("The generated grid rotation is outside the local bounds.")
            if not math.isfinite(block_spacing) or not 90 <= block_spacing <= 260:
                raise ValueError("The generated block spacing is outside the local bounds.")
            if not math.isfinite(street_width) or not 12 <= street_width <= 24:
                raise ValueError("The generated street width is outside the local bounds.")
            if main_interval not in range(2, 7):
                raise ValueError("The generated main-street interval is outside the local bounds.")
            entrance = str(layout.get("entrance_side", "south")).lower()
            if entrance not in {"north", "south", "east", "west"}:
                raise ValueError("The generated entrance side is unsupported.")
            zones = layout.get("zones")
            valid_zones = {"north", "south", "east", "west", "center"}
            if not isinstance(zones, dict):
                zones = {
                    "residential": "center",
                    "civic": "north",
                    "commercial": "south",
                    "green": "east",
                }
            clean_zones = {}
            for use in ("residential", "civic", "commercial", "green"):
                zone = str(zones.get(use, "center")).lower()
                if zone not in valid_zones:
                    raise ValueError("The generated land-use zone is unsupported.")
                clean_zones[use] = zone
            source = next((item for item in candidates if str(item.get("id")) == source_id), {})
            clean_layout = {
                "grid_rotation_deg": rotation,
                "block_spacing_m": block_spacing,
                "street_width_m": street_width,
                "main_street_interval": main_interval,
                "entrance_side": entrance,
                "zones": clean_zones,
            }
            proposals.append({"id": f"nim-proposal-{index}-{source_id}", "name": name,
                              "kind": "ai_proposal", "source_candidate_id": source_id,
                              "rationale": rationale, "quantities": clean_quantities,
                              "layout": clean_layout,
                              "requirements": source.get("requirements"),
                              "land_use": source.get("land_use"),
                              "ai_generated": True,
                              "assumptions": ["Generated by NVIDIA NIM from local alternatives and bounded quantity ranges.",
                                              "Review the suggested scope and cost assumptions before use."]})
        return proposals
    except requests.RequestException as exc:
        raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"NVIDIA NIM returned an invalid design proposal: {exc}") from exc

