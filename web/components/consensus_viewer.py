"""Display publisher votes, confidence breakdown, outlier detection, and USGS comparison."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from web.i18n import get_lang, tr


def _fmt(value, precision=3):
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:.{precision}f}"
    return str(value)


def render_consensus(package: dict) -> None:
    lang = get_lang()
    st.subheader(tr("consensus_title"))
    decision = package.get("decision") or {}
    reference = package.get("usgs_reference") or {}
    status = decision.get("analysis_status", "INCONNU")

    if status == "CONSENSUS_READY":
        st.success(
            f"**{status}** — "
            + ("Prêt pour la revue humaine." if lang == "fr" else "Ready for human review.")
        )
    else:
        st.warning(f"**{status}**")

    st.caption(
        "Les scores sont heuristiques et ne sont pas des probabilités calibrées."
        if lang == "fr"
        else "Scores are heuristic and not calibrated probabilities."
    )

    fields = package.get("field_consensus") or {}
    if not fields:
        st.warning("Aucun consensus disponible." if lang == "fr" else "No consensus available.")
        return

    for key, field in fields.items():
        if not isinstance(field, dict):
            continue

        st.markdown(f"#### `{key}`")
        val = field.get("value")
        conf = field.get("confidence")
        agree = field.get("agreement")
        pub_count = field.get("publisher_count", "—")

        ref_val = reference.get(key)
        delta_str = None
        if isinstance(val, (int, float)) and isinstance(ref_val, (int, float)):
            delta_str = f"Δ USGS : {val - ref_val:+.2f}"

        m, c, p, s = st.columns(4)
        m.metric(
            "Valeur retenue (médiane)" if lang == "fr" else "Consensus value (median)",
            _fmt(val, 2),
            delta=delta_str,
        )
        c.metric(
            "Score de confiance" if lang == "fr" else "Confidence score",
            f"{conf * 100:.1f} %" if isinstance(conf, (int, float)) else "—",
        )
        p.metric(
            "Éditeurs indépendants" if lang == "fr" else "Independent publishers",
            pub_count,
        )
        s.metric(
            "Accord inter-sources" if lang == "fr" else "Inter-source agreement",
            f"{agree * 100:.0f} %" if isinstance(agree, (int, float)) else "—",
        )

        if isinstance(conf, (int, float)):
            st.progress(
                min(max(float(conf), 0.0), 1.0),
                text=f"{'Confiance' if lang == 'fr' else 'Confidence'} : {conf * 100:.2f} %",
            )

        outliers = set(map(str, field.get("outlier_publishers") or []))
        votes = field.get("publisher_votes") or {}
        components = field.get("score_components") or {}

        col_left, col_right = st.columns([3, 2])
        with col_left:
            if votes:
                st.markdown(f"**{tr('votes_chart_title')}**")
                rows = []
                for pub, v in votes.items():
                    is_out = str(pub) in outliers
                    rows.append(
                        {
                            "publisher": str(pub),
                            "value": float(v),
                            "role": (
                                ("Outlier (écarté)" if lang == "fr" else "Outlier (excluded)")
                                if is_out
                                else ("Inlier (retenu)" if lang == "fr" else "Inlier (accepted)")
                            ),
                        }
                    )
                df = pd.DataFrame(rows)
                color_scale = alt.Scale(
                    domain=[
                        "Inlier (retenu)" if lang == "fr" else "Inlier (accepted)",
                        "Outlier (écarté)" if lang == "fr" else "Outlier (excluded)",
                    ],
                    range=["#087f79", "#ef4444"],
                )
                bars = (
                    alt.Chart(df)
                    .mark_bar(cornerRadiusEnd=5)
                    .encode(
                        x=alt.X("value:Q", title=key),
                        y=alt.Y("publisher:N", sort="-x", title=None),
                        color=alt.Color("role:N", scale=color_scale, title="Statut"),
                        tooltip=["publisher", "value", "role"],
                    )
                )
                layers = [bars]
                if isinstance(val, (int, float)):
                    rule_cons = (
                        alt.Chart(pd.DataFrame({"x": [float(val)]}))
                        .mark_rule(color="#0ea5e9", strokeWidth=2.5)
                        .encode(x="x:Q")
                    )
                    layers.append(rule_cons)
                if isinstance(ref_val, (int, float)):
                    rule_usgs = (
                        alt.Chart(pd.DataFrame({"x": [float(ref_val)]}))
                        .mark_rule(color="#f59e0b", strokeDash=[5, 4], strokeWidth=2)
                        .encode(x="x:Q")
                    )
                    layers.append(rule_usgs)
                chart = alt.layer(*layers).properties(height=max(180, 34 * len(df)))
                st.altair_chart(chart, use_container_width=True)
                st.caption(
                    "Ligne bleue = Médiane Consensus · Ligne jaune pointillée = Référence USGS"
                    if lang == "fr"
                    else "Blue line = Consensus Median · Dashed yellow = USGS Reference"
                )

        with col_right:
            if components:
                st.markdown(f"**{tr('score_comp_title')}**")
                comp_rows = [
                    {
                        "metric": (
                            "Couverture éditeurs" if lang == "fr" else "Publisher coverage"
                        ),
                        "score_pct": round(float(components.get("publisher_coverage", 0)) * 100, 1),
                    },
                    {
                        "metric": (
                            "Fraction cohérente" if lang == "fr" else "Inlier fraction"
                        ),
                        "score_pct": round(float(components.get("inlier_fraction", 0)) * 100, 1),
                    },
                    {
                        "metric": (
                            "Cohérence numérique" if lang == "fr" else "Numeric consistency"
                        ),
                        "score_pct": round(float(components.get("numeric_consistency", 0)) * 100, 1),
                    },
                ]
                cdf = pd.DataFrame(comp_rows)
                c_chart = (
                    alt.Chart(cdf)
                    .mark_bar(cornerRadiusEnd=5, color="#0d9488")
                    .encode(
                        x=alt.X("score_pct:Q", scale=alt.Scale(domain=[0, 100]), title="%"),
                        y=alt.Y("metric:N", title=None),
                        tooltip=["metric", "score_pct"],
                    )
                    .properties(height=150)
                )
                st.altair_chart(c_chart, use_container_width=True)

            if votes:
                st.dataframe(
                    df.rename(
                        columns={
                            "publisher": "Éditeur" if lang == "fr" else "Publisher",
                            "value": "Valeur" if lang == "fr" else "Value",
                            "role": "Statut" if lang == "fr" else "Status",
                        }
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

        if outliers:
            st.warning(
                ("Éditeurs atypiques écartés du consensus : " if lang == "fr" else "Outlier publishers excluded: ")
                + ", ".join(sorted(outliers))
            )
        if field.get("publisher_independence_warning"):
            st.caption(field["publisher_independence_warning"])

        with st.expander(f"JSON ({key})"):
            st.json(field)
        st.divider()

    if decision.get("eligible_for_blockchain_proposal") is False:
        st.error(
            "Aucune proposition Blockchain autorisée par le pipeline pour ce paquet."
            if lang == "fr"
            else "No Blockchain proposal authorized by the pipeline for this package."
        )
    with st.expander("Décision complète du pipeline" if lang == "fr" else "Full pipeline decision"):
        st.json(decision)
