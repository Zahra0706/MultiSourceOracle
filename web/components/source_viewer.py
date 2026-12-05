"""Transparent, filterable view of retrieved publications, temporal disambiguation, and verbatim evidence."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from web.i18n import get_lang, tr

TEMPORAL_REJECTION_REASONS = {
    "headline_utc_time_differs_from_usgs_event",
    "headline_clock_timezone_unknown",
    "claim_utc_time_differs_from_usgs_event",
    "claim_clock_timezone_unknown",
    "multiple_conflicting_utc_times_in_claim",
    "context_contains_multiple_event_times",
    "context_utc_time_differs_from_usgs_event",
    "context_clock_timezone_unknown",
    "publication_timestamp_not_event_timestamp",
}


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    result = []
    with path.open(encoding="utf-8") as handle:
        for i, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    result.append(item)
            except json.JSONDecodeError:
                st.warning(f"Ligne JSONL invalide ({path.name}:{i}).")
    return result


def _is_temporal_rejection(item: dict) -> bool:
    reasons = set(item.get("rejection_reasons") or [])
    anchor = item.get("event_anchor_reason")
    if anchor:
        reasons.add(str(anchor))
    return bool(reasons & TEMPORAL_REJECTION_REASONS)


def render_sources(package: dict, folder: Path | None) -> None:
    lang = get_lang()
    st.subheader(tr("sources_title"))

    diagnostics = package.get("collection_diagnostics") or {}
    observations = package.get("observations") or []
    rejected = package.get("rejected_candidates") or []
    temporal_rejected = [r for r in rejected if _is_temporal_rejection(r)]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("URLs découvertes" if lang == "fr" else "Discovered URLs", diagnostics.get("discovered_urls", "—"))
    c2.metric("Documents exploitables" if lang == "fr" else "Usable documents", diagnostics.get("usable_documents", "—"))
    c3.metric("Observations acceptées" if lang == "fr" else "Accepted observations", len(observations))
    c4.metric("Rejets temporels (UTC)" if lang == "fr" else "Temporal rejections (UTC)", len(temporal_rejected))

    # Visual analytics: rejection reasons & extraction methods
    if observations or rejected:
        ch_left, ch_right = st.columns(2)
        with ch_left:
            if rejected:
                st.markdown(f"**{tr('rej_chart_title')}**")
                reason_counts: Counter[str] = Counter()
                for item in rejected:
                    reasons = item.get("rejection_reasons") or [item.get("event_anchor_reason") or "unknown"]
                    for r in reasons:
                        reason_counts[str(r)] += 1
                temp_lbl = "Temporel UTC" if lang == "fr" else "UTC Temporal"
                other_lbl = "Ancrage / Autre" if lang == "fr" else "Anchor / Other"
                rdf = pd.DataFrame(
                    [
                        {
                            "reason": k,
                            "count": v,
                            "category": temp_lbl if k in TEMPORAL_REJECTION_REASONS else other_lbl,
                        }
                        for k, v in reason_counts.most_common(8)
                    ]
                )
                r_chart = (
                    alt.Chart(rdf)
                    .mark_bar(cornerRadiusEnd=4)
                    .encode(
                        x=alt.X("count:Q", title="Nombre" if lang == "fr" else "Count"),
                        y=alt.Y("reason:N", sort="-x", title=None),
                        color=alt.Color(
                            "category:N",
                            scale=alt.Scale(
                                domain=[temp_lbl, other_lbl],
                                range=["#f59e0b", "#64748b"],
                            ),
                            title="Type",
                        ),
                        tooltip=["reason", "count", "category"],
                    )
                    .properties(height=max(160, 28 * len(rdf)))
                )
                st.altair_chart(r_chart, use_container_width=True)
        with ch_right:
            if observations:
                st.markdown(f"**{tr('method_chart_title')}**")
                m_counts = Counter(str(o.get("method") or "unknown") for o in observations)
                mdf = pd.DataFrame([{"method": k, "count": v} for k, v in m_counts.items()])
                m_chart = (
                    alt.Chart(mdf)
                    .mark_bar(cornerRadiusEnd=4, color="#087f79")
                    .encode(
                        x=alt.X("method:N", title="Méthode" if lang == "fr" else "Method"),
                        y=alt.Y("count:Q", title="Observations"),
                        tooltip=["method", "count"],
                    )
                    .properties(height=180)
                )
                st.altair_chart(m_chart, use_container_width=True)

    # Temporal disambiguation summary
    attempts = package.get("search_attempts") or []
    disambig = [
        a for a in attempts if a.get("channel") == "usgs_same_day_event_disambiguation"
    ]
    if disambig or temporal_rejected:
        competing_count = sum(int(a.get("added") or 0) for a in disambig)
        if competing_count > 0:
            msg_h = (
                f"Garde temporelle active : {competing_count} autre(s) séisme(s) détecté(s) le même jour dans la zone"
                if lang == "fr"
                else f"Temporal guard active: {competing_count} other same-day earthquake(s) detected in zone"
            )
            msg_b = (
                f"{len(temporal_rejected)} observation(s) candidate(s) ont été écartées pour cause d'heure UTC incompatible ou ambiguë."
                if lang == "fr"
                else f"{len(temporal_rejected)} candidate observation(s) rejected due to incompatible or ambiguous UTC time."
            )
            st.markdown(
                f"""
                <div class="mso-card-warn">
                    <strong>{msg_h}</strong><br/>
                    <span>{msg_b}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        elif temporal_rejected:
            st.info(
                f"Garde temporelle : {len(temporal_rejected)} observation(s) candidate(s) écartée(s) (heure incompatible avec l'événement cible)."
                if lang == "fr"
                else f"Temporal guard: {len(temporal_rejected)} candidate observation(s) rejected (time mismatch with target event)."
            )

    if observations:
        df = pd.DataFrame(observations)

        f1, f2, f3 = st.columns(3)
        with f1:
            all_lbl = "Tous" if lang == "fr" else "All"
            fields = [all_lbl] + sorted(
                {str(x) for x in df.get("field", pd.Series(dtype=str)).dropna().unique()}
            )
            sel_field = st.selectbox("Champ" if lang == "fr" else "Field", fields, key="src_filter_field")
        with f2:
            all_m_lbl = "Toutes" if lang == "fr" else "All"
            methods = [all_m_lbl] + sorted(
                {str(x) for x in df.get("method", pd.Series(dtype=str)).dropna().unique()}
            )
            sel_method = st.selectbox("Méthode" if lang == "fr" else "Method", methods, key="src_filter_method")
        with f3:
            quote_query = st.text_input(
                "Rechercher dans les citations" if lang == "fr" else "Search in quotes",
                placeholder="ex: UTC, magnitude, km…",
                key="src_filter_quote",
            ).strip()

        filtered_obs = observations
        if sel_field not in ("Tous", "All"):
            filtered_obs = [o for o in filtered_obs if str(o.get("field")) == sel_field]
        if sel_method not in ("Toutes", "All"):
            filtered_obs = [o for o in filtered_obs if str(o.get("method")) == sel_method]
        if quote_query:
            q_low = quote_query.lower()
            filtered_obs = [
                o
                for o in filtered_obs
                if q_low in str(o.get("quote", "")).lower()
                or q_low in str(o.get("publisher", "")).lower()
            ]

        st.caption(f"**{len(filtered_obs)}** / {len(observations)}")

        if filtered_obs:
            fdf = pd.DataFrame(filtered_obs)
            preferred = [
                "field",
                "value",
                "unit",
                "publisher",
                "method",
                "event_anchor_reason",
                "independent_for_consensus",
                "quote",
            ]
            st.dataframe(
                fdf[[x for x in preferred if x in fdf.columns]],
                use_container_width=True,
                hide_index=True,
            )

            for item in filtered_obs:
                pub = item.get("publisher", "Source")
                fld = item.get("field", "field")
                val = item.get("value", "—")
                anchor_reason = item.get("event_anchor_reason", "—")
                indep = item.get("independent_for_consensus", False)
                badge = ("Indépendant" if lang == "fr" else "Independent") if indep else ("Contexte" if lang == "fr" else "Context")
                title = f"{pub} · {fld} = {val} · {badge} ({anchor_reason})"
                with st.expander(title):
                    quote = item.get("quote") or "Citation absente"
                    st.markdown(
                        f'<div class="mso-quote-box">« {quote} »</div>',
                        unsafe_allow_html=True,
                    )
                    url = item.get("source_url")
                    if isinstance(url, str) and url.startswith(("https://", "http://")):
                        st.link_button("Consulter l'article source" if lang == "fr" else "Open source article", url)
                    st.json({k: v for k, v in item.items() if k not in {"quote", "source_url"}})
        else:
            st.info("Aucune observation ne correspond aux filtres actuels.")
    else:
        st.info("Aucune observation acceptée dans ce paquet.")

    with st.expander(
        f"{'Rejets temporels / horodatage' if lang == 'fr' else 'Temporal / Timestamp Rejections'} ({len(temporal_rejected)})"
    ):
        if temporal_rejected:
            tdf = pd.DataFrame(temporal_rejected)
            cols = [
                c
                for c in ("publisher", "field", "value", "event_anchor_reason", "rejection_reasons", "quote")
                if c in tdf.columns
            ]
            st.dataframe(tdf[cols] if cols else tdf, use_container_width=True, hide_index=True)
        else:
            st.write("Aucun rejet temporel." if lang == "fr" else "No temporal rejections.")

    with st.expander(
        f"{'Toutes les observations rejetées' if lang == 'fr' else 'All Rejected Candidates'} ({len(rejected)})"
    ):
        if rejected:
            rdf = pd.DataFrame(rejected)
            cols = [
                c
                for c in ("publisher", "field", "value", "event_anchor_reason", "rejection_reasons", "quote")
                if c in rdf.columns
            ]
            st.dataframe(rdf[cols] if cols else rdf, use_container_width=True, hide_index=True)
        else:
            st.write("Aucun rejet disponible." if lang == "fr" else "No rejections available.")

    if folder:
        raw = _read_jsonl(folder / "raw_documents.jsonl")
        with st.expander(
            f"{'Journal de collecte des documents' if lang == 'fr' else 'Document Collection Log'} ({len(raw)})"
        ):
            if raw:
                df_raw = pd.DataFrame(raw)
                visible = [c for c in ("publisher", "url", "status", "source_type", "reason") if c in df_raw.columns]
                st.dataframe(df_raw[visible] if visible else df_raw, use_container_width=True, hide_index=True)
            else:
                st.write("Journal non disponible." if lang == "fr" else "Log unavailable.")
        errors = folder / "llm_errors.json"
        if errors.is_file():
            with st.expander("Erreurs et exclusions LLM" if lang == "fr" else "LLM Errors & Exclusions"):
                st.json(json.loads(errors.read_text(encoding="utf-8")))
