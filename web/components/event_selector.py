"""Earthquake picker: strict USGS search, same-day/same-location disambiguation, or exact event ID.

Only the selected USGS event_id is passed to the NLP pipeline.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import math
import os
import re

import pandas as pd
import requests
import streamlit as st

from web.i18n import get_lang

USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
GEOCODE_URL = "https://nominatim.openstreetmap.org/search"


def _http_headers() -> dict[str, str]:
    contact = os.getenv("MSO_GEOCODER_CONTACT", "")
    suffix = f" (contact: {contact})" if contact else ""
    return {
        "User-Agent": f"MultiSourceOracleAcademic/1.0{suffix}",
        "Accept": "application/json",
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def parse_utc_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
    except ValueError:
        return None


def annotate_same_day_collisions(
    df: pd.DataFrame, radius_km: float = 50.0
) -> tuple[pd.DataFrame, dict[str, list[dict]]]:
    """Detect earthquakes occurring on the same UTC day within ``radius_km``."""
    if df.empty:
        return df.copy(), {}

    lang = get_lang()
    out = df.copy()
    parsed = [parse_utc_iso(v) for v in out.get("time_utc", [])]
    out["date_utc"] = [dt.strftime("%Y-%m-%d") if dt else "" for dt in parsed]
    out["heure_utc"] = [dt.strftime("%H:%M:%S") if dt else "" for dt in parsed]

    collisions: dict[str, list[dict]] = {}
    records = out.to_dict("records")
    for i, row in enumerate(records):
        eid = str(row.get("event_id") or "")
        dt_i = parsed[i]
        lat_i = row.get("lat")
        lon_i = row.get("lon")
        competing: list[dict] = []
        if dt_i is not None and lat_i is not None and lon_i is not None:
            for j, other in enumerate(records):
                if i == j:
                    continue
                dt_j = parsed[j]
                lat_j = other.get("lat")
                lon_j = other.get("lon")
                if dt_j is None or lat_j is None or lon_j is None:
                    continue
                if dt_i.date() != dt_j.date():
                    continue
                dist = haversine_km(
                    float(lat_i), float(lon_i), float(lat_j), float(lon_j)
                )
                if dist <= radius_km:
                    competing.append(
                        {
                            "event_id": str(other.get("event_id") or ""),
                            "heure_utc": dt_j.strftime("%H:%M:%S"),
                            "magnitude": other.get("magnitude"),
                            "depth_km": other.get("depth_km"),
                            "place": other.get("place") or "",
                            "distance_km": round(dist, 1),
                        }
                    )
        collisions[eid] = competing

    out["collision_meme_jour"] = [
        len(collisions.get(str(eid), [])) for eid in out["event_id"]
    ]
    if lang == "fr":
        out["statut_unicite"] = [
            f"[Collision] {cnt} autre(s) le même jour" if cnt > 0 else "Unique (zone/jour)"
            for cnt in out["collision_meme_jour"]
        ]
    else:
        out["statut_unicite"] = [
            f"[Collision] {cnt} other(s) same day" if cnt > 0 else "Unique (zone/day)"
            for cnt in out["collision_meme_jour"]
        ]
    return out, collisions


def _parse_usgs_features(features: list[dict]) -> pd.DataFrame:
    records: list[dict] = []
    for item in features:
        props = item.get("properties") or {}
        coords = (item.get("geometry") or {}).get("coordinates") or []
        stamp = props.get("time")
        dt_iso = (
            datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()
            if stamp is not None
            else ""
        )
        records.append(
            {
                "event_id": str(item.get("id", "")),
                "time_utc": dt_iso,
                "magnitude": props.get("mag"),
                "depth_km": round(float(coords[2]), 1)
                if len(coords) > 2 and coords[2] is not None
                else None,
                "place": props.get("place") or "",
                "lat": float(coords[1]) if len(coords) > 1 and coords[1] is not None else None,
                "lon": float(coords[0]) if len(coords) > 0 and coords[0] is not None else None,
            }
        )
    return pd.DataFrame.from_records(
        records,
        columns=["event_id", "time_utc", "magnitude", "depth_km", "place", "lat", "lon"],
    )


@st.cache_data(ttl=86400, show_spinner=False)
def _resolve_place(name: str) -> list[dict]:
    response = requests.get(
        GEOCODE_URL,
        params={"q": name, "format": "jsonv2", "limit": 5, "addressdetails": 1},
        headers=_http_headers(),
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=900, show_spinner=False)
def _search_usgs_events(
    start_iso: str,
    end_iso: str,
    min_mag: float,
    max_mag: float,
    limit: int,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: int | None = None,
    use_bbox: bool = False,
    bounds: tuple[float, float, float, float] | None = None,
) -> pd.DataFrame:
    params: dict = {
        "format": "geojson",
        "starttime": start_iso,
        "endtime": end_iso,
        "minmagnitude": min_mag,
        "maxmagnitude": max_mag,
        "limit": limit,
        "orderby": "time",
        "eventtype": "earthquake",
    }
    if use_bbox and bounds is not None:
        south, north, west, east = bounds
        params.update(
            {
                "minlatitude": south,
                "maxlatitude": north,
                "minlongitude": west,
                "maxlongitude": east,
            }
        )
    elif lat is not None and lon is not None and radius_km is not None:
        params.update({"latitude": lat, "longitude": lon, "maxradiuskm": radius_km})

    response = requests.get(
        USGS_URL, params=params, headers=_http_headers(), timeout=40
    )
    if response.status_code == 204:
        return _parse_usgs_features([])
    response.raise_for_status()
    return _parse_usgs_features(response.json().get("features", []))


@st.cache_data(ttl=900, show_spinner=False)
def _inspect_event_and_nearby(event_id: str) -> tuple[dict | None, list[dict]]:
    resp = requests.get(
        USGS_URL,
        params={"eventid": event_id, "format": "geojson"},
        headers=_http_headers(),
        timeout=20,
    )
    if resp.status_code in (204, 404):
        return None, []
    resp.raise_for_status()
    data = resp.json()
    props = data.get("properties") or {}
    coords = (data.get("geometry") or {}).get("coordinates") or []
    stamp = props.get("time")
    if stamp is None or len(coords) < 2:
        return None, []

    dt = datetime.fromtimestamp(stamp / 1000, timezone.utc)
    event_info = {
        "event_id": str(data.get("id") or event_id),
        "time_utc": dt.isoformat(),
        "date_utc": dt.strftime("%Y-%m-%d"),
        "heure_utc": dt.strftime("%H:%M:%S"),
        "magnitude": props.get("mag"),
        "depth_km": round(float(coords[2]), 1) if len(coords) > 2 else None,
        "place": props.get("place") or "",
        "lat": float(coords[1]),
        "lon": float(coords[0]),
    }

    day_start = datetime.combine(dt.date(), time(0, 0, 0), tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)
    nearby_df = _search_usgs_events(
        day_start.isoformat(),
        day_end.isoformat(),
        min_mag=2.5,
        max_mag=10.0,
        limit=100,
        lat=event_info["lat"],
        lon=event_info["lon"],
        radius_km=50,
    )
    competing: list[dict] = []
    for _, row in nearby_df.iterrows():
        if str(row["event_id"]) == event_info["event_id"]:
            continue
        other_dt = parse_utc_iso(row.get("time_utc"))
        dist = haversine_km(
            event_info["lat"],
            event_info["lon"],
            float(row["lat"]),
            float(row["lon"]),
        )
        competing.append(
            {
                "event_id": str(row["event_id"]),
                "heure_utc": other_dt.strftime("%H:%M:%S") if other_dt else "?",
                "magnitude": row.get("magnitude"),
                "depth_km": row.get("depth_km"),
                "place": row.get("place") or "",
                "distance_km": round(dist, 1),
            }
        )
    return event_info, competing


def _label(found: pd.DataFrame, event_id: str) -> str:
    rows = found.loc[found["event_id"].astype(str) == event_id]
    if rows.empty:
        return event_id
    row = rows.iloc[0]
    flag = "[Collision] " if int(row.get("collision_meme_jour") or 0) > 0 else ""
    return (
        f"{flag}{event_id} · {row.get('date_utc', '')} {row.get('heure_utc', '')} UTC "
        f"· M {row.get('magnitude', '?')} · {row.get('place', '?')}"
    )


def _render_disambiguation_card(event_info: dict, competing: list[dict]) -> None:
    lang = get_lang()
    st.markdown(
        "#### "
        + (
            "Vérification d'identité et unicité temporelle"
            if lang == "fr"
            else "Identity & Temporal Uniqueness Check"
        )
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Identifiant USGS" if lang == "fr" else "USGS Event ID", str(event_info.get("event_id") or "—"))
    c2.metric("Magnitude USGS", event_info.get("magnitude") if event_info.get("magnitude") is not None else "—")
    c3.metric("Heure exacte (UTC)" if lang == "fr" else "Exact Time (UTC)", f"{event_info.get('heure_utc', '—')}")
    c4.metric("Profondeur (km)" if lang == "fr" else "Depth (km)", event_info.get("depth_km") if event_info.get("depth_km") is not None else "—")

    loc_lbl = "Lieu" if lang == "fr" else "Location"
    coord_lbl = "Coordonnées" if lang == "fr" else "Coordinates"
    st.caption(
        f"Date : **{event_info.get('date_utc', '—')}** · "
        f"{loc_lbl} : **{event_info.get('place', '—')}** · "
        f"{coord_lbl} : `{event_info.get('lat', 0):.4f}, {event_info.get('lon', 0):.4f}`"
    )

    if competing:
        lines = "".join(
            f"<li><code>{c['event_id']}</code> — <strong>{c['heure_utc']} UTC</strong> "
            f"— M <strong>{c['magnitude']}</strong> ({c['distance_km']} km) — {c['place']}</li>"
            for c in competing[:6]
        )
        extra = f"<li>… +{len(competing) - 6}</li>" if len(competing) > 6 else ""
        if lang == "fr":
            title = f"Collision détectée : {len(competing)} autre(s) séisme(s) le même jour ({event_info.get('date_utc')}) dans un rayon de 50 km"
            desc = (
                f"Sans filtrage horaire, le module NLP pourrait mélanger les magnitudes de ces événements distincts. "
                f"Le pipeline appliquera la garde temporelle stricte autour de <strong>{event_info.get('heure_utc')} UTC</strong>."
            )
        else:
            title = f"Collision detected: {len(competing)} other earthquake(s) on the same day ({event_info.get('date_utc')}) within 50 km"
            desc = (
                f"Without time filtering, the NLP module could mix magnitudes across distinct events. "
                f"The pipeline will enforce strict UTC disambiguation around <strong>{event_info.get('heure_utc')} UTC</strong>."
            )
        st.markdown(
            f"""
            <div class="mso-card-warn">
                <strong>{title}</strong>
                <p style="margin: 0.35rem 0;">{desc}</p>
                <ul style="margin: 0.25rem 0 0 1.2rem; padding: 0;">{lines}{extra}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        msg = (
            f"<strong>Événement unique dans cette zone ce jour-là</strong> — Aucun autre séisme (M >= 2.5) détecté le {event_info.get('date_utc')} dans un rayon de 50 km."
            if lang == "fr"
            else f"<strong>Unique event in this zone on this day</strong> — No other earthquake (M >= 2.5) detected on {event_info.get('date_utc')} within 50 km."
        )
        st.markdown(f'<div class="mso-card-ok">{msg}</div>', unsafe_allow_html=True)


def _render_time_and_magnitude_filters() -> tuple[str, str, float, float, str]:
    lang = get_lang()
    today = date.today()
    time_labels = {
        "all_day": "Journée(s) entière(s)" if lang == "fr" else "Full day(s)",
        "exact_utc": "Heure UTC exacte (± tolérance)" if lang == "fr" else "Exact UTC time (± tolerance)",
        "window_utc": "Fenêtre horaire UTC (De → À)" if lang == "fr" else "UTC time window (From → To)",
    }
    time_mode = st.radio(
        "Précision temporelle (UTC)" if lang == "fr" else "Temporal precision (UTC)",
        ["all_day", "exact_utc", "window_utc"],
        format_func=lambda k: time_labels[k],
        horizontal=True,
        key="usgs_time_mode",
    )

    if time_mode == "exact_utc":
        t1, t2, t3 = st.columns(3)
        with t1:
            target_date = st.date_input(
                "Date exacte (UTC)" if lang == "fr" else "Exact Date (UTC)",
                value=today,
                max_value=today,
                key="usgs_exact_date",
            )
        with t2:
            target_time = st.time_input(
                "Heure UTC cible" if lang == "fr" else "Target UTC Time",
                value=time(12, 0),
                step=60,
                key="usgs_exact_time",
            )
        with t3:
            tol_min = st.selectbox(
                "Tolérance horaire" if lang == "fr" else "Time tolerance",
                [15, 30, 60, 120, 360],
                index=2,
                format_func=lambda m: f"± {m} min" if m < 60 else f"± {m // 60} h",
                key="usgs_time_tol",
            )
        center_dt = datetime.combine(target_date, target_time, tzinfo=timezone.utc)
        start_iso = (center_dt - timedelta(minutes=int(tol_min))).isoformat()
        end_iso = (center_dt + timedelta(minutes=int(tol_min))).isoformat()
        st.caption(f"UTC : `{start_iso}` → `{end_iso}`")
    elif time_mode == "window_utc":
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            start_d = st.date_input("Du (date)" if lang == "fr" else "From (date)", value=today - timedelta(days=7), max_value=today, key="usgs_win_sd")
        with c2:
            start_t = st.time_input("De (UTC)" if lang == "fr" else "From (UTC)", value=time(0, 0), step=60, key="usgs_win_st")
        with c3:
            end_d = st.date_input("Au (date)" if lang == "fr" else "To (date)", value=today, max_value=today, key="usgs_win_ed")
        with c4:
            end_t = st.time_input("À (UTC)" if lang == "fr" else "To (UTC)", value=time(23, 59), step=60, key="usgs_win_et")
        start_dt = datetime.combine(start_d, start_t, tzinfo=timezone.utc)
        end_dt = datetime.combine(end_d, end_t, tzinfo=timezone.utc)
        if start_dt > end_dt:
            st.error("L'instant de début doit précéder la fin." if lang == "fr" else "Start time must precede end time.")
            return "", "", 0.0, 10.0, ""
        start_iso = start_dt.isoformat()
        end_iso = end_dt.isoformat()
    else:
        a, b = st.columns(2)
        with a:
            start_d = st.date_input("Du" if lang == "fr" else "From", value=today - timedelta(days=45), max_value=today, key="usgs_start")
        with b:
            end_d = st.date_input("Au" if lang == "fr" else "To", value=today, max_value=today, key="usgs_end")
        if start_d > end_d:
            st.error("La date de début doit précéder la date de fin." if lang == "fr" else "Start date must precede end date.")
            return "", "", 0.0, 10.0, ""
        start_iso = datetime.combine(start_d, time(0, 0, 0), tzinfo=timezone.utc).isoformat()
        end_iso = datetime.combine(end_d, time(23, 59, 59), tzinfo=timezone.utc).isoformat()

    m1, m2, m3 = st.columns(3)
    with m1:
        min_mag = st.number_input("Magnitude min" if lang == "fr" else "Min magnitude", min_value=0.0, max_value=10.0, value=4.5, step=0.1, key="usgs_min_mag")
    with m2:
        max_mag = st.number_input("Magnitude max" if lang == "fr" else "Max magnitude", min_value=0.0, max_value=10.0, value=10.0, step=0.1, key="usgs_max_mag")
    with m3:
        keyword = st.text_input(
            "Filtre texte sur le lieu (optionnel)" if lang == "fr" else "Place keyword filter (optional)",
            placeholder="ex: Yelizovo, Al Haouz…",
            key="usgs_place_filter",
        ).strip()

    if min_mag > max_mag:
        st.error("Magnitude min > Magnitude max." if lang == "fr" else "Min magnitude > Max magnitude.")
        return "", "", float(min_mag), float(max_mag), keyword

    return start_iso, end_iso, float(min_mag), float(max_mag), keyword


def render_selector() -> str | None:
    lang = get_lang()
    st.subheader(
        "1 · Recherche stricte et sélection du séisme"
        if lang == "fr"
        else "1 · Strict Search & Earthquake Selection"
    )
    st.caption(
        "Cible un séisme exact par localisation, fenêtre horaire UTC, plage de magnitude ou identifiant USGS."
        if lang == "fr"
        else "Target an exact earthquake by location, UTC time window, magnitude range, or USGS event ID."
    )

    mode_labels = {
        "location": "Par localisation (Stricte)" if lang == "fr" else "By Location (Strict)",
        "world": "Catalogue mondial USGS" if lang == "fr" else "Worldwide USGS Catalog",
        "id": "Identifiant USGS exact" if lang == "fr" else "Exact USGS Event ID",
    }
    mode = st.radio(
        "Méthode de recherche" if lang == "fr" else "Search method",
        ["location", "world", "id"],
        format_func=lambda k: mode_labels[k],
        horizontal=True,
        key="usgs_search_mode",
    )

    if mode == "id":
        col_id, col_btn = st.columns([3, 1])
        with col_id:
            event_id = st.text_input(
                "Identifiant USGS" if lang == "fr" else "USGS Event ID",
                placeholder="ex: us6000ue3p / us7000kufc",
                key="usgs_manual_id",
            ).strip()
        with col_btn:
            st.write("")
            st.write("")
            verify_clicked = st.button(
                "Vérifier sur USGS" if lang == "fr" else "Verify on USGS",
                use_container_width=True,
            )

        if event_id and not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", event_id):
            st.error("Format d'identifiant USGS invalide." if lang == "fr" else "Invalid USGS event ID format.")
            return None

        if event_id and (verify_clicked or st.session_state.get("usgs_verified_id") == event_id):
            try:
                with st.spinner("Vérification USGS…" if lang == "fr" else "Checking USGS…"):
                    info, competing = _inspect_event_and_nearby(event_id)
                st.session_state["usgs_verified_id"] = event_id
                st.session_state["usgs_verified_payload"] = (info, competing)
            except requests.RequestException as exc:
                st.error(f"USGS error: {exc}")

        payload = st.session_state.get("usgs_verified_payload")
        if event_id and st.session_state.get("usgs_verified_id") == event_id and payload:
            info, competing = payload
            if info is None:
                st.warning(f"Aucun événement USGS trouvé pour `{event_id}`." if lang == "fr" else f"No USGS event found for `{event_id}`.")
            else:
                _render_disambiguation_card(info, competing)
                st.map(pd.DataFrame([{"lat": info["lat"], "lon": info["lon"]}]), zoom=5)
        elif event_id:
            st.info(
                f"Événement saisi : `{event_id}`. Clique sur **Vérifier sur USGS**."
                if lang == "fr"
                else f"Entered ID: `{event_id}`. Click **Verify on USGS** to check UTC time & collisions."
            )
        return event_id or None

    start_iso, end_iso, min_mag, max_mag, keyword = _render_time_and_magnitude_filters()
    if not start_iso or not end_iso:
        return None

    max_results = st.selectbox(
        "Nombre maximum de résultats" if lang == "fr" else "Maximum results",
        [20, 50, 100, 200],
        index=1,
    )

    if mode == "location":
        place_col, btn_col = st.columns([3, 1])
        with place_col:
            place = st.text_input(
                "Pays, région ou ville" if lang == "fr" else "Country, region, or city",
                placeholder="Al Haouz, Maroc",
                key="usgs_place",
            ).strip()
        with btn_col:
            st.write("")
            st.write("")
            find_clicked = st.button(
                "Trouver le lieu" if lang == "fr" else "Find place",
                disabled=len(place) < 2,
                use_container_width=True,
            )

        if find_clicked:
            try:
                with st.spinner("Géocodage…" if lang == "fr" else "Geocoding…"):
                    places = _resolve_place(place)
                st.session_state.usgs_places = places
                st.session_state.usgs_place_query = place
                st.session_state.pop("usgs_results", None)
                if not places:
                    st.warning("Aucun lieu trouvé." if lang == "fr" else "No matching place found.")
            except requests.RequestException as exc:
                st.error(f"Geocoding error: {exc}")

        places = st.session_state.get("usgs_places", [])
        if place != st.session_state.get("usgs_place_query"):
            places = []
        if not places:
            st.caption(
                "Clique sur « Trouver le lieu », puis sélectionne la zone géographique."
                if lang == "fr"
                else "Click 'Find place', then select the geographic match."
            )
            return None

        place_index = st.selectbox(
            "Lieu trouvé" if lang == "fr" else "Matched place",
            options=list(range(len(places))),
            format_func=lambda i: places[i].get("display_name", "Place"),
            key="usgs_place_index",
        )
        chosen = places[place_index]
        lat, lon = float(chosen["lat"]), float(chosen["lon"])
        south, north, west, east = (float(v) for v in chosen["boundingbox"])
        bounds = (south, north, west, east)
        zone_labels = {
            "radius": "Autour du lieu (rayon)" if lang == "fr" else "Around place (radius)",
            "bbox": "Rectangle du lieu" if lang == "fr" else "Place bounding box",
        }
        geographical_mode = st.radio(
            "Zone de recherche" if lang == "fr" else "Search area",
            ["radius", "bbox"],
            format_func=lambda k: zone_labels[k],
            horizontal=True,
        )
        use_bbox = geographical_mode == "bbox"
        radius = st.slider("Rayon (km)" if lang == "fr" else "Radius (km)", 25, 1000, 150, 25, disabled=use_bbox)
        st.caption(f"Centre : `{lat:.4f}, {lon:.4f}`")

        expected_origin = (
            "location",
            place,
            place_index,
            start_iso,
            end_iso,
            min_mag,
            max_mag,
            int(max_results),
            use_bbox,
            radius,
        )
        if st.button(
            "Rechercher les séismes (filtre strict)" if lang == "fr" else "Search earthquakes (strict filter)",
            type="primary",
        ):
            try:
                with st.spinner("Consultation USGS…" if lang == "fr" else "Querying USGS…"):
                    results = _search_usgs_events(
                        start_iso,
                        end_iso,
                        min_mag,
                        max_mag,
                        int(max_results),
                        lat=lat,
                        lon=lon,
                        radius_km=radius,
                        use_bbox=use_bbox,
                        bounds=bounds,
                    )
                st.session_state.usgs_results = results
                st.session_state.usgs_search_origin = expected_origin
            except (requests.RequestException, ValueError, KeyError) as exc:
                st.error(f"Search error: {exc}")
    else:
        expected_origin = ("world", start_iso, end_iso, min_mag, max_mag, int(max_results))
        if st.button(
            "Rechercher dans le catalogue mondial USGS" if lang == "fr" else "Search worldwide USGS catalog",
            type="primary",
        ):
            try:
                with st.spinner("Consultation USGS…" if lang == "fr" else "Querying USGS…"):
                    results = _search_usgs_events(start_iso, end_iso, min_mag, max_mag, int(max_results))
                st.session_state.usgs_results = results
                st.session_state.usgs_search_origin = expected_origin
            except Exception as exc:
                st.error(f"USGS error: {exc}")

    found = st.session_state.get("usgs_results")
    if st.session_state.get("usgs_search_origin") != expected_origin:
        st.info(
            "Lance la recherche pour afficher les séismes correspondant aux critères actuels."
            if lang == "fr"
            else "Run the search to display earthquakes matching current criteria."
        )
        return None
    if not isinstance(found, pd.DataFrame) or found.empty:
        st.info("Aucun séisme trouvé avec ces critères stricts." if lang == "fr" else "No earthquakes found with these strict criteria.")
        return None
    if "event_id" not in found.columns:
        st.error("Réponse USGS inattendue." if lang == "fr" else "Unexpected USGS response.")
        return None

    filtered = found.copy()
    if keyword:
        filtered = filtered[filtered["place"].astype(str).str.contains(keyword, case=False, na=False)]
    if filtered.empty:
        st.warning(f"Aucun résultat ne contient « {keyword} »." if lang == "fr" else f"No results match '{keyword}'.")
        return None

    enriched, collisions = annotate_same_day_collisions(filtered, radius_km=50.0)

    m_left, m_right = st.columns([2, 1])
    with m_left:
        map_df = enriched.dropna(subset=["lat", "lon"])[["lat", "lon"]]
        if not map_df.empty:
            st.map(map_df, zoom=3)
    with m_right:
        total_found = len(enriched)
        collision_events = int((enriched["collision_meme_jour"] > 0).sum())
        st.metric("Séismes trouvés" if lang == "fr" else "Earthquakes found", total_found)
        st.metric("Collisions même jour" if lang == "fr" else "Same-day collisions", collision_events)
        if collision_events > 0:
            st.warning(
                "Plusieurs séismes proches ont eu lieu le même jour. Vérifie bien l'heure UTC."
                if lang == "fr"
                else "Multiple nearby earthquakes occurred on the same day. Check the exact UTC time."
            )

    display_cols = [
        col
        for col in ("event_id", "date_utc", "heure_utc", "magnitude", "depth_km", "place", "statut_unicite")
        if col in enriched.columns
    ]
    st.dataframe(enriched[display_cols], use_container_width=True, hide_index=True)

    ids = enriched["event_id"].dropna().astype(str).tolist()
    selected = st.selectbox(
        "Séisme exact à analyser" if lang == "fr" else "Exact earthquake to analyze",
        ids,
        format_func=lambda x: _label(enriched, x),
        key="usgs_selected",
    )

    selected_row = enriched.loc[enriched["event_id"].astype(str) == selected].iloc[0].to_dict()
    _render_disambiguation_card(selected_row, collisions.get(selected, []))
    st.caption(
        f"{'Identifiant exact transmis au pipeline NLP' if lang == 'fr' else 'Exact ID passed to NLP pipeline'} : `{selected}`"
    )
    return selected
