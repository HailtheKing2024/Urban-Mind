"""UrbanMind account-backed urban planning workspace."""

from datetime import datetime, timezone
from collections.abc import Mapping
import time

import networkx as nx
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

from agent.nvidia_nim import DEFAULT_MODEL, api_key, generate_design_proposals, rank_designs, predict_traffic_impacts
from agent.optimizer import optimize_designs
from analysis.accessibility import summarize_features
from analysis.environment import summarize_environment
from analysis.network_analysis import analyze_network
from analysis.network_analysis import merge_google_visual_infrastructure
from data.google_infrastructure import inspect_graph_infrastructure
from analysis.traffic_estimation import summarize_traffic
from analysis.traffic_prediction import predict_future_traffic, summarize_traffic_csv
from analysis.urban_problems import identify_needs
from costs.estimator import estimate_design_cost
from costs.unit_costs import COST_ITEMS, default_unit_overrides
from data.network_loader import AREA_WIDTHS_M, load_drive_network
from data.geographic_data import resolve_location
from data.transit_data import summarize_transit
from data.urban_features import load_supporting_features
from design.map_editor import validate_boundary
from network.modifications import close_route_segment
from network.routing import calculate_route
from planning.community_planner import generate_community_designs
from planning.improvement_planner import generate_improvement_designs
from projects.manager import create_project, list_projects, load_project, update_project
from projects.storage import (
    StorageError,
    list_local_projects,
    migrate_local_projects_to_convex,
    set_session_auth_token,
)
from reports.generator import project_report, report_json, report_markdown
from simulation.comparison import compare_designs
from simulation.environment import estimate_emissions
from simulation.simulator import simulate_design
from visualization.maps import network_map
from visualization.project_map import project_map
from visualization.google_map import google_map
from data.google_client import google_engine_enabled

st.set_page_config(
    page_title="UrbanMind · Planning workspace",
    page_icon=":material/location_city:",
    layout="wide",
)
#MODEL CONFIG
MODEL_OPTIONS = {
    "Nemotron 3.5 Bolt E4B": "nvidia/nemotron-3.5-bolt-e4b",
    "Kimi K3.1 Pro": "moonshotai/kimi-k3.1-pro",
"Minimax M3.1 Flash": "minimaxai/minimax-m3.1-flash",
}
#OBJECTIVE AND PROBLEM LABELS
OBJECTIVE_LABELS = {
    "traffic": "Traffic and connectivity", "walking": "Walking access", "cycling": "Cycling access",
    "transit": "Public transport", "environment": "Green space", "community": "Community facilities",
    "cost": "Cost control",
}
PROBLEM_LABELS = {**OBJECTIVE_LABELS, "connectivity": "Street connectivity",
                  "roads": "Road condition and connectivity", "trails": "Trails and paths"}
ISSUE_LABELS = {key: label for key, label in PROBLEM_LABELS.items() if key != "cost"}
NAV_ITEMS = ["City Explorer", "Analysis", "Design Studio", "Cost Estimator", "Simulation Lab", "AI Planner", "Comparison", "Reports"]
PROJECT_TYPE_OPTIONS = ["City improvement", "New community"]

#AUTH CONFIG
def _auth_configuration() -> tuple[Mapping, dict[str, Mapping]]:
    try:
        auth = st.secrets.get("auth")
    except (FileNotFoundError, KeyError):
        return {}, {}
    if not isinstance(auth, Mapping) or not all(
        auth.get(key)
        for key in ("redirect_uri", "cookie_secret", "client_id", "client_secret", "server_metadata_url")
    ):
        if not isinstance(auth, Mapping) or not all(
            auth.get(key)
            for key in ("redirect_uri", "cookie_secret")
        ):
            return {}, {}

    providers = {}
    for provider_name in ("google", "email", "emailsignup"):
        provider = auth.get(provider_name)
        if isinstance(provider, Mapping) and all(
            provider.get(key)
            for key in ("client_id", "client_secret", "server_metadata_url")
        ):
            providers[provider_name] = provider

    if not providers and all(
        auth.get(key)
        for key in ("client_id", "client_secret", "server_metadata_url")
    ):
        providers["google"] = auth

    return auth, providers

#AUTHENTICATION FUNCTIONS
def _require_authenticated_user() -> None:
    _, providers = _auth_configuration()
    if not providers:
        if st.session_state.get("urbanmind_auth_page", False):
            _account_page({})
        else:
            _landing_page(authenticated=False)
        st.stop()
    if not st.user.is_logged_in:
        if st.session_state.get("urbanmind_auth_page", False):
            _account_page(providers)
        else:
            _landing_page(authenticated=False)
        st.stop()
    expires_at = st.user.get("exp")
    if isinstance(expires_at, (int, float)) and expires_at <= time.time():
        st.logout()
        st.stop()
    try:
        identity_token = st.user.tokens["id"]
    except (KeyError, AttributeError):
        st.error(
            "Sign-in is configured, but the identity token is not exposed.",
            icon=":material/error:",
        )
        st.caption("Add `expose_tokens = \"id\"` to the `[auth]` section in Streamlit secrets.")
        st.stop()
    set_session_auth_token(identity_token)

#UTILITIES
def _money(value):
    return f"${float(value):,.0f}"


def _graph_key(project):
    return f"urbanmind_graph_{project['id']}"


def _get_graph(project):
    return st.session_state.get(_graph_key(project))


def _fetch_graph(project):
    with st.spinner(f"Loading the {project['area_width_m']:,} m street network around {project['location']}…"):
        graph = load_drive_network(project["location"], int(project["area_width_m"]))
    st.session_state[_graph_key(project)] = graph
    return graph

#GRAPH 
def _ensure_graph(project):
    graph = _get_graph(project)
    if graph is not None:
        return graph
    try:
        return _fetch_graph(project)
    except Exception as exc:
        st.caption(f"Real-network context could not be loaded: {exc}")
        return None

#MAP RENDER
def _render_google_project_map(graph, features):
    if not google_engine_enabled():
        return False
    center = None
    if graph is not None and graph.number_of_nodes():
        nodes = list(graph.nodes(data=True))
        center = (
            sum(float(data["y"]) for _, data in nodes) / len(nodes),
            sum(float(data["x"]) for _, data in nodes) / len(nodes),
        )
    if center is None:
        return False
    feature_collection = {"type": "FeatureCollection", "features": []}
    for item in (features or {}).get("items", [])[:250]:
        lat = item.get("lat")
        lon = item.get("lon")
        if lat is None or lon is None:
            continue
        feature_collection["features"].append({
            "type": "Feature",
            "properties": {
                "name": item.get("name", ""),
                "fill": "#16a34a" if item.get("category") == "green" else "#2563eb",
            },
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
        })
    google_map(center, zoom=15, height=460, geojson=feature_collection)
    return True

#GEO DATA
def _google_project_geojson(graph, features, boundary=None, proposed_network=None):
    feature_collection = {"type": "FeatureCollection", "features": []}

    if graph is not None and graph.number_of_edges():
        for u, v, edge_data in list(graph.edges(data=True))[:2500]:
            u_data = graph.nodes.get(u, {})
            v_data = graph.nodes.get(v, {})
            ux, uy = u_data.get("x"), u_data.get("y")
            vx, vy = v_data.get("x"), v_data.get("y")
            if ux is None or uy is None or vx is None or vy is None:
                continue
            highway = edge_data.get("highway", "road")
            if isinstance(highway, list):
                highway = highway[0] if highway else "road"
            major = str(highway) in {"motorway", "motorway_link", "trunk", "trunk_link",
                                     "primary", "primary_link"}
            feature_collection["features"].append({
                "type": "Feature",
                "properties": {
                    "fill": "#6d4d32" if major else "#737b82",
                    "stroke": "#6d4d32" if major else "#737b82",
                    "stroke-width": 4 if major else 2,
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[float(ux), float(uy)], [float(vx), float(vy)]],
                },
            })

    for item in (features or {}).get("items", [])[:250]:
        lat = item.get("lat")
        lon = item.get("lon")
        if lat is None or lon is None:
            continue
        feature_collection["features"].append({
            "type": "Feature",
            "properties": {
                "name": item.get("name", ""),
                "fill": "#16a34a" if item.get("category") == "green" else "#2563eb",
                "stroke": "#16a34a" if item.get("category") == "green" else "#2563eb",
            },
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
        })

    if boundary:
        feature_collection["features"].append({
            "type": "Feature",
            "properties": {"fill": "#2563eb", "stroke": "#1d4ed8", "stroke-width": 3},
            "geometry": boundary["geometry"],
        })
    if proposed_network:
        for feature in proposed_network.get("features", []):
            copied = dict(feature)
            copied["properties"] = {
                **(feature.get("properties") or {}),
                "fill": "#d97706",
                "stroke": "#d97706",
                "stroke-width": 4,
            }
            feature_collection["features"].append(copied)
    return feature_collection

#SAVING FUNCTIONS
def _update_project(project, **fields):
    try:
        return update_project(project, **fields)
    except StorageError as exc:
        st.error(f"Could not save this project: {exc}", icon=":material/cloud_off:")
        st.stop()


#ANALYSIS FUNCTIONS
def _run_analysis(project, graph):
    network = analyze_network(graph)
    access = summarize_features(None)
    environment = summarize_environment(None)
    needs = identify_needs(network, access, environment, supporting_features_available=False)
    project["analysis"] = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Local OSM extract or OSMnx with Google geocoding", "network": network, "features": None,
        "features_loaded": False, "access": access, "environment": environment,
        "transit": summarize_transit(None),
        "traffic": summarize_traffic(), "needs": needs,
        "feature_query_error": None,
        "coverage_note": (
            "Street-network measures use local OSM extracts or OSMnx road data. "
            "Public facilities use Google Places when configured."
        ),
    }
    return _update_project(project, analysis=project["analysis"])

#ASSET LOADING
def _load_city_assets(project, include_buildings=False):
    features = load_supporting_features(project["location"], int(project["area_width_m"]), include_buildings)
    analysis = dict(project.get("analysis") or {})
    if not analysis.get("network"):
        graph = _get_graph(project) or _fetch_graph(project)
        analysis["network"] = analyze_network(graph)
    access = summarize_features(features)
    environment = summarize_environment(features)
    needs = identify_needs(analysis["network"], access, environment, supporting_features_available=True)
    analysis.update({"features": features, "features_loaded": True, "access": access,
                     "environment": environment, "transit": summarize_transit(features),
                     "needs": needs, "feature_query_error": None,
                     "coverage_note": (
                         "Public facilities use Google Places when configured. "
                         "Building footprints, trails, and green polygons may use optional OSM detail."
                     )})
    return _update_project(project, analysis=analysis)


def _format_project_type(project):
    return "New community" if project.get("project_type") == "New community" else "City improvement"


def _account_page(providers: dict[str, Mapping]) -> None:
    st.badge("Account access", icon=":material/account_circle:", color="orange")
    st.title("Welcome to UrbanMind", icon=":material/lock:")
    st.write(
        "Sign in to open your saved studies, or create an account to start a private planning workspace."
    )
    if not providers:
        st.error(
            "Account sign-in is not configured for this deployment yet.",
            icon=":material/error:",
        )
        st.caption("Project access remains private until Google or email OIDC is configured.")
    else:
        with st.container(border=True):
            auth_mode = st.segmented_control(
                "Account access",
                ["Sign in", "Create account"],
                key="urbanmind_auth_mode",
            )
            is_signup = auth_mode == "Create account"
            google_label = "Create account with Google" if is_signup else "Continue with Google"
            email_provider = "emailsignup" if is_signup and "emailsignup" in providers else "email"
            email_label = "Create account with email" if is_signup else "Continue with email"
            if "google" in providers and st.button(
                google_label,
                icon=":material/login:",
                type="primary",
                width="stretch",
            ):
                st.login("google")
            if email_provider in providers and st.button(
                email_label,
                icon=":material/mail:",
                width="stretch",
            ):
                st.login(email_provider)
    if st.button("Back to home", icon=":material/arrow_back:", width="content"):
        st.session_state["urbanmind_auth_page"] = False
        st.rerun()


def _account_menu() -> None:
    """Top-right account popover: display name, settings, and sign out."""
    from projects.storage import StorageError, get_user_profile, save_user_profile

    email = st.user.get("email") or ""
    profile = st.session_state.get("urbanmind_profile")
    if profile is None:
        try:
            profile = get_user_profile() or {}
            st.session_state["urbanmind_profile"] = profile
        except Exception:
            profile = {}
            st.session_state["urbanmind_profile"] = profile

    display_name = str((profile or {}).get("display_name") or st.user.get("name") or email or "Account")
    placeholder_name = str(st.user.get("name") or "Your name")
    with st.container(horizontal=True, horizontal_alignment="right"):
        with st.popover(display_name, icon=":material/account_circle:"):
            if email:
                st.caption(f"Signed in as **{email}**")
            new_name = st.text_input(
                "Display name",
                value=(profile or {}).get("display_name") or "",
                max_chars=40,
                placeholder=placeholder_name,
                help="Shown instead of your email address on the account menu.",
            )
            if st.button("Save settings", icon=":material/save:", width="stretch"):
                try:
                    saved = save_user_profile(display_name=new_name)
                    st.session_state["urbanmind_profile"] = saved
                    st.toast("Account settings saved.", icon=":material/check_circle:")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc), icon=":material/error:")
                except StorageError as exc:
                    st.error(f"Could not save settings: {exc}", icon=":material/cloud_off:")
            st.divider()
            if st.button("Sign out", icon=":material/logout:", width="stretch"):
                st.session_state.pop("urbanmind_profile", None)
                st.logout()


def _landing_page(*, authenticated: bool):
    st.html(
        """
        <style>
          .urbanmind-hero {
            display: grid;
            grid-template-columns: minmax(0, 1.15fr) minmax(280px, 0.85fr);
            gap: 2.5rem;
            align-items: center;
            min-height: 420px;
            padding: clamp(2rem, 5vw, 4.5rem);
            overflow: hidden;
            border: 1px solid #4b665a;
            border-radius: 1.5rem;
            background: #183128;
            color: #fff8ed;
            box-shadow: 0 24px 70px rgba(24, 49, 40, 0.18);
          }
          .urbanmind-kicker {
            margin: 0 0 1rem;
            color: #f3b07a;
            font-size: 0.78rem;
            font-weight: 700;
            letter-spacing: 0.14em;
            text-transform: uppercase;
            animation: urbanmind-rise 650ms ease-out both;
          }
          .urbanmind-hero h1 {
            max-width: 760px;
            margin: 0;
            color: #fff8ed;
            font-size: clamp(2.6rem, 5.6vw, 5.2rem);
            font-weight: 720;
            letter-spacing: -0.055em;
            line-height: 0.98;
            animation: urbanmind-rise 700ms 80ms ease-out both;
          }
          .urbanmind-hero h1 em {
            color: #f3b07a;
            font-style: normal;
          }
          .urbanmind-lede {
            max-width: 650px;
            margin: 1.4rem 0 0;
            color: #dce8df;
            font-size: clamp(1rem, 1.8vw, 1.22rem);
            line-height: 1.6;
            animation: urbanmind-rise 700ms 160ms ease-out both;
          }
          .urbanmind-network {
            position: relative;
            min-height: 285px;
            border: 1px solid rgba(255, 248, 237, 0.16);
            border-radius: 1.15rem;
            background: #10251d;
            color: #fff8ed;
            overflow: hidden;
            animation: urbanmind-rise 800ms 180ms ease-out both;
            isolation: isolate;
          }
          .urbanmind-workflow {
            position: absolute;
            inset: 24px;
            display: grid;
            grid-template-rows: auto 1fr auto;
            gap: 16px;
          }
          .urbanmind-workflow-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 10px;
            border-bottom: 1px solid rgba(255, 248, 237, 0.12);
            color: #dce8df;
          }
          .urbanmind-workflow-head strong {
            font-size: 0.78rem;
          }
          .urbanmind-status {
            color: #f3b07a;
            font-size: 0.62rem;
            font-weight: 800;
          }
          .urbanmind-stages {
            position: relative;
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
            align-items: center;
          }
          .urbanmind-stages::before {
            position: absolute;
            content: "";
            left: 15%;
            right: 15%;
            top: 39px;
            height: 1px;
            background: rgba(255, 248, 237, 0.16);
          }
          .urbanmind-stage {
            position: relative;
            z-index: 1;
            min-height: 158px;
            padding: 12px;
            border: 1px solid rgba(255, 248, 237, 0.12);
            border-radius: 12px;
            background: rgba(255, 248, 237, 0.055);
            opacity: 0.38;
            transform: translateY(5px);
          }
          .urbanmind-stage:nth-of-type(1) { animation: urbanmind-stage-one 8.4s infinite; }
          .urbanmind-stage:nth-of-type(2) { animation: urbanmind-stage-two 8.4s infinite; }
          .urbanmind-stage:nth-of-type(3) { animation: urbanmind-stage-three 8.4s infinite; }
          .urbanmind-stage-icon {
            width: 54px;
            height: 54px;
            display: grid;
            place-items: center;
            margin: 0 auto 9px;
            border: 1px solid rgba(255, 248, 237, 0.16);
            border-radius: 50%;
            background: #183128;
            color: #f3b07a;
            font-size: 0.72rem;
            font-weight: 800;
          }
          .urbanmind-stage strong {
            display: block;
            color: #fff8ed;
            font-size: 0.72rem;
            text-align: center;
          }
          .urbanmind-stage small {
            display: block;
            min-height: 38px;
            margin-top: 6px;
            color: #bcd4c4;
            font-size: 0.64rem;
            line-height: 1.35;
            text-align: center;
          }
          .urbanmind-progress {
            display: flex;
            gap: 6px;
          }
          .urbanmind-progress span {
            flex: 1;
            height: 3px;
            border-radius: 999px;
            background: rgba(255, 248, 237, 0.12);
            overflow: hidden;
          }
          .urbanmind-progress span::after {
            content: "";
            display: block;
            width: 100%;
            height: 100%;
            background: #f3b07a;
            transform: scaleX(0);
            transform-origin: left;
            animation: urbanmind-progress 8.4s infinite;
          }
          .urbanmind-progress span:nth-child(2)::after { animation-delay: 2.8s; }
          .urbanmind-progress span:nth-child(3)::after { animation-delay: 5.6s; }
          }
          @keyframes urbanmind-rise {
            from { opacity: 0; transform: translateY(18px); }
            to { opacity: 1; transform: translateY(0); }
          }
          @keyframes urbanmind-mapline {
            to { clip-path: inset(0 0 0 0); }
          }
          @keyframes urbanmind-metric-in {
            to { opacity: 1; transform: translateX(0); }
          }
          @keyframes urbanmind-stage-one {
            0%, 28%, 100% { opacity: 1; transform: translateY(0); border-color: rgba(243, 176, 122, 0.55); }
            29%, 99% { opacity: 0.38; transform: translateY(5px); border-color: rgba(255, 248, 237, 0.12); }
          }
          @keyframes urbanmind-stage-two {
            0%, 28% { opacity: 0.38; transform: translateY(5px); border-color: rgba(255, 248, 237, 0.12); }
            29%, 62%, 100% { opacity: 1; transform: translateY(0); border-color: rgba(243, 176, 122, 0.55); }
            63%, 99% { opacity: 0.38; transform: translateY(5px); border-color: rgba(255, 248, 237, 0.12); }
          }
          @keyframes urbanmind-stage-three {
            0%, 62% { opacity: 0.38; transform: translateY(5px); border-color: rgba(255, 248, 237, 0.12); }
            63%, 94%, 100% { opacity: 1; transform: translateY(0); border-color: rgba(243, 176, 122, 0.55); }
            95%, 99% { opacity: 0.38; transform: translateY(5px); border-color: rgba(255, 248, 237, 0.12); }
          }
          @keyframes urbanmind-progress {
            0%, 7% { transform: scaleX(0); }
            32%, 100% { transform: scaleX(1); }
          }
          @media (max-width: 760px) {
            .urbanmind-hero {
              grid-template-columns: 1fr;
              min-height: auto;
              padding: 1.75rem;
            }
            .urbanmind-network {
              min-height: 220px;
            }
            .urbanmind-stages {
              gap: 5px;
            }
          }
          @media (prefers-reduced-motion: reduce) {
            .urbanmind-kicker,
            .urbanmind-hero h1,
            .urbanmind-lede,
            .urbanmind-network {
              animation: none;
            }
            .urbanmind-stage,
            .urbanmind-progress span::after {
              animation: none;
            }
            .urbanmind-stage {
              opacity: 1;
              transform: none;
            }
          }
        </style>
        <section class="urbanmind-hero" aria-labelledby="urbanmind-hero-title">
          <div>
            <p class="urbanmind-kicker">Planning intelligence for better places</p>
            <h1 id="urbanmind-hero-title">Turn local context into <em>clearer decisions.</em></h1>
            <p class="urbanmind-lede">
              Map the streets, test practical alternatives, compare costs, and explain the
              trade-offs behind your recommendations in one focused workspace.
            </p>
          </div>
          <div class="urbanmind-network" aria-hidden="true">
            <div class="urbanmind-workflow">
              <div class="urbanmind-workflow-head">
                <strong>Planning workflow</strong>
                <span class="urbanmind-status">From evidence to decision</span>
              </div>
              <div class="urbanmind-stages">
                <div class="urbanmind-stage">
                  <div class="urbanmind-stage-icon">01</div>
                  <strong>Map context</strong>
                  <small>Street network, facilities and existing conditions</small>
                </div>
                <div class="urbanmind-stage">
                  <div class="urbanmind-stage-icon">02</div>
                  <strong>Test alternatives</strong>
                  <small>Compare scope, cost and planning trade-offs</small>
                </div>
                <div class="urbanmind-stage">
                  <div class="urbanmind-stage-icon">03</div>
                  <strong>Explain decisions</strong>
                  <small>Turn assumptions into a clear planning report</small>
                </div>
              </div>
              <div class="urbanmind-progress"><span></span><span></span><span></span></div>
            </div>
          </div>
        </section>
        """
    )
    with st.container(horizontal=True, gap="medium"):
        if authenticated:
            if st.button(
                "Start planning",
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
            ):
                st.session_state["urbanmind_landing_complete"] = True
                st.rerun()
            if st.button(
                "View projects",
                icon=":material/folder_open:",
                width="stretch",
            ):
                st.session_state["urbanmind_landing_complete"] = True
                st.rerun()
        elif st.button(
            "Sign in / create account",
            icon=":material/account_circle:",
            type="primary",
            width="stretch",
        ):
            st.session_state["urbanmind_auth_page"] = True
            st.rerun()

    st.space("large")
    st.subheader("A connected planning workflow", icon=":material/route:")
    feature_columns = st.columns(3, gap="large")
    features = [
        (
            "Map the context",
            "explore",
            "Bring in compact street networks and mapped facilities without losing sight of data gaps.",
        ),
        (
            "Compare alternatives",
            "design_services",
            "Shape measurable options, edit quantities, and test cost scenarios against the project budget.",
        ),
        (
            "Explain the outcome",
            "analytics",
            "Turn assumptions, evidence, estimates, and recommendations into a clear report.",
        ),
    ]
    for column, (title, icon, description) in zip(feature_columns, features):
        with column.container(border=True, height="stretch"):
            st.markdown(f":material/{icon}:")
            st.markdown(f"**{title}**")
            st.write(description)

    st.caption(
        "Built for early-stage planning. Results are illustrative and should be reviewed "
        "with local data and qualified professionals."
    )


def _workspace_home():
    st.badge("Neighborhood planning workspace", icon=":material/location_city:", color="orange")
    st.title("UrbanMind", icon=":material/map:")
    st.write(
        "Turn mapped city context into a clear planning study. Explore the street network, "
        "compare practical alternatives, and document the trade-offs behind your recommendations."
    )
    st.caption("Cloud-saved projects · Google Maps and Places when configured · Local OSM street context · Transparent planning estimates")
    st.space("medium")
    with st.container(border=True):
        st.subheader("Create a planning study", icon=":material/add_circle:")
        st.caption("Start with the place and scope. You can refine assumptions as the evidence comes in.")
        project_type = st.segmented_control(
            "Project type",
            PROJECT_TYPE_OPTIONS,
            default="City improvement",
            key="create_project_type",
        ) or "City improvement"
        if google_engine_enabled():
            st.session_state.setdefault("create_location", "Berkeley, California, USA")
            with st.expander("Pick a location on Google Maps", expanded=False):
                picked = google_map(
                    (37.8710, -122.2730),
                    zoom=12,
                    height=420,
                    allow_pick=True,
                    key="create_location_google_map",
                )
                selected_location = picked.get("selected_location")
                if selected_location:
                    selected_value = str(selected_location.get("value", "")).strip()
                    if selected_value:
                        st.session_state["create_location"] = selected_value
                        st.caption(
                            f"Selected: {float(selected_location['lat']):.6f}, "
                            f"{float(selected_location['lng']):.6f}"
                        )
        with st.form("create_project_form", border=False):
            identity = st.columns([1.4, 1], gap="large")
            with identity[0]:
                name = st.text_input(
                    "Project name",
                    placeholder="e.g. Downtown access plan",
                    max_chars=100,
                    required=True,
                )
            with identity[1]:
                if google_engine_enabled():
                    location = st.text_input(
                        "City, neighborhood, or coordinates",
                        key="create_location",
                        required=True,
                        help="Use a place name, decimal coordinates such as 37.8708, -122.2729, DMS coordinates, or pick a spot on Google Maps.",
                    )
                else:
                    location = st.text_input(
                        "City, neighborhood, or coordinates",
                        value="Berkeley, California, USA",
                        required=True,
                        help="Use a place name or decimal/DMS coordinates.",
                    )
            description = st.text_area(
                "Study brief",
                placeholder="What should this planning study investigate?",
                max_chars=1000,
            )
            scope = st.columns([1, 1, 1.4], gap="large")
            with scope[0]:
                area_width = st.selectbox(
                    "Street network area",
                    AREA_WIDTHS_M,
                    index=0,
                    format_func=lambda value: f"{value:,} m square · compact"
                    if value == 800
                    else f"{value / 1000:g} km square",
                )
            with scope[1]:
                budget_default = 6_500_000_000 if project_type == "New community" else 5_000_000
                budget = st.number_input(
                    "Planning budget (USD)",
                    min_value=0,
                    value=budget_default,
                    step=250_000 if project_type == "City improvement" else 50_000_000,
                )
            with scope[2]:
                objective_labels = st.multiselect(
                    "Project objectives",
                    list(OBJECTIVE_LABELS.values()),
                    default=["Walking access", "Cost control"],
                )
            community = {}
            problems = []
            if project_type == "New community":
                st.markdown("**Community brief**")
                community_inputs = st.columns(3, gap="large")
                with community_inputs[0]:
                    population = st.number_input("Target population", min_value=100, max_value=1_000_000, value=15000, step=500)
                    density = st.number_input("Residential density (homes per hectare)", min_value=1.0, max_value=100.0, value=30.0, step=5.0)
                with community_inputs[1]:
                    household_size = st.number_input("Average household size", min_value=1.0, max_value=8.0, value=2.4, step=0.1)
                    housing_types = st.multiselect("Housing types", ["Apartments", "Townhomes", "Detached", "Accessory units"], default=["Apartments", "Townhomes", "Detached"])
                with community_inputs[2]:
                    transit_preference = st.selectbox("Transit preference", ["Frequent bus", "Bus rapid transit", "Rail connection", "Flexible / undecided"])
                    road_standard = st.selectbox("Street approach", ["Connected local street grid", "Low-speed neighborhood streets", "Transit-oriented main streets"])
                col_a, col_b = st.columns(2)
                with col_a:
                    commercial_share = st.slider("Commercial land share", 0.02, 0.20, 0.06, 0.01)
                    green_share = st.slider("Parks and green space share", 0.08, 0.35, 0.16, 0.01)
                    schools = st.number_input("Schools", min_value=0, max_value=100, value=max(1, round(population / 8000)))
                with col_b:
                    community_facilities = st.number_input("Other public facilities", min_value=0, max_value=100, value=2)
                    transit_stops = st.number_input("Transit stops", min_value=0, max_value=200, value=max(1, round(population / 5000)))
                    cycleway_share = st.slider("Street length with cycleways", 0.0, 1.0, 0.65, 0.05)
                pedestrian_priority = st.selectbox("Walking and cycling approach", ["Protected routes and continuous sidewalks", "Pedestrian-first shared streets", "Balanced local access"])
                community = {"population": int(population), "density_homes_per_ha": float(density),
                             "household_size": float(household_size), "housing_types": housing_types,
                             "commercial_share": float(commercial_share), "green_share": float(green_share),
                             "schools": int(schools), "community_facilities": int(community_facilities),
                             "transit_stops": int(transit_stops), "cycleway_share": float(cycleway_share),
                             "transit_preference": transit_preference, "road_standard": road_standard,
                             "pedestrian_priority": pedestrian_priority}
            else:
                selected_problems = st.multiselect("Problems to investigate", list(ISSUE_LABELS.values()),
                                                   default=["Walking access", "Public transport", "Cycling access"])
                problems = [key for key, label in ISSUE_LABELS.items() if label in selected_problems]
            submitted = st.form_submit_button(
                "Create project",
                icon=":material/add:",
                type="primary",
                width="stretch",
            )
            if submitted:
                try:
                    objectives = [key for key, label in OBJECTIVE_LABELS.items() if label in objective_labels]
                    item = create_project(name=name, description=description, location=location,
                                          project_type=project_type, objectives=objectives,
                                          budget_usd=float(budget), area_width_m=int(area_width),
                                          community=community, problems=problems)
                    st.session_state["urbanmind_project_id"] = item["id"]
                    st.session_state["urbanmind_page"] = NAV_ITEMS[0]
                    st.success("Project created and saved.")
                    st.rerun()
                except (ValueError, StorageError) as exc:
                    st.error(str(exc))

    st.space("large")
    local_projects = list_local_projects()
    if local_projects:
        with st.container(border=True):
            st.subheader("Import existing studies", icon=":material/upload:")
            st.write(
                f"Found {len(local_projects)} local JSON project(s). "
                "Import them into your signed-in account without deleting the original files."
            )
            if st.button(
                "Import local projects",
                icon=":material/cloud_upload:",
                type="primary",
            ):
                try:
                    result = migrate_local_projects_to_convex(dry_run=False)
                except StorageError as exc:
                    st.error(str(exc), icon=":material/error:")
                else:
                    st.success(
                        f"Imported {result['copied']} project(s); "
                        f"{result['already_present']} already matched."
                    )
                    st.rerun()

    st.space("small")
    st.subheader("Your projects", icon=":material/folder:")
    st.caption("Open a saved study or continue where you left off.")
    try:
        projects = list_projects()
    except StorageError as exc:
        st.error(f"Could not load projects: {exc}", icon=":material/cloud_off:")
        projects = []
    if not projects:
        with st.container(border=True):
            st.markdown(":material/description:")
            st.markdown("**No studies yet**")
            st.caption("Create your first project above. It will appear here with its type, location, and latest details.")
    else:
        project_grid = st.grid("auto", min_column_width=280, gap="medium")
        for item in projects:
            with project_grid.cell():
                with st.container(border=True, height="stretch"):
                    st.badge(
                        _format_project_type(item),
                        icon=":material/location_city:",
                        color="orange",
                    )
                    st.markdown(f"### {item['name']}")
                    st.caption(item["location"])
                    if item.get("description"):
                        st.write(item["description"])
                    st.space("stretch")
                    if st.button(
                        "Open project",
                        icon=":material/arrow_forward:",
                        key=f"open_{item['id']}",
                        type="primary",
                        width="stretch",
                    ):
                        st.session_state["urbanmind_project_id"] = item["id"]
                        st.session_state["urbanmind_page"] = NAV_ITEMS[0]
                        st.rerun()
    st.space("large")
    st.subheader("From context to report", icon=":material/route:")
    st.caption("A simple workflow keeps the evidence and assumptions visible at every step.")
    col_a, col_b, col_c = st.columns(3)
    with col_a.container(border=True):
        st.markdown(":material/explore:")
        st.markdown("**1 · Explore**")
        st.write("Map streets, facilities, transit stops, and green features from OpenStreetMap.")
    with col_b.container(border=True):
        st.markdown(":material/design_services:")
        st.markdown("**2 · Plan and estimate**")
        st.write("Create alternatives from measurable quantities with editable cost assumptions.")
    with col_c.container(border=True):
        st.markdown(":material/analytics:")
        st.markdown("**3 · Compare and report**")
        st.write("Screen scope and budget, then export a transparent planning study.")
    st.caption("Map data © OpenStreetMap contributors · Price assumptions are illustrative · Traffic and transit service are not microsimulated.")


def _city_explorer(project):
    st.title("City Explorer")
    st.caption(f"{project['location']} · {project['area_width_m']:,} m square street-network context")
    graph = _get_graph(project)
    intro, action = st.columns([3, 1], vertical_alignment="bottom")
    with intro:
        st.write("Load a compact drivable street network. Supporting features are queried separately during analysis.")
    with action:
        if st.button("Load or refresh map", type="primary", width="stretch"):
            try:
                graph = _fetch_graph(project)
                st.success(f"Loaded {graph.number_of_nodes():,} intersections and {graph.number_of_edges():,} directed links.")
            except Exception as exc:
                st.error(str(exc), icon=":material/cloud_off:")
        if not ((project.get("analysis") or {}).get("features_loaded")):
            if st.button("Load buildings & map assets", width="stretch"):
                try:
                    project = _load_city_assets(project, include_buildings=True)
                    st.success("Loaded mapped buildings, green areas, trails, and civic facilities.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not load supporting map assets: {exc}", icon=":material/cloud_off:")
    if graph is None:
        st.info("Load the map to explore the project area. The compact area is the fastest first import.")
        return
    metrics = st.columns(3)
    metrics[0].metric("Intersections", f"{graph.number_of_nodes():,}", border=True)
    metrics[1].metric("Directed road links", f"{graph.number_of_edges():,}", border=True)
    metrics[2].metric("Area width", f"{project['area_width_m']:,} m", border=True)
    is_community = project["project_type"] == "New community"
    if is_community:
        st.subheader("Draw the proposed development site")
        st.caption("Draw a polygon or rectangle anywhere in the mapped context. The site can include undeveloped land. Save the boundary to use its measured area in the community plan.")
    features = (project.get("analysis") or {}).get("features")
    with st.container(border=True):
        if google_engine_enabled() and graph is not None:
            nodes = list(graph.nodes(data=True))
            center = (
                sum(float(data["y"]) for _, data in nodes) / len(nodes),
                sum(float(data["x"]) for _, data in nodes) / len(nodes),
            )
            map_result = google_map(
                center,
                zoom=15,
                height=600,
                geojson=_google_project_geojson(
                    graph,
                    features,
                    project.get("site_boundary"),
                    project.get("proposed_network"),
                ),
                allow_draw=True,
                key=f"city_map_{project['id']}",
            )
        else:
            map_result = st_folium(project_map(
                graph,
                features,
                project.get("site_boundary"),
                allow_draw=True,
                allow_site_boundary=is_community,
                proposed_network=project.get("proposed_network"),
            ),
                                   height=600, width=1200, returned_objects=["all_drawings"],
                                   key=f"city_map_{project['id']}")
    drawings = (map_result or {}).get("all_drawings") or []
    if drawings:
        st.caption(f"{len(drawings)} drawn feature(s) on the map.")
        if st.button("Save map additions", type="primary", key=f"save_boundary_{project['id']}"):
            try:
                updates = {}
                polygon_drawings = [
                    item for item in drawings
                    if item.get("geometry", {}).get("type") in {"Polygon", "MultiPolygon"}
                ]
                line_drawings = [
                    item for item in drawings
                    if item.get("geometry", {}).get("type") in {"LineString", "MultiLineString"}
                ]
                if polygon_drawings:
                    boundary = validate_boundary(polygon_drawings[-1])
                    updates.update(site_boundary=boundary, designs=[], optimization={})
                if line_drawings:
                    updates["proposed_network"] = {
                        "type": "FeatureCollection",
                        "features": line_drawings,
                    }
                if not updates:
                    raise ValueError("Draw a site boundary or proposed road before saving.")
                project = _update_project(project, **updates)
                if polygon_drawings:
                    st.success(f"Site boundary saved · {boundary['area_ha']:.1f} hectares.")
                if line_drawings:
                    st.success(f"Saved {len(line_drawings)} proposed road addition(s).")
                st.rerun()
            except (ValueError, KeyError, TypeError) as exc:
                st.error(str(exc))
    if is_community:
        if project.get("site_boundary"):
            st.success(f"Saved proposed site · {project['site_boundary']['area_ha']:.1f} hectares.")
        else:
            st.warning("Draw and save a proposed site boundary before generating community alternatives.")
    else:
        if project.get("proposed_network"):
            st.caption(f"{len(project['proposed_network'].get('features', []))} proposed road addition(s) saved.")
        st.caption("Draw proposed roads or interchanges directly on the real street map, then save them.")
    st.caption("Street data © OpenStreetMap contributors. OpenStreetMap tags and features may be incomplete or out of date.")


def _analysis_page(project):
    st.title("Analysis")
    if google_engine_enabled():
        st.write("Street-network measures use mapped roads. Public facilities and transit stops load quickly from Google Places; building footprints and detailed polygons load separately from OSM.")
    else:
        st.write("Start with fast street-network measures. Public facilities, transit stops, building footprints, and green-space features load separately from OSM.")
    current = project.get("analysis") or {}
    col_a, col_b, col_c = st.columns([1, 1, 1])
    with col_a:
        btn_label = "Refresh street analysis" if current.get("network") else "Analyze street network"
        run_streets = st.button(btn_label, type="primary", width="stretch")
    with col_b:
        load_assets = st.button("Load mapped city assets · slower", width="stretch")
    with col_c:
        google_visual = st.button(
            "Check sidewalks & bicycles with Google",
            width="stretch",
            disabled=not google_engine_enabled(),
        )
    include_buildings = st.checkbox("Include all building footprints (largest query)", value=True,
                                    key=f"include_buildings_{project['id']}")
    if run_streets:
        try:
            graph = _get_graph(project)
            if graph is None:
                graph = _fetch_graph(project)
            with st.status("Analyzing Map context…", expanded=True) as status:
                status.write("Measuring street-network connectivity and tags.")
                project = _run_analysis(project, graph)
                status.update(label="City analysis saved", state="complete", expanded=False)
            st.rerun()
        except Exception as exc:
            st.error(f"Analysis could not be completed: {exc}")
    if load_assets:
        try:
            with st.status("Loading public facilities, transit, and green-space features…", expanded=True) as status:
                status.write("This is a separate feature query and may take a few minutes.")
                if include_buildings:
                    status.write("Building footprints are included and substantially increase response size.")
                project = _load_city_assets(project, include_buildings)
                status.update(label="Mapped city assets saved", state="complete", expanded=False)
            st.rerun()
        except Exception as exc:
            st.error(f"The supporting-feature query failed: {exc}")
    if google_visual:
        try:
            graph = _get_graph(project)
            if graph is None:
                graph = _fetch_graph(project)
            with st.status("Inspecting Google Street View samples…", expanded=True) as status:
                status.write("Fetching bounded road imagery and classifying visible sidewalk/bicycle evidence.")
                visual = inspect_graph_infrastructure(graph, limit=12)
                analysis = dict(project.get("analysis") or {})
                network = merge_google_visual_infrastructure(
                    analyze_network(graph),
                    visual,
                )
                analysis["network"] = network
                access = summarize_features(analysis.get("features") or {})
                environment = summarize_environment(analysis.get("features") or {})
                analysis["needs"] = identify_needs(
                    network,
                    access,
                    environment,
                    supporting_features_available=bool(analysis.get("features_loaded")),
                )
                analysis["coverage_note"] = (
                    "Street and tag evidence is OSM-based. "
                    "Sidewalk and bicycle observations are probabilistic Google Street View/Cloud Vision samples."
                )
                project = _update_project(project, analysis=analysis)
                status.update(label="Google visual infrastructure check saved", state="complete", expanded=False)
            st.rerun()
        except (RuntimeError, ValueError, requests.exceptions.RequestException) as exc:
            st.error(f"Google visual infrastructure check failed: {exc}")
    current = project.get("analysis") or {}
    if not current.get("network"):
        st.info("Run the street analysis to populate project evidence and candidate needs.")
        return
    network = current.get("network", {})
    access = current.get("access", {})
    env = current.get("environment", {})
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Intersections", f"{network.get('intersection_count', 0):,}", border=True)
    col2.metric("Mapped road length", f"{network.get('road_km_estimate', 0):.1f} km", border=True)
    col3.metric("Public-transport stops", f"{access.get('transit_stop_count', 0):,}", border=True)
    col4.metric("Mapped green space", f"{env.get('mapped_green_area_ha', 0):.1f} ha", border=True)
    visual = network.get("google_visual_infrastructure")
    if visual:
        st.subheader("Google visual sidewalk and bicycle screening")
        visual_cols = st.columns(4)
        visual_cols[0].metric("Roads sampled", f"{visual.get('sample_count', 0):,}", border=True)
        visual_cols[1].metric("Imagery inspected", f"{visual.get('inspected_count', 0):,}", border=True)
        visual_cols[2].metric("Likely sidewalk coverage", f"{visual.get('sidewalk_visual_coverage_pct', 0):.0f}%", border=True)
        visual_cols[3].metric("Likely bicycle coverage", f"{visual.get('bicycle_visual_coverage_pct', 0):.0f}%", border=True)
        st.caption(
            f"{visual.get('source', 'Google visual evidence')}. "
            f"{visual.get('no_imagery_count', 0)} of {visual.get('sample_count', 0)} samples had no usable Street View imagery."
        )
        with st.expander("Visual check limitations"):
            for limitation in visual.get("limitations", []):
                st.write(f"- {limitation}")
    st.subheader("Potential needs and opportunities")
    for item in current.get("needs", []):
        with st.container(border=True):
            st.markdown(f"**{item.get('category', 'Review').title()} · {item.get('priority', 'Review')}**")
            st.write(item.get("evidence", ""))
    st.subheader("Mapped assets")
    feature_data = current.get("features") or {}
    facility_metrics = st.columns(4 if feature_data.get("building_footprints_included") else 3)
    offset = 0
    if feature_data.get("building_footprints_included"):
        facility_metrics[0].metric("Mapped buildings", f"{access.get('building_count', 0):,}")
        offset = 1
    facility_metrics[offset].metric("Schools", f"{access.get('school_count', 0):,}")
    facility_metrics[offset + 1].metric("Health facilities", f"{access.get('health_facility_count', 0):,}")
    facility_metrics[offset + 2].metric("Community facilities", f"{access.get('community_facility_count', 0):,}")
    if current.get("features_loaded"):
        path_cols = st.columns(4)
        path_cols[0].metric("Mapped trail length", f"{access.get('mapped_trail_km', 0):.1f} km")
        path_cols[1].metric("Mapped cycleway length", f"{access.get('mapped_cycleway_km', 0):.1f} km")
        path_cols[2].metric("Footway length", f"{access.get('mapped_footway_km', 0):.1f} km")
        path_cols[3].metric("Trail and path features", f"{access.get('trail_feature_count', 0):,}")
    st.caption(current.get(
        "coverage_note",
        "Public facilities use Google Places when configured. Road, building, trail, and green-area detail may come from OSM.",
    ))
    if not current.get("features_loaded"):
        st.info("Optional city-asset data has not been loaded yet. Use **Load mapped city assets** if you need facility, transit, building, or park counts.")
    elif not feature_data.get("building_footprints_included"):
        st.caption("Building footprints are omitted from the fast feature query. Enable the optional setting above to include them; the count is not available otherwise.")
    if current.get("feature_query_error"):
        st.warning(f"Street analysis succeeded, but the separate supporting-feature query failed: {current['feature_query_error']}")
    st.info("Route travel time can use Google Routes traffic-aware data when configured. Area-wide traffic volume, congestion, crash, and calibrated intersection forecasts still require observed data.")


def _design_studio(project):
    st.title("Design Studio")
    is_community = project["project_type"] == "New community"
    if is_community:
        boundary = project.get("site_boundary")
        if not boundary:
            st.warning("Draw and save a proposed site in City Explorer before generating community designs.")
            st.write(f"Target population: **{project.get('community', {}).get('population', 0):,}** · proposed area not drawn yet")
            return
        st.caption(f"New community · {boundary['area_ha']:.1f} hectare drawn site")
        requirements = project.get("community", {})
        st.caption(f"Target population {int(requirements.get('population', 0)):,} · {requirements.get('density_homes_per_ha', 0):g} homes/ha · {', '.join(requirements.get('housing_types', [])) or 'housing mix not selected'}")
    else:
        st.caption("City improvement alternatives use mapped road length and selected planning priorities.")
    if not project.get("analysis"):
        st.info("Run city analysis first so alternatives can use the available mapped context.")
        return
    current_objectives = [key for key in OBJECTIVE_LABELS if key in project.get("objectives", [])]
    objective_labels = st.multiselect("Planning priorities", list(OBJECTIVE_LABELS.values()),
                                      default=[OBJECTIVE_LABELS[key] for key in current_objectives],
                                      key=f"priorities_{project['id']}")
    selected_categories = []
    if not is_community:
        default_categories = [key for key in project.get("problems", []) if key in ISSUE_LABELS]
        if not default_categories:
            default_categories = [item.get("category") for item in project["analysis"].get("needs", [])
                                  if item.get("category") in ISSUE_LABELS]
        if not default_categories:
            default_categories = ["walking", "cycling"]
        category_labels = st.multiselect("Intervention categories", list(ISSUE_LABELS.values()),
                                         default=[ISSUE_LABELS[key] for key in default_categories],
                                         key=f"design_categories_{project['id']}")
        selected_categories = [key for key, label in ISSUE_LABELS.items() if label in category_labels]
    generate_clicked = st.button("Generate three design alternatives", type="primary")
    if generate_clicked and not is_community and not selected_categories:
        st.error("Choose at least one intervention category before generating alternatives.")
    elif generate_clicked:
        objectives = [key for key, value in OBJECTIVE_LABELS.items() if value in objective_labels]
        project = _update_project(project, objectives=objectives,
                                 **({} if is_community else {"problems": selected_categories}))
        if is_community:
            designs = generate_community_designs(project.get("community", {}), project["site_boundary"]["area_ha"])
            land_use = designs[0]["land_use"]
            st.session_state[f"community_land_use_{project['id']}"] = land_use
            if not land_use["target_fits_site"]:
                st.warning(f"The drawn site supports an estimated {land_use['estimated_supported_population']:,} residents at the selected density, below the {land_use['target_population']:,} target. Adjust the site, density, or population.")
        else:
            needs = project["analysis"].get("needs", [])
            categories = selected_categories
            network = {**project["analysis"].get("network", {}), **project["analysis"].get("access", {})}
            designs = generate_improvement_designs(network, needs, categories)
        project = _update_project(project, designs=designs, optimization={})
        st.success("Three alternatives generated and saved to this project.")
    designs = project.get("designs", [])
    if not designs:
        st.info("Your project will keep each generated option so it can be edited, estimated, simulated, compared, and reported.")
        return
    st.subheader("Saved alternatives")
    chosen = st.selectbox("Edit an alternative", designs, format_func=lambda item: item.get("name", "Alternative"),
                          key=f"edit_design_choice_{project['id']}")
    st.markdown(f"### {chosen['name']}")
    st.write(chosen.get("rationale", ""))
    if is_community:
        st.subheader("Final community layout")
        graph = _ensure_graph(project)
        features = (project.get("analysis") or {}).get("features")
        if not _render_google_project_map(graph, features):
            st_folium(project_map(graph, features, project.get("site_boundary"),
                                  conceptual_grid=chosen["name"], conceptual_layout=chosen,
                                  proposed_network=project.get("proposed_network")),
                      height=460, width=1200, returned_objects=[],
                      key=f"community_layout_{project['id']}_{chosen['id']}")
        st.caption("Conceptual street grid generated within the saved boundary. It is a planning visualization, not a surveyed or engineered road layout.")
    quantity_rows = [{"quantity": key, "infrastructure": COST_ITEMS.get(key, {}).get("label", key),
                      "unit": COST_ITEMS.get(key, {}).get("unit", ""), "amount": float(value)}
                     for key, value in chosen.get("quantities", {}).items()]
    edited = st.data_editor(pd.DataFrame(quantity_rows), hide_index=True, width="stretch",
                            disabled=["quantity", "infrastructure", "unit"],
                            column_config={"amount": st.column_config.NumberColumn("Amount", min_value=0.0, step=0.1, format="%.2f")},
                            key=f"design_quantities_{project['id']}_{chosen['id']}")
    if st.button("Save quantity edits", key=f"save_design_{project['id']}"):
        updated_designs = []
        for design in designs:
            if design.get("id") == chosen.get("id"):
                new_quantities = {str(row["quantity"]): float(row["amount"]) for row in edited.to_dict("records")}
                design = {**design, "quantities": new_quantities}
            updated_designs.append(design)
        project = _update_project(project, designs=updated_designs, optimization={})
        st.success("Design quantities saved.")
    with st.expander("Planning assumptions"):
        for item in chosen.get("assumptions", []):
            st.markdown(f"- {item}")
        if chosen.get("land_use"):
            land_use = chosen["land_use"]
            if not land_use["target_fits_site"]:
                st.warning(f"Estimated site capacity: {land_use['estimated_supported_population']:,} residents vs. target {land_use['target_population']:,}.")
            st.markdown("**Indicative land-use allocation**")
            allocations = land_use.get("allocation", {})
            st.dataframe(pd.DataFrame([{"Land use": key.replace("_ha", "").replace("_", " ").title(), "Hectares": value}
                                       for key, value in allocations.items()]), hide_index=True, width="stretch")
            st.caption("Concept-level area shares only. They do not place roads or buildings on surveyed parcels.")
            st.json({key: land_use[key] for key in ("target_population", "estimated_supported_population", "target_homes", "planned_homes", "density_homes_per_ha", "assumptions")})


def _cost_page(project):
    st.title("Cost Estimator")
    designs = project.get("designs", [])
    if not designs:
        st.info("Generate alternatives in Design Studio first.")
        return
    selected = st.selectbox("Design to estimate", designs, format_func=lambda item: item["name"], key=f"cost_design_{project['id']}")
    saved_overrides = {**default_unit_overrides(), **project.get("unit_cost_overrides", {})}
    cost_rows = [{"key": key, "infrastructure": spec["label"], "unit": spec["unit"], "unit_cost_usd": float(saved_overrides[key])}
                 for key, spec in COST_ITEMS.items()]
    st.write("Edit local unit-price assumptions and the location factor. All values are planning allowances, not bids.")
    if project["project_type"] == "New community":
        st.caption("Selected housing types receive equal shares of the planned homes. Their unit costs can be edited separately below.")
    edited_costs = st.data_editor(pd.DataFrame(cost_rows), hide_index=True, width="stretch",
                                  disabled=["key", "infrastructure", "unit"],
                                  column_config={"unit_cost_usd": st.column_config.NumberColumn("USD per unit", min_value=0, step=1000, format="$%.0f")},
                                  key=f"cost_rates_{project['id']}")
    factor = st.number_input("Location price adjustment factor", min_value=0.5, max_value=3.0,
                             value=float(project.get("location_cost_factor", 1.0)), step=0.05,
                             help="1.0 applies the listed baseline; adjust for a known local cost index.")
    if st.button("Save cost assumptions", type="primary"):
        overrides = {str(row["key"]): float(row["unit_cost_usd"]) for row in edited_costs.to_dict("records")}
        project = _update_project(project, unit_cost_overrides=overrides, location_cost_factor=float(factor), optimization={})
        st.success("Cost assumptions saved for every alternative in this project.")
    cost = estimate_design_cost(selected.get("quantities", {}), project.get("unit_cost_overrides"), factor)
    st.subheader(selected["name"])
    low, expected, high = (cost["scenarios"][key]["total_usd"] for key in ("low", "expected", "high"))
    c1, c2, c3 = st.columns(3)
    c1.metric("Low scenario", _money(low), border=True)
    c2.metric("Expected scenario", _money(expected), border=True)
    c3.metric("High scenario", _money(high), border=True)
    st.caption("Scenario range varies unit prices, then adds engineering, planning, and a 20% contingency allowance.")
    left, right = st.columns([1.15, 1])
    with left:
        st.markdown("#### Quantity and direct cost")
        if cost["lines"]:
            st.dataframe(pd.DataFrame(cost["lines"]), hide_index=True, width="stretch",
                         column_config={"unit_cost_usd": st.column_config.NumberColumn(format="$%.0f"),
                                        "expected_usd": st.column_config.NumberColumn(format="$%.0f")})
        else:
            st.info("This design currently has no billable quantities.")
    with right:
        st.markdown("#### Expected cost breakdown")
        breakdown = {key.replace("_", " ").title(): value for key, value in cost["breakdown"].items()}
        st.dataframe(pd.DataFrame([{"Cost category": key, "USD": value} for key, value in breakdown.items()]),
                     hide_index=True, width="stretch", column_config={"USD": st.column_config.NumberColumn(format="$%.0f")})
    st.caption("Actual costs vary with local prices, quantities, land conditions, utility conflicts, and specifications. Defaults are illustrative 2026 USD assumptions.")


def _get_traffic_corridor_snapshots(project) -> list[dict]:
    graph = _get_graph(project)
    if graph is None:
        graph = _ensure_graph(project)
    if graph is None or not graph.number_of_nodes():
        return []

    nodes = list(graph.nodes(data=True))
    center_lat = sum(float(data["y"]) for _, data in nodes) / len(nodes)
    center_lon = sum(float(data["x"]) for _, data in nodes) / len(nodes)
    offsets = (
        ("west approach", (center_lat, center_lon - 0.004), (center_lat, center_lon)),
        ("east approach", (center_lat, center_lon + 0.004), (center_lat, center_lon)),
        ("north approach", (center_lat + 0.004, center_lon), (center_lat, center_lon)),
        ("south approach", (center_lat - 0.004, center_lon), (center_lat, center_lon)),
    )
    snapshots = []
    for direction, origin, destination in offsets:
        try:
            route = calculate_route(graph, origin, destination)
            snapshots.append({
                "direction": direction,
                "distance_m": route["distance_m"],
                "seconds": route["seconds"],
                "source": (
                    "Google traffic-aware Routes API"
                    if route.get("engine") == "google_routes"
                    else "OSM/typical route speed"
                ),
            })
        except Exception:
            continue
    return snapshots


def _simulation_page(project):
    st.title("Simulation Lab")
    designs = project.get("designs", [])
    if not designs:
        st.info("Generate alternatives in Design Studio first.")
        return
    selected = st.selectbox("Scenario to inspect", designs, format_func=lambda item: item["name"], key=f"simulation_design_{project['id']}")
    result = simulate_design(selected, project.get("budget_usd"), project.get("unit_cost_overrides"),
                             float(project.get("location_cost_factor", 1.0)))
    m = result["metrics"]
    st.caption("Current simulation level: proposed infrastructure quantities and cost scenarios")
    cols = st.columns(4)
    cols[0].metric("Roads treated / added", f"{m['road_km_added_or_treated']:.2f} km", border=True)
    cols[1].metric("Sidewalks planned", f"{m['sidewalk_km_planned']:.2f} km", border=True)
    cols[2].metric("Cycleways planned", f"{m['cycleway_km_planned']:.2f} km", border=True)
    cols[3].metric("Green space planned", f"{m['green_ha_planned']:.2f} ha", border=True)
    cols = st.columns(4)
    cols[0].metric("Homes planned", f"{m['housing_units_planned']:,}", border=True)
    cols[1].metric("Commercial area", f"{m['commercial_area_ha_planned']:.2f} ha", border=True)
    cols[2].metric("Schools planned", f"{m['schools_planned']:,}", border=True)
    cols[3].metric("Public facilities", f"{m['community_facilities_planned']:,}", border=True)
    status = "Within current budget" if result["within_budget"] else "Above current budget"
    if result["within_budget"]:
        st.success(f"{status} · expected cost {_money(result['cost']['expected_total_usd'])}")
    else:
        st.warning(f"{status} · expected cost {_money(result['cost']['expected_total_usd'])} against {_money(project.get('budget_usd', 0))}")
    st.subheader("What this simulation does")
    st.write("It recalculates each proposed quantity and cost scenario, and estimates added peak-hour trips from the selected land uses.")
    st.subheader("What it does not predict")
    for limitation in m["limitations"]:
        st.markdown(f"- {limitation}")
    st.subheader("Community traffic outlook")
    st.caption("A transparent first-pass trip-generation scenario using the selected design quantities, Google traffic-aware route time when available, and optional historical counts.")

    ai_forecast_key = f"ai_traffic_forecast_{project['id']}_{selected.get('id', 'none')}"
    if ai_forecast_key not in st.session_state:
        with st.spinner("Fetching Google route conditions and preparing an AI traffic-impact forecast…"):
            corridor_snapshots = _get_traffic_corridor_snapshots(project)
            automatic_outlook = predict_future_traffic(
                selected,
                baseline_peak_vph=500.0,
                baseline_route_seconds=(
                    corridor_snapshots[0]["seconds"] if corridor_snapshots else None
                ),
            )
            st.session_state[ai_forecast_key] = {
                "snapshots": corridor_snapshots,
                "outlook": automatic_outlook,
                "review": None,
            }
            if api_key():
                try:
                    review = predict_traffic_impacts(
                        model=DEFAULT_MODEL,
                        outlook=automatic_outlook,
                        design=selected,
                        corridor_snapshots=corridor_snapshots,
                    )
                    st.session_state[ai_forecast_key]["review"] = review
                except RuntimeError as exc:
                    st.session_state[ai_forecast_key]["review_error"] = str(exc)
            else:
                st.session_state[ai_forecast_key]["review_error"] = (
                    "Add NVIDIA_API_KEY to enable the AI traffic-impact review."
                )

    automatic_forecast = st.session_state[ai_forecast_key]
    expected = automatic_forecast["outlook"]["scenarios"]["expected"]
    st.markdown("**Automatic AI traffic impact**")
    automatic_cols = st.columns(3)
    automatic_cols[0].metric(
        "AI-screening peak increase",
        f"{expected['increase_vph']:+,.0f} vehicles/hour",
    )
    automatic_cols[1].metric(
        "Expected peak traffic",
        f"{expected['future_peak_vph']:,.0f} vehicles/hour",
    )
    automatic_cols[2].metric(
        "Current route snapshots",
        f"{len(automatic_forecast['snapshots'])}",
    )

    google_snapshots = [
        item for item in automatic_forecast["snapshots"]
        if item["source"] == "Google traffic-aware Routes API"
    ]
    if google_snapshots:
        st.caption("Google Routes traffic-aware snapshots are available for the local approaches.")
    else:
        st.caption("No Google traffic-aware snapshot was available; route results use the OSM/typical fallback.")

    review = automatic_forecast.get("review")
    if review:
        st.write(review["summary"])
        if review["affected_areas"]:
            rows = [
                {
                    "Affected area": item["area"],
                    "Impact": item["impact"].title(),
                    "Estimated added peak vehicles/hour": round(item["added_peak_vehicles_per_hour"]),
                    "Reason": item["reason"],
                }
                for item in review["affected_areas"]
            ]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        if review["additional_designs_needed"]:
            st.write("**Additional designs or mitigations to evaluate**")
            for recommendation in review["additional_designs_needed"]:
                st.markdown(f"- {recommendation}")
        st.caption(
            f"AI confidence: {review['confidence'].title()} · "
            "Screening estimate; validate with local traffic counts and a calibrated model."
        )
    elif automatic_forecast.get("review_error"):
        st.info(automatic_forecast["review_error"])

    traffic_csv = st.file_uploader(
        "Optional: upload previous traffic counts (CSV)",
        type=["csv"],
        key=f"traffic_csv_{project['id']}",
        help="Use columns for volume/count/vehicles/flow (hourly or AADT).",
    )
    csv_peak = None
    if traffic_csv is not None:
        try:
            traffic_frame = pd.read_csv(traffic_csv)
            csv_summary = summarize_traffic_csv(traffic_frame)
            csv_peak = csv_summary["peak_vph"]
            st.caption(
                f"Historical peak loaded: {csv_peak:,.0f} vehicles/hour "
                f"from column `{csv_summary['volume_column']}` "
                f"({csv_summary['rows']} rows)."
            )
            if csv_summary["aadt"] is not None:
                st.caption(f"Estimated daily traffic total: {csv_summary['aadt']:,.0f} vehicles/day.")
        except (ValueError, pd.errors.ParserError) as exc:
            st.error(f"Could not read the traffic CSV: {exc}")

    graph = _get_graph(project)
    if graph is not None:
        nodes = list(graph.nodes(data=True))
        center_lat = sum(float(data["y"]) for _, data in nodes) / len(nodes)
        center_lon = sum(float(data["x"]) for _, data in nodes) / len(nodes)
    else:
        center_lat = float(project.get("center_lat", 37.871))
        center_lon = float(project.get("center_lon", -122.272))

    with st.form(f"traffic_outlook_{project['id']}"):
        baseline_col, route_col = st.columns(2)
        with baseline_col:
            baseline_peak = st.number_input(
                "Existing peak traffic",
                min_value=0.0,
                max_value=100000.0,
                value=float(csv_peak or 500.0),
                step=50.0,
                help="Vehicles/hour at the nearest corridor or intersection.",
            )
        with route_col:
            origin_lat = st.number_input("Route origin latitude", value=center_lat - 0.002, format="%.6f")
            origin_lon = st.number_input("Route origin longitude", value=center_lon - 0.002, format="%.6f")
            destination_lat = st.number_input("Route destination latitude", value=center_lat + 0.002, format="%.6f")
            destination_lon = st.number_input("Route destination longitude", value=center_lon + 0.002, format="%.6f")
        run_outlook = st.form_submit_button("Calculate traffic outlook", type="primary")

    if run_outlook:
        baseline_seconds = None
        route_source = "OSM/typical route speed"
        if graph is not None:
            try:
                baseline_route = calculate_route(
                    graph,
                    (origin_lat, origin_lon),
                    (destination_lat, destination_lon),
                )
                baseline_seconds = baseline_route["seconds"]
                route_source = (
                    "Google traffic-aware Routes API"
                    if baseline_route.get("engine") == "google_routes"
                    else "OSM/typical route speed"
                )
            except (nx.NetworkXNoPath, nx.NodeNotFound, ValueError) as exc:
                st.warning(f"Could not calculate a route baseline: {exc}")

        outlook = predict_future_traffic(
            selected,
            baseline_peak_vph=baseline_peak,
            baseline_route_seconds=baseline_seconds,
        )
        generation = outlook["generation"]
        expected = outlook["scenarios"]["expected"]
        low = outlook["scenarios"]["low"]
        high = outlook["scenarios"]["high"]

        outlook_cols = st.columns(4)
        outlook_cols[0].metric("Estimated daily trips", f"{generation['daily_trips']:,.0f}")
        outlook_cols[1].metric("Estimated peak-hour trips", f"{generation['vehicle_peak_hour_trips']:,.0f}")
        outlook_cols[2].metric(
            "Expected peak traffic",
            f"{expected['future_peak_vph']:,.0f} vehicles/hour",
            delta=(f"{expected['increase_vph']:+,.0f} vph"
                   if expected["increase_vph"] is not None else None),
        )
        outlook_cols[3].metric(
            "Scenario range",
            f"{low['future_peak_vph']:,.0f}–{high['future_peak_vph']:,.0f} vph",
        )

        if baseline_seconds is not None:
            st.caption(
                f"Route baseline: {baseline_seconds / 60:.1f} minutes · "
                f"scenario travel-time estimate: "
                f"{expected['future_route_minutes']:.1f} minutes · source: {route_source}"
            )
        st.caption(
            "This is a screening forecast, not a calibrated traffic model. It assumes average trip rates, "
            "partial mode shift, and a simple demand/congestion response; it does not model intersections, "
            "queues, induced demand, route assignment, or local transit schedules."
        )

    if st.toggle("Run a modeled trip and one-way street-closure stress test", key=f"route_stress_{project['id']}"):
        st.subheader("Street-network trip stress test")
        st.caption("This calculates a typical-speed shortest route and one hypothetical directed link closure on the imported graph. It is a separate network test, not an outcome automatically attributed to the selected design.")
        graph = _get_graph(project)
        if graph is None:
            st.info("Load the street network in City Explorer before running a trip test.")
            return
        nodes = list(graph.nodes(data=True))
        center_lat = sum(data["y"] for _, data in nodes) / len(nodes)
        center_lon = sum(data["x"] for _, data in nodes) / len(nodes)
        with st.form(f"trip_form_{project['id']}"):
            st.write("Choose two coordinates in the mapped area. Each point snaps to its nearest road intersection.")
            origin_col, destination_col = st.columns(2)
            with origin_col:
                origin_lat = st.number_input("Origin latitude", min_value=-90.0, max_value=90.0,
                                             value=center_lat - 0.001, format="%.6f")
                origin_lon = st.number_input("Origin longitude", min_value=-180.0, max_value=180.0,
                                             value=center_lon - 0.001, format="%.6f")
            with destination_col:
                destination_lat = st.number_input("Destination latitude", min_value=-90.0, max_value=90.0,
                                                   value=center_lat + 0.001, format="%.6f")
                destination_lon = st.number_input("Destination longitude", min_value=-180.0, max_value=180.0,
                                                   value=center_lon + 0.001, format="%.6f")
            submitted = st.form_submit_button("Calculate baseline trip", type="primary")
        if submitted:
            st.session_state[f"trip_points_{project['id']}"] = {
                "origin": (float(origin_lat), float(origin_lon)),
                "destination": (float(destination_lat), float(destination_lon)),
            }
        points = st.session_state.get(f"trip_points_{project['id']}")
        if not points:
            return
        try:
            baseline_route = calculate_route(graph, points["origin"], points["destination"])
            if not baseline_route["edge_refs"]:
                st.warning("The selected coordinates snapped to the same intersection. Choose points farther apart.")
                return
            st.markdown("**Baseline route**")
            base_cols = st.columns(3)
            base_cols[0].metric("Modeled time", f"{baseline_route['seconds'] / 60:.1f} min", border=True)
            base_cols[1].metric("Distance", f"{baseline_route['distance_m'] / 1000:.2f} km", border=True)
            base_cols[2].metric("Tailpipe CO₂ estimate", f"{estimate_emissions(baseline_route['distance_m']):,.0f} g", border=True)
            segment_index = st.selectbox(
                "Directed route segment to close", range(len(baseline_route["edge_refs"])),
                format_func=lambda index: _route_segment_label(graph, baseline_route, index),
                key=f"route_closure_segment_{project['id']}")
            alternate = None
            closed = baseline_route["edge_refs"][segment_index]
            try:
                _, alternate, _ = close_route_segment(graph, baseline_route, segment_index)
            except nx.NetworkXNoPath:
                st.warning("Closing this direction disconnects the selected trip in the imported graph.")
            except (KeyError, IndexError, ValueError) as exc:
                st.error(f"Could not calculate the closure scenario: {exc}")
            if alternate:
                change_cols = st.columns(3)
                delta_minutes = (alternate["seconds"] - baseline_route["seconds"]) / 60
                change_cols[0].metric("Closure route time", f"{alternate['seconds'] / 60:.1f} min",
                                      delta=f"{delta_minutes:+.1f} min")
                change_cols[1].metric("Closure route distance", f"{alternate['distance_m'] / 1000:.2f} km",
                                      delta=f"{(alternate['distance_m'] - baseline_route['distance_m']) / 1000:+.2f} km")
                change_cols[2].metric("Tailpipe CO₂ estimate", f"{estimate_emissions(alternate['distance_m']):,.0f} g")
            route_map = network_map(graph, route=baseline_route, alternate=alternate, closed_edge=closed,
                                    origin=points["origin"], destination=points["destination"])
            with st.container(border=True):
                st_folium(route_map, height=520, width=1200, returned_objects=[],
                          key=f"route_stress_map_{project['id']}")
            st.caption("Speeds are OSM posted speeds when mapped, otherwise road-class assumptions. The estimate omits congestion, queues, traffic assignment, and induced demand; CO₂ is a fixed distance-based car factor.")
        except (nx.NetworkXNoPath, nx.NodeNotFound, ValueError) as exc:
            st.error(f"Could not calculate this route: {exc}")


def _route_segment_label(graph, route, index):
    u, v, key = route["edge_refs"][index]
    edge = graph.edges[u, v, key]
    highway = edge.get("highway", "road")
    if isinstance(highway, list):
        highway = highway[0] if highway else "road"
    return f"{index + 1}. {highway} · {float(edge.get('length', 0)):.0f} m"


def _ai_page(project, model):
    st.title("AI Planner")
    designs = project.get("designs", [])
    if not designs:
        st.info("Generate alternatives in Design Studio first. UrbanMind can generate local options without an API key.")
        return
    st.write("UrbanMind creates three local alternatives from project goals and mapped quantities. An AI can generate bounded variations, rank the options, and explain its recommendation.")
    prepared = []
    for design in designs:
        item = dict(design)
        if design.get("kind") == "ai_proposal":
            source = next((candidate for candidate in designs
                           if candidate.get("id") == design.get("source_candidate_id")), None)
            if source:
                item["requirements"] = source.get("requirements")
                item["land_use"] = source.get("land_use")
        item["cost"] = estimate_design_cost(item.get("quantities", {}), project.get("unit_cost_overrides"),
                                            float(project.get("location_cost_factor", 1.0)))
        prepared.append(item)
    for design in prepared:
        with st.container(border=True):
            st.markdown(f"### {design['name']}")
            st.write(design.get("rationale", ""))
            st.caption(f"Expected planning cost: {_money(design['cost']['expected_total_usd'])} · model scope: quantities and cost assumptions")
            if project["project_type"] == "New community" and project.get("site_boundary"):
                st.subheader("Street and land-use plan")
                graph = _ensure_graph(project)
                features = (project.get("analysis") or {}).get("features")
                if not _render_google_project_map(graph, features):
                    st_folium(project_map(graph, features, project.get("site_boundary"),
                                          conceptual_grid=design["name"], conceptual_layout=design,
                                          proposed_network=project.get("proposed_network")),
                              height=380, width=1200, returned_objects=[],
                              key=f"ai_layout_{project['id']}_{design['id']}")
                st.caption("Blue: townhomes · purple: apartments · green: detached homes and parks · gold: commercial · red: civic/school. Conceptual only, not surveyed parcels or an engineered street plan.")
    has_key = bool(api_key())
    st.caption(f"Selected model: `{model or 'choose a model'}`. AI requests send project type, objective labels, budget, alternative quantities, and costs; they exclude the project name, location, and drawn geometry.")
    if not has_key:
        st.info("An AI is optional. Add NVIDIA_API_KEY to `.streamlit/secrets.toml` or your environment to enable AI review.")
    if st.button("Generate bounded AI alternatives", disabled=not has_key or not model, type="primary"):
        try:
            local_candidates = [item for item in prepared if item.get("kind") != "ai_proposal"]
            with st.spinner(f"Asking {model} to draft alternatives within the supplied quantity bounds…"):
                proposals = generate_design_proposals(model=model, candidates=local_candidates,
                                                      objectives=project.get("objectives", []),
                                                      project_type=project["project_type"],
                                                      budget_usd=float(project.get("budget_usd", 0)))
            retained = [item for item in designs if item.get("kind") != "ai_proposal"]
            project = _update_project(project, designs=retained + proposals, optimization={})
            st.success(f"Generated {len(proposals)} bounded alternatives and saved them to the project.")
            st.rerun()
        except (RuntimeError, ValueError) as exc:
            st.error(str(exc))
    if st.button("Ask selected AI model to rank these plans", disabled=not has_key or not model, type="primary"):
        try:
            with st.spinner(f"Asking {model} to review the alternatives…"):
                review = rank_designs(model=model, designs=prepared, objectives=project.get("objectives", []))
            optimization = dict(project.get("optimization") or {})
            optimization["ai_review"] = review
            project = _update_project(project, optimization=optimization)
            st.rerun()
        except (RuntimeError, ValueError) as exc:
            st.error(str(exc))
    review = (project.get("optimization") or {}).get("ai_review")
    if review:
        st.subheader(f"AI review · {review.get('model', '')}")
        order = {item["id"]: item["name"] for item in designs}
        for index, design_id in enumerate(review.get("ranked_ids", []), 1):
            st.markdown(f"**{index}. {order.get(design_id, design_id)}**")
        st.write(review.get("rationale", ""))
        st.caption("AI ranking is advisory. It cannot establish traffic, safety, environmental, or cost outcomes beyond the supplied assumptions.")
    if st.button("Run local objective optimizer", key=f"local_optimize_{project['id']}"):
        result = optimize_designs(designs, project.get("objectives", []), float(project.get("budget_usd", 0)),
                                  project.get("unit_cost_overrides"), float(project.get("location_cost_factor", 1.0)))
        project = _update_project(project, optimization={**(project.get("optimization") or {}), **result})
        st.success("Local recommendation saved. See Comparison for the ranked alternatives.")


def _comparison_page(project):
    st.title("Comparison")
    designs = project.get("designs", [])
    if not designs:
        st.info("Generate alternatives in Design Studio first.")
        return
    rows = compare_designs(designs, float(project.get("budget_usd", 0)), project.get("unit_cost_overrides"),
                           float(project.get("location_cost_factor", 1.0)))
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"expected_cost_usd": st.column_config.NumberColumn("Expected cost", format="$%.0f"),
                                "low_cost_usd": st.column_config.NumberColumn("Low", format="$%.0f"),
                                "high_cost_usd": st.column_config.NumberColumn("High", format="$%.0f")})
    if st.button("Optimize for project objectives and budget", type="primary"):
        result = optimize_designs(designs, project.get("objectives", []), float(project.get("budget_usd", 0)),
                                  project.get("unit_cost_overrides"), float(project.get("location_cost_factor", 1.0)))
        project = _update_project(project, optimization={**(project.get("optimization") or {}), **result})
        st.rerun()
    optimization = project.get("optimization") or {}
    if optimization.get("recommended_design_id"):
        ranked = optimization.get("rankings", [])
        winner = next((item for item in ranked if item.get("design_id") == optimization["recommended_design_id"]), None)
        if winner:
            design = next((item for item in designs if item.get("id") == winner["design_id"]), {})
            st.success(f"Local recommendation: {design.get('name', winner.get('design'))} · score {winner.get('score', 0):.2f} · expected {_money(winner.get('expected_cost_usd', 0))}")
            st.caption(winner.get("explanation", ""))
            if not optimization.get("budget_feasible_option_found", True):
                st.warning("No alternative is within the current budget. The recommended option is the highest-scoring available package.")
    st.info("Comparison covers costs and physical infrastructure quantities. It does not forecast traffic, collision risk, emissions, ridership, or health outcomes.")


def _reports_page(project):
    st.title("Reports")
    report = project_report(project)
    summary = st.columns(3)
    summary[0].metric("Alternatives", len(report["designs"]), border=True)
    summary[1].metric("Project type", _format_project_type(project), border=True)
    summary[2].metric("Study area", f"{project.get('area_width_m', 0):,} m square", border=True)
    st.download_button("Download project report (.md)", report_markdown(project),
                       file_name=f"urbanmind-{project['id'][:8]}-report.md", mime="text/markdown", type="primary")
    st.download_button("Download project data (.json)", report_json(project),
                       file_name=f"urbanmind-{project['id'][:8]}-report.json", mime="application/json")
    st.subheader("Report preview")
    st.markdown(report_markdown(project))
    with st.expander("Project data included in export"):
        st.json(report)


def _project_settings(project):
    with st.sidebar.expander("Project settings", expanded=False):
        if google_engine_enabled():
            settings_location_key = f"settings_location_{project['id']}"
            st.session_state.setdefault(settings_location_key, project["location"])
            with st.expander("Pick a location on Google Maps", expanded=False):
                try:
                    settings_center = resolve_location(project["location"])
                except Exception:
                    settings_center = (37.8710, -122.2730)
                picked = google_map(
                    settings_center,
                    zoom=12,
                    height=360,
                    allow_pick=True,
                    key=f"settings_location_google_map_{project['id']}",
                )
                selected_location = picked.get("selected_location")
                if selected_location:
                    selected_value = str(selected_location.get("value", "")).strip()
                    if selected_value:
                        st.session_state[settings_location_key] = selected_value
        with st.form(f"settings_{project['id']}"):
            name = st.text_input("Project name", value=project["name"], max_chars=100)
            if google_engine_enabled():
                location = st.text_input(
                    "City, neighborhood, or coordinates (lat, lon)",
                    key=f"settings_location_{project['id']}",
                    help="Use a place name, decimal/DMS coordinates, or pick a spot on Google Maps.",
                )
            else:
                location = st.text_input(
                    "City, neighborhood, or coordinates (lat, lon)",
                    value=project["location"],
                    help="Use a place name or decimal latitude, longitude pair.",
                )
            budget = st.number_input("Budget (USD)", min_value=0, value=int(project.get("budget_usd", 0)), step=250_000)
            width = st.selectbox("Network area width", AREA_WIDTHS_M, index=AREA_WIDTHS_M.index(project.get("area_width_m", 800)),
                                 format_func=lambda value: f"{value:,} m square")
            save = st.form_submit_button("Save settings")
        st.caption("Changing the location or study area clears map analysis and design alternatives that used the previous context.")
        if save:
            try:
                name = str(name or "").strip()
                location = str(location or "").strip()
                context_changed = location.strip() != project["location"] or int(width) != project["area_width_m"]
                location_changed = location != project["location"]
                budget_changed = float(budget) != float(project.get("budget_usd", 0))
                reset_fields = {}
                if context_changed:
                    reset_fields.update(analysis=None, designs=[], optimization={}, proposed_network=None)
                elif budget_changed:
                    reset_fields["optimization"] = {}
                if location_changed:
                    reset_fields["site_boundary"] = None
                _update_project(project, name=name, location=location,
                                budget_usd=float(budget), area_width_m=int(width), **reset_fields)
                if context_changed:
                    st.session_state.pop(_graph_key(project), None)
                    st.session_state["urbanmind_settings_notice"] = "Map context changed. Re-run the street analysis and regenerate alternatives before comparing the project."
                elif budget_changed:
                    st.session_state["urbanmind_settings_notice"] = "Budget changed. Re-run optimization to refresh the recommendation."
                st.success("Settings saved.")
                st.rerun()
            except (ValueError, StorageError) as exc:
                st.error(str(exc))


def _project_workspace(project: dict):
    with st.sidebar:
        st.markdown("### UrbanMind")
        if st.button(":material/arrow_back: All projects", width="stretch"):
            st.session_state.pop("urbanmind_project_id", None)
            st.rerun()
        with st.container(border=True):
            st.markdown(f"**{project['name']}**")
            st.caption(f"{_format_project_type(project)} · {project['location']}")
        st.caption(f"Signed in as {st.user.get('name') or st.user.get('email') or 'your account'}")
        if st.button("Sign out", icon=":material/logout:", width="stretch"):
            st.logout()
        page = st.selectbox("Project workspace", NAV_ITEMS, key="urbanmind_page")
        st.space("small")
        st.caption("AI assistance")
        model_choice = st.selectbox("NVIDIA NIM model", [*MODEL_OPTIONS, "Custom model ID"], key="nim_model_choice")
        model = MODEL_OPTIONS.get(model_choice)
        if model_choice == "Custom model ID":
            model = st.text_input("Custom model ID", placeholder="publisher/model-name", key="custom_nim_model").strip()
        st.caption("Local analysis and design tools work without an AI key.")
    _project_settings(project)
    notice = st.session_state.pop("urbanmind_settings_notice", None)
    if notice:
        st.info(notice)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.badge(_format_project_type(project), icon=":material/location_city:", color="orange")
        st.badge(f"Budget {_money(project.get('budget_usd', 0))}", icon=":material/payments:", color="green")
    if page == "City Explorer":
        _city_explorer(project)
    elif page == "Analysis":
        _analysis_page(project)
    elif page == "Design Studio":
        _design_studio(project)
    elif page == "Cost Estimator":
        _cost_page(project)
    elif page == "Simulation Lab":
        _simulation_page(project)
    elif page == "AI Planner":
        _ai_page(project, model)
    elif page == "Comparison":
        _comparison_page(project)
    elif page == "Reports":
        _reports_page(project)
    st.space("large")
    st.caption("OpenStreetMap data © contributors · Convex project storage · Illustrative planning estimates only")


_require_authenticated_user()
_account_menu()

if not st.session_state.get("urbanmind_landing_complete", False):
    _landing_page(authenticated=True)
elif "urbanmind_project_id" not in st.session_state:
    _workspace_home()
else:
    try:
        active_project = load_project(st.session_state["urbanmind_project_id"])
    except (KeyError, ValueError, OSError):
        st.session_state.pop("urbanmind_project_id", None)
        st.warning("That saved project could not be found. Choose or create a project.")
        _workspace_home()
    except StorageError as exc:
        st.session_state.pop("urbanmind_project_id", None)
        st.error(f"Could not load that project: {exc}", icon=":material/cloud_off:")
        _workspace_home()
    else:
        if not isinstance(active_project, dict):
            st.session_state.pop("urbanmind_project_id", None)
            st.warning("That saved project could not be loaded. Choose or create a project.")
            _workspace_home()
        else:
            _project_workspace(active_project)
