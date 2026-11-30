
"""Comparative experiments on real earthquakes."""

from __future__ import annotations

import json
import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from experiments.consensus_experiments import compare_real_event
from pipeline.earthquake_pipeline import (
    MIN_CONFIDENCE,
    MIN_PUBLISHERS,
)


def render_interpretation(result):
    """Generate a factual interpretation of the comparison."""

    comparison = result["comparison"].set_index("method")

    robust_error = comparison.loc[
        "proposed_robust", "absolute_error"
    ]

    better = []
    equal = []
    worse = []

    for method, row in comparison.iterrows():
        if method == "proposed_robust":
            continue

        error = row["absolute_error"]

        if pd.isna(error) or pd.isna(robust_error):
            continue

        if math.isclose(error, robust_error, abs_tol=1e-9):
            equal.append(row["label"])
        elif robust_error < error:
            better.append(row["label"])
        else:
            worse.append(row["label"])

    st.markdown("#### Interprétation des résultats")

    if result["publisher_count"] == 1:
        st.info(
            "Un seul éditeur est disponible. "
            "La comparaison de la robustesse des méthodes "
            "reste donc limitée."
        )

    if better:
        st.write(
            "**Erreur plus faible que :** "
            + ", ".join(better)
        )

    if equal:
        st.write(
            "**Précision équivalente à :** "
            + ", ".join(equal)
        )

    if worse:
        st.write(
            "**Erreur plus élevée que :** "
            + ", ".join(worse)
        )

    if result["outlier_publishers"]:
        st.write(
            f"Notre méthode a écarté "
            f'{len(result["outlier_publishers"])} '
            "éditeur(s) présentant des valeurs atypiques."
        )

    if result["robust_status"] == "CONSENSUS_READY":
        st.success(
            "Le consensus satisfait les critères "
            "de confiance et de couverture."
        )
    else:
        reasons = []

        if result["accepted_publisher_count"] < MIN_PUBLISHERS:
            reasons.append(
                f'{result["accepted_publisher_count"]} '
                f"éditeur(s) retenu(s), "
                f"{MIN_PUBLISHERS} minimum requis"
            )

        if result["robust_confidence"] < MIN_CONFIDENCE:
            reasons.append(
                f'confiance de {result["robust_confidence"]:.2%}, '
                f"seuil requis de {MIN_CONFIDENCE:.0%}"
            )

        st.warning(
            "Consensus non prêt : "
            + (" ; ".join(reasons) or result["robust_status"])
            + "."
        )


def render_individual(result):
    st.write("**Séisme :**", result["event_id"])
    st.write("**Localisation :**", result["place"] or "—")

    a, b, c, d = st.columns(4)

    a.metric(
        "Magnitude USGS",
        result["reference_magnitude"],
    )

    b.metric(
        "Consensus robuste",
        result["robust_magnitude"],
    )

    c.metric(
        "Confiance",
        f'{result["robust_confidence"]:.2%}',
    )

    d.metric(
        "Éditeurs retenus",
        f'{result["accepted_publisher_count"]}/'
        f'{result["publisher_count"]}',
    )

    comparison = result["comparison"].copy()

    # Comparative magnitude chart
    st.markdown("#### Comparaison des magnitudes")

    chart_data = comparison.dropna(
        subset=["prediction"]
    ).copy()

    chart_data["type"] = chart_data["method"].apply(
        lambda method: (
            "Notre méthode"
            if method == "proposed_robust"
            else "Méthodes classiques"
        )
    )

    order = comparison["label"].tolist()

    bars = alt.Chart(chart_data).mark_bar(
        cornerRadiusEnd=4
    ).encode(
        x=alt.X(
            "prediction:Q",
            title="Magnitude",
            scale=alt.Scale(domain=[0, 10]),
        ),
        y=alt.Y(
            "label:N",
            sort=order,
            title=None,
        ),
        color=alt.Color(
            "type:N",
            scale=alt.Scale(
                domain=[
                    "Méthodes classiques",
                    "Notre méthode",
                ],
                range=["#7895B2", "#16A085"],
            ),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("label:N", title="Méthode"),
            alt.Tooltip(
                "prediction:Q",
                title="Magnitude",
                format=".2f",
            ),
            alt.Tooltip(
                "absolute_error:Q",
                title="Erreur absolue",
                format=".4f",
            ),
        ],
    )

    labels = alt.Chart(chart_data).mark_text(
        align="left",
        dx=5,
    ).encode(
        x="prediction:Q",
        y=alt.Y("label:N", sort=order),
        text=alt.Text("prediction:Q", format=".2f"),
    )

    reference = pd.DataFrame({
        "magnitude": [result["reference_magnitude"]]
    })

    rule = alt.Chart(reference).mark_rule(
        color="#E67E22",
        strokeDash=[5, 4],
        strokeWidth=2,
    ).encode(
        x="magnitude:Q"
    )

    st.altair_chart(
        (bars + labels + rule).properties(height=230),
        use_container_width=True,
    )

    st.caption(
        "Ligne orange : référence USGS — "
        "Barre verte : notre méthode."
    )

    # Quantitative comparison
    st.markdown("#### Résultats comparatifs")

    display = comparison[[
        "label",
        "prediction",
        "absolute_error",
        "confidence",
    ]].copy()

    display["prediction"] = display["prediction"].map(
        lambda v: f"{v:.2f}" if pd.notna(v) else "—"
    )

    display["absolute_error"] = display["absolute_error"].map(
        lambda v: f"{v:.4f}" if pd.notna(v) else "—"
    )

    display["confidence"] = display["confidence"].map(
        lambda v: f"{v:.2%}" if pd.notna(v) else "—"
    )

    display.columns = [
        "Méthode",
        "Magnitude",
        "Erreur absolue",
        "Confiance",
    ]

    st.table(display.set_index("Méthode"))

    st.caption(
        "Single Source : "
        + result["single_source_publisher"]
        + " (ordre alphabétique)."
    )

    render_interpretation(result)

    # Publisher votes
    with st.expander("Votes des éditeurs", expanded=True):
        publishers = result["publisher_details"].copy()

        publishers["status"] = publishers["status"].map({
            "RETAINED": "Retenu",
            "OUTLIER": "Atypique",
        })

        publishers.columns = [
            "Éditeur",
            "Magnitude",
            "Statut",
        ]

        st.table(publishers.set_index("Éditeur"))


def render_global(results):
    if not results:
        st.info("Aucun séisme comparable.")
        return

    events = pd.DataFrame([
        {
            "Séisme": r["event_id"],
            "USGS": r["reference_magnitude"],
            "Consensus": r["robust_magnitude"],
            "Confiance (%)": r["robust_confidence"] * 100,
            "Statut": r["robust_status"],
        }
        for r in results
    ])

    comparisons = pd.concat(
        [r["comparison"] for r in results],
        ignore_index=True,
    )

    metrics = comparisons.groupby(
        "label", sort=False
    ).agg(
        MAE=("absolute_error", "mean"),
        Predictions=("prediction_available", "sum"),
    ).reset_index()

    ready = int(
        (events["Statut"] == "CONSENSUS_READY").sum()
    )

    robust_mae = metrics.loc[
        metrics["label"] == "Proposed Robust", "MAE"
    ].iloc[0]

    a, b, c = st.columns(3)

    a.metric("Séismes comparés", len(results))

    b.metric(
        "MAE robuste",
        f"{robust_mae:.4f}"
        if pd.notna(robust_mae) else "—",
    )

    c.metric(
        "Consensus prêts",
        f"{ready}/{len(results)}",
    )

    st.markdown("#### Erreur absolue moyenne (MAE)")

    metrics["type"] = metrics["label"].apply(
        lambda label: (
            "Notre méthode"
            if label == "Proposed Robust"
            else "Méthodes classiques"
        )
    )

    chart = alt.Chart(metrics).mark_bar(
        cornerRadiusEnd=4
    ).encode(
        x=alt.X("MAE:Q", title="Erreur absolue moyenne"),
        y=alt.Y(
            "label:N",
            sort=metrics["label"].tolist(),
            title=None,
        ),
        color=alt.Color(
            "type:N",
            scale=alt.Scale(
                domain=[
                    "Méthodes classiques",
                    "Notre méthode",
                ],
                range=["#7895B2", "#16A085"],
            ),
            legend=None,
        ),
        tooltip=[
            "label:N",
            alt.Tooltip("MAE:Q", format=".4f"),
            "Predictions:Q",
        ],
    )

    labels = alt.Chart(metrics).mark_text(
        align="left",
        dx=5,
    ).encode(
        x="MAE:Q",
        y=alt.Y(
            "label:N",
            sort=metrics["label"].tolist(),
        ),
        text=alt.Text("MAE:Q", format=".4f"),
    )

    st.altair_chart(
        (chart + labels).properties(height=230),
        use_container_width=True,
    )

    st.table(
        metrics[["label", "MAE", "Predictions"]]
        .round(4)
        .rename(columns={
            "label": "Méthode",
            "Predictions": "Prédictions disponibles",
        })
        .set_index("Méthode")
    )

    st.markdown("#### Résultats par séisme")

    st.table(
        events.round(2).set_index("Séisme")
    )

    st.caption(
        "La MAE inclut les estimations numériques "
        "des consensus non prêts. "
        "Les résultats sont limités à cet échantillon."
    )


def render_real_experiments(
    project_root: Path,
    current_package: dict | None = None,
):
    st.subheader("Expérimentations comparatives")

    archives = {}
    errors = []

    for path in sorted(
        (project_root / "outputs" / "events")
        .glob("*/oracle_package.json")
    ):
        try:
            package = json.loads(
                path.read_text(encoding="utf-8")
            )

            result = compare_real_event(package)
            archives[result["event_id"]] = result

        except Exception as exc:
            errors.append(f"{path.parent.name}: {exc}")

    global_results = dict(archives)

    current, history, global_tab = st.tabs([
        "Séisme en cours",
        "Historique",
        "Bilan global",
    ])

    with current:
        if current_package is None:
            st.info("Aucune analyse actuellement chargée.")
        else:
            try:
                result = compare_real_event(current_package)
                global_results[result["event_id"]] = result
                render_individual(result)

            except Exception as exc:
                st.warning(f"Comparaison impossible : {exc}")

    with history:
        if archives:
            selected = st.selectbox(
                "Séisme enregistré",
                sorted(archives),
                key="experiment_history",
            )

            render_individual(archives[selected])
        else:
            st.info("Aucune analyse archivée comparable.")

    with global_tab:
        render_global(list(global_results.values()))

        if errors:
            with st.expander(
                f"Analyses exclues ({len(errors)})"
            ):
                for error in errors:
                    st.warning(error)

    st.caption(
        "Confiance heuristique, non probabiliste. "
        "L'indépendance éditoriale ne garantit pas "
        "l'indépendance des mesures. "
        "USGS intervient aussi dans la recherche documentaire."
    )
