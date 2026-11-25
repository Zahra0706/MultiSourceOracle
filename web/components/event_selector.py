"""Earthquake picker: USGS catalog, geographical search or known event ID.

Only the USGS event_id is sent to the existing NLP pipeline.
"""
from __future__ import annotations

from datetime import date, timedelta
import re

import pandas as pd
import requests
import streamlit as st

USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
GEOCODE_URL = "https://nominatim.openstreetmap.org/search"
# The application is not a public autocomplete/geocoding service.
# Set MSO_GEOCODER_CONTACT to your real email before deploying publicly.
import os


def _http_headers() -> dict[str, str]:
    contact = os.getenv("MSO_GEOCODER_CONTACT", "")
    suffix = f" (contact: {contact})" if contact else ""
    return {"User-Agent": f"MultiSourceOracleAcademic/1.0{suffix}", "Accept": "application/json"}


@st.cache_data(ttl=900, show_spinner=False)
def _search_worldwide(start: str, end: str, minimum: float, limit: int) -> pd.DataFrame:
    from pipeline.earthquake_pipeline import search_usgs
    return search_usgs(start, end, min_magnitude=minimum, limit=limit)


@st.cache_data(ttl=86400, show_spinner=False)
def _resolve_place(name: str) -> list[dict]:
    """Single user-triggered request; cache for a day to limit public API load."""
    response = requests.get(
        GEOCODE_URL,
        params={"q": name, "format": "jsonv2", "limit": 5, "addressdetails": 1},
        headers=_http_headers(),
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=900, show_spinner=False)
def _search_geographical(
    start: str,
    end: str,
    minimum: float,
    limit: int,
    lat: float,
    lon: float,
    radius_km: int,
    use_bbox: bool,
    bounds: tuple[float, float, float, float],
) -> pd.DataFrame:
    params: dict = {
        "format": "geojson",
        "starttime": start,
        "endtime": end,
        "minmagnitude": minimum,
        "limit": limit,
        "orderby": "time",
        "eventtype": "earthquake",
    }
    if use_bbox:
        south, north, west, east = bounds
        params.update({"minlatitude": south, "maxlatitude": north,
                       "minlongitude": west, "maxlongitude": east})
    else:
        params.update({"latitude": lat, "longitude": lon, "maxradiuskm": radius_km})

    response = requests.get(USGS_URL, params=params, headers=_http_headers(), timeout=40)
    if response.status_code == 204:
        return pd.DataFrame(columns=["event_id", "time_utc", "magnitude", "depth_km", "place"])
    response.raise_for_status()
    features = response.json().get("features", [])
    records: list[dict] = []
    for item in features:
        props = item.get("properties") or {}
        coords = (item.get("geometry") or {}).get("coordinates") or []
        stamp = props.get("time")
        records.append({
            "event_id": str(item.get("id", "")),
            "time_utc": pd.to_datetime(stamp, unit="ms", utc=True).isoformat() if stamp is not None else "",
            "magnitude": props.get("mag"),
            "depth_km": coords[2] if len(coords) > 2 else None,
            "place": props.get("place") or "",
        })
    return pd.DataFrame.from_records(records, columns=["event_id", "time_utc", "magnitude", "depth_km", "place"])


def _label(found: pd.DataFrame, event_id: str) -> str:
    rows = found.loc[found["event_id"].astype(str) == event_id]
    if rows.empty:
        return event_id
    row = rows.iloc[0]
    return f"{event_id} | M {row.get('magnitude', '?')} | {row.get('place', '?')}"


def render_selector() -> str | None:
    st.subheader("1 · Choisir un séisme")
    st.caption("Rechercher par lieu, explorer le catalogue USGS ou saisir directement un identifiant.")
    mode = st.radio("Méthode de recherche", ["Localisation", "Catalogue mondial", "Identifiant USGS"], horizontal=True)

    if mode == "Identifiant USGS":
        event_id = st.text_input("Identifiant USGS", placeholder="us7000kufc", key="usgs_manual_id").strip()
        if event_id and not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", event_id):
            st.error("Format d'identifiant USGS invalide.")
            return None
        if event_id:
            st.info(f"Événement sélectionné : {event_id}")
        return event_id or None

    today = date.today()
    a, b, c = st.columns(3)
    with a:
        start = st.date_input("Du", value=today - timedelta(days=45), max_value=today, key="usgs_start")
    with b:
        end = st.date_input("Au", value=today, max_value=today, key="usgs_end")
    with c:
        min_mag = st.number_input("Magnitude minimale", min_value=0.0, max_value=10.0,
                                  value=5.0, step=0.5, key="usgs_min_mag")
    if start > end:
        st.error("La date de début doit précéder la date de fin.")
        return None

    max_results = st.selectbox("Nombre maximum de résultats", [20, 50, 100], index=1)

    if mode == "Localisation":
        place = st.text_input("Pays, région ou ville", placeholder="Al Haouz, Maroc", key="usgs_place").strip()
        if st.button("Trouver le lieu", disabled=len(place) < 2):
            try:
                with st.spinner("Recherche du lieu…"):
                    places = _resolve_place(place)
                st.session_state.usgs_places = places
                st.session_state.usgs_place_query = place
                st.session_state.pop("usgs_results", None)
                if not places:
                    st.warning("Aucun lieu trouvé. Précise la ville, la région ou le pays.")
            except requests.RequestException as exc:
                st.error(f"Géocodage indisponible : {exc}")

        places = st.session_state.get("usgs_places", [])
        if place != st.session_state.get("usgs_place_query"):
            places = []
        if not places:
            st.caption("Clique sur « Trouver le lieu », puis sélectionne le résultat géographique.")
            return None

        place_index = st.selectbox("Lieu trouvé", options=list(range(len(places))),
                                   format_func=lambda i: places[i].get("display_name", "Lieu"),
                                   key="usgs_place_index")
        chosen = places[place_index]
        lat, lon = float(chosen["lat"]), float(chosen["lon"])
        south, north, west, east = (float(v) for v in chosen["boundingbox"])
        bounds = (south, north, west, east)
        geographical_mode = st.radio("Zone de recherche", ["Autour du lieu (rayon)", "Rectangle du lieu"],
                                     horizontal=True)
        use_bbox = geographical_mode == "Rectangle du lieu"
        if use_bbox:
            st.caption("Le rectangle géographique peut inclure des zones voisines ; ce n'est pas une frontière administrative exacte.")
        radius = st.slider("Rayon (km)", 25, 1000, 200, 25, disabled=use_bbox)
        st.caption(f"Centre : {lat:.4f}, {lon:.4f}")
        if st.button("Rechercher les séismes près de ce lieu", type="primary"):
            try:
                with st.spinner("Consultation du catalogue USGS…"):
                    results = _search_geographical(str(start), str(end), float(min_mag),
                                                   int(max_results), lat, lon, radius,
                                                   use_bbox, bounds)
                st.session_state.usgs_results = results
                st.session_state.usgs_search_origin = ("location", place, place_index,
                                                       str(start), str(end), float(min_mag),
                                                       int(max_results), use_bbox, radius)
            except (requests.RequestException, ValueError, KeyError) as exc:
                st.error(f"Recherche géographique impossible : {exc}")
        expected_origin = ("location", place, place_index, str(start), str(end),
                           float(min_mag), int(max_results), use_bbox, radius)
    else:
        if st.button("Rechercher dans USGS", type="primary"):
            try:
                with st.spinner("Consultation du catalogue USGS…"):
                    results = _search_worldwide(str(start), str(end), float(min_mag), int(max_results))
                st.session_state.usgs_results = results
                st.session_state.usgs_search_origin = ("world", str(start), str(end), float(min_mag), int(max_results))
            except Exception as exc:
                st.error(f"Recherche USGS impossible : {exc}")
        expected_origin = ("world", str(start), str(end), float(min_mag), int(max_results))

    found = st.session_state.get("usgs_results")
    if st.session_state.get("usgs_search_origin") != expected_origin:
        st.info("Lance la recherche pour afficher les séismes correspondant aux critères actuels.")
        return None
    if not isinstance(found, pd.DataFrame) or found.empty:
        st.info("Aucun séisme trouvé avec ces critères.")
        return None
    if "event_id" not in found.columns:
        st.error("Réponse USGS inattendue : identifiant d'événement absent.")
        return None

    display_cols = [col for col in ("event_id", "time_utc", "magnitude", "depth_km", "place") if col in found.columns]
    st.dataframe(found[display_cols], use_container_width=True, hide_index=True)
    ids = found["event_id"].dropna().astype(str).tolist()
    selected = st.selectbox("Séisme à analyser", ids, format_func=lambda x: _label(found, x), key="usgs_selected")
    st.caption(f"Identifiant transmis au pipeline NLP : {selected}")
    return selected
