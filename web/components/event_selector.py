"""USGS event picker using the existing project pipeline."""
from datetime import date, timedelta
import pandas as pd
import streamlit as st


@st.cache_data(ttl=900, show_spinner=False)
def _search_usgs(start: str, end: str, min_magnitude: float, limit: int) -> pd.DataFrame:
    # Import lazily: the pipeline loads optional libraries and config at import time.
    from pipeline.earthquake_pipeline import search_usgs
    return search_usgs(start, end, min_magnitude=min_magnitude, limit=limit)


def render_selector() -> str | None:
    st.subheader("1 · Choisir un séisme")
    st.caption("Recherche dans le catalogue USGS. Un événement sélectionné est transmis automatiquement au pipeline NLP.")
    today = date.today()
    left, middle, right = st.columns([1, 1, 1])
    with left:
        start = st.date_input("Du", value=today-timedelta(days=45), max_value=today, key="usgs_start")
    with middle:
        end = st.date_input("Au", value=today, max_value=today, key="usgs_end")
    with right:
        min_magnitude = st.number_input("Magnitude minimale", min_value=0.0, max_value=10.0, value=5.0, step=0.5)

    if start > end:
        st.error("La date de début doit précéder la date de fin.")
        return None

    if st.button("Rechercher dans USGS", type="secondary"):
        try:
            with st.spinner("Recherche des événements USGS..."):
                found = _search_usgs(str(start), str(end), float(min_magnitude), 40)
            st.session_state.usgs_results = found
        except Exception as exc:
            st.error(f"Recherche USGS impossible : {exc}")

    found = st.session_state.get("usgs_results")
    if isinstance(found, pd.DataFrame) and not found.empty:
        cols = [c for c in ("event_id", "time_utc", "magnitude", "place") if c in found.columns]
        st.dataframe(found[cols], use_container_width=True, hide_index=True)
        id_list = found["event_id"].astype(str).tolist()
        selected = st.selectbox(
            "Séisme USGS", options=id_list,
            format_func=lambda value: _event_label(found, value),
            key="usgs_selected"
        )
    else:
        if isinstance(found, pd.DataFrame):
            st.info("Aucun événement trouvé pour ces critères.")
        selected = None

    manual = st.text_input("Ou saisir un identifiant USGS connu", placeholder="us6000tzl3", key="manual_event_id")
    if manual.strip():
        selected = manual.strip()
    if selected:
        st.caption(f"Identifiant qui sera analysé : `{selected}`")
    return selected


def _event_label(found: pd.DataFrame, event_id: str) -> str:
    row = found.loc[found["event_id"].astype(str) == event_id]
    if row.empty:
        return event_id
    item = row.iloc[0]
    return f"{event_id}  |  M {item.get('magnitude', '?')}  |  {item.get('place', '?')}"
