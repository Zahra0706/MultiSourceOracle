"""MultiSourceOracle — earthquake NLP, human approval, and local Oracle submission.

The only supported blockchain write is explicitly reviewed Oracle submission
on the local Hardhat chain; no relief payments are sent from the interface.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from web.components.event_selector import render_selector
from web.components.source_viewer import render_sources
from web.components.consensus_viewer import render_consensus
from web.components.blockchain_viewer import render_blockchain
from web.components.human_approval import render_human_approval
from web.components.oracle_submission import render_oracle_submission
from web.components.disaster_relief import render_disaster_relief
from web.components.experiments_viewer import render_real_experiments

st.set_page_config(
    page_title="MultiSourceOracle | Earthquake Intelligence",
    layout="wide",
    initial_sidebar_state="expanded",
)

style_file = PROJECT_ROOT / "web" / "styles" / "main.css"
if style_file.is_file():
    st.markdown(
        f"<style>{style_file.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True,
    )

SECTIONS = [
    "Séismes et analyses",
    "Sources",
    "Consensus",
    "Human Approval",
    "Oracle Submission",
    "Disaster Relief",
    "Blockchain",
    "Expérimentations",
]

# Initialize BEFORE st.radio(key="active_section") is instantiated.
if st.session_state.get("active_section") not in SECTIONS:
    st.session_state["active_section"] = SECTIONS[0]


def list_packages() -> list[Path]:
    """Find saved Oracle analyses, newest first."""
    roots = [
        PROJECT_ROOT / "outputs" / "events",
        PROJECT_ROOT / "notebooks" / "multisource_oracle_new" / "events",
        PROJECT_ROOT / "multisource_oracle_new" / "events",
    ]
    files: set[Path] = set()
    for root in roots:
        if root.is_dir():
            files.update(root.glob("*/oracle_package.json"))
    return sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)


def list_benchmarks() -> list[Path]:
    """Find synthetic benchmark files without depending on the active event."""
    roots = [
        PROJECT_ROOT / "experiments",
        PROJECT_ROOT / "outputs",
        PROJECT_ROOT / "notebooks" / "multisource_oracle_new",
        PROJECT_ROOT / "multisource_oracle_new",
    ]
    files: set[Path] = set()
    for root in roots:
        if root.is_dir():
            files.update(root.rglob("synthetic_benchmark.csv"))
    return sorted(files, key=lambda path: str(path).lower())


def load_saved(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Le fichier sélectionné n'est pas un paquet JSON valide.")
    return value


def set_current_package(package: dict, folder: Path) -> None:
    st.session_state["package"] = package
    st.session_state["package_folder"] = str(folder)


def current_package() -> dict | None:
    value = st.session_state.get("package")
    return value if isinstance(value, dict) else None


def current_folder() -> Path | None:
    value = st.session_state.get("package_folder")
    return Path(value) if value else None


# Streamlit widget-state rule: change a widget's key via a callback, not
# in the main script after the widget has been created in the current run.
def navigate_to(section: str) -> None:
    if section in SECTIONS:
        st.session_state["active_section"] = section


def load_selected_archive() -> None:
    """Button callback: runs before the sidebar radio is instantiated on rerun."""
    selected = st.session_state.get("selected_saved_package")
    if selected is None:
        return
    try:
        package = load_saved(Path(selected))
        set_current_package(package, Path(selected).parent)
        st.session_state["active_section"] = SECTIONS[0]
        st.session_state.pop("archive_error", None)
        st.session_state["archive_notice"] = "Analyse enregistrée chargée."
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        st.session_state["archive_error"] = str(exc)


def clear_current_package() -> None:
    st.session_state.pop("package", None)
    st.session_state.pop("package_folder", None)
    st.session_state.pop("archive_notice", None)
    st.session_state["active_section"] = SECTIONS[0]


def show_decision(decision: dict) -> None:
    status = str(decision.get("analysis_status") or "UNKNOWN")
    st.markdown("#### Décision de l'analyse")
    if status in {
        "INSUFFICIENT_EVIDENCE",
        "REVIEW_REQUIRED_OR_INSUFFICIENT",
        "REVIEW_REQUIRED",
    }:
        st.warning(f"Statut : {status}")
    elif status == "CONSENSUS_READY":
        st.success(f"Consensus NLP : {status} — approbation humaine encore requise.")
    else:
        st.info(f"Statut : {status}")

    if not decision.get("eligible_for_blockchain_submission", False):
        st.caption("Ce paquet n'est pas autorisé à être soumis à la Blockchain.")
    else:
        st.caption(
            "Le statut du pipeline ne remplace pas la vérification d'une "
            "approbation signée ni les contrôles de la passerelle Oracle."
        )


def render_overview(package: dict) -> None:
    reference = package.get("usgs_reference") or {}
    decision = package.get("decision") or {}
    diagnostics = package.get("collection_diagnostics") or {}

    st.subheader("Analyse actuellement affichée")
    st.caption(
        "Résumé du paquet chargé, indépendamment de l'événement sélectionné "
        "dans la recherche."
    )

    first, second, third = st.columns(3)
    first.metric("Identifiant USGS", str(reference.get("event_id") or "—"))
    second.metric(
        "Magnitude USGS (référence)",
        reference.get("magnitude") if reference.get("magnitude") is not None else "—",
    )
    third.metric(
        "Profondeur USGS (km)",
        reference.get("depth_km") if reference.get("depth_km") is not None else "—",
    )
    st.write("**Localisation :**", reference.get("place") or "Non renseignée")
    st.write("**Date UTC :**", reference.get("time_utc") or "Non renseignée")
    st.caption(
        "Les valeurs USGS servent à identifier l'événement. "
        "Elles ne comptent pas comme votes éditoriaux indépendants."
    )

    show_decision(decision)

    st.markdown("#### Collecte et preuves")
    a, b, c = st.columns(3)
    a.metric("URLs découvertes", int(diagnostics.get("discovered_urls") or 0))
    b.metric("Documents exploitables", int(diagnostics.get("usable_documents") or 0))
    c.metric("Observations acceptées", int(diagnostics.get("accepted_observations") or 0))

    left, middle, right, approval_col, submit_col = st.columns(5)
    with left:
        st.button(
            "Examiner les sources", key="open_sources",
            use_container_width=True, on_click=navigate_to, args=("Sources",),
        )
    with middle:
        st.button(
            "Voir le consensus", key="open_consensus",
            use_container_width=True, on_click=navigate_to, args=("Consensus",),
        )
    with right:
        st.button(
            "Consulter la Blockchain", key="open_blockchain",
            use_container_width=True, on_click=navigate_to, args=("Blockchain",),
        )
    with approval_col:
        st.button(
            "Human Approval", key="open_approval",
            use_container_width=True, on_click=navigate_to, args=("Human Approval",),
        )
    with submit_col:
        st.button(
            "Oracle Submission", key="open_submission",
            use_container_width=True, on_click=navigate_to, args=("Oracle Submission",),
        )


def render_experiments() -> None:
    st.subheader("Expérimentations comparatives")
    st.caption(
        "Benchmarks synthétiques : ils permettent de comparer les méthodes, "
        "mais ne constituent pas une validation scientifique réelle."
    )
    benchmarks = list_benchmarks()
    if not benchmarks:
        st.info(
            "Aucun fichier synthetic_benchmark.csv trouvé. "
            "Exécute les expériences du notebook et exporte leurs résultats dans experiments/."
        )
        return

    selected = st.selectbox(
        "Jeu de résultats",
        benchmarks,
        format_func=lambda path: str(path.relative_to(PROJECT_ROOT)),
        key="selected_benchmark",
    )
    try:
        data = pd.read_csv(selected)
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        st.error(f"Impossible de lire le benchmark : {exc}")
        return
    if data.empty:
        st.info("Le fichier de benchmark sélectionné est vide.")
        return

    st.dataframe(data, use_container_width=True, hide_index=True)
    if {"method", "mae"}.issubset(data.columns):
        chart_data = data[["method", "mae"]].copy()
        chart_data["mae"] = pd.to_numeric(chart_data["mae"], errors="coerce")
        chart_data = chart_data.dropna(subset=["mae"])
        if not chart_data.empty:
            st.markdown("#### Erreur absolue moyenne par méthode")
            average = chart_data.groupby("method")["mae"].mean().sort_values()
            st.bar_chart(average)
            st.caption(
                "Une MAE plus faible indique une erreur moyenne plus faible "
                "dans ce benchmark."
            )


# Main header
st.title("MultiSourceOracle")
st.caption(
    "Analyse multi-sources de séismes · Extraction NLP/Ollama · "
    "Consensus vérifiable · Oracle Blockchain local"
)

# Sidebar
with st.sidebar:
    st.header("Navigation")
    section = st.radio("Section", SECTIONS, key="active_section")
    st.divider()

    package = current_package()
    st.markdown("**Analyse affichée**")
    if package is None:
        st.caption("Aucun séisme chargé.")
    else:
        reference = package.get("usgs_reference") or {}
        decision = package.get("decision") or {}
        st.markdown(f"**{reference.get('event_id') or 'Identifiant inconnu'}**")
        st.caption(str(decision.get("analysis_status") or "Statut inconnu"))

    with st.expander("Analyses enregistrées", expanded=package is None):
        saved_files = list_packages()
        if saved_files:
            st.selectbox(
                "Paquet archivé",
                saved_files,
                format_func=lambda path: (
                    f"{path.parent.name} · {path.parent.parent.parent.name}"
                ),
                key="selected_saved_package",
            )
            st.button(
                "Charger cette analyse",
                use_container_width=True,
                on_click=load_selected_archive,
            )
            if st.session_state.get("archive_error"):
                st.error(f"Chargement impossible : {st.session_state['archive_error']}")
        else:
            st.caption("Aucune analyse enregistrée.")

    if package is not None:
        st.button(
            "Retirer l'analyse affichée",
            use_container_width=True,
            on_click=clear_current_package,
        )
    st.divider()
    st.caption(
        "Blockchain : consultation des contrats. "
        "Oracle Submission : envoi local autorisé après revue et confirmation."
    )

notice = st.session_state.pop("archive_notice", None)
if notice:
    st.success(notice)

# Page content
if section == "Séismes et analyses":
    st.subheader("Explorer les événements")
    st.caption(
        "Recherche par lieu, dates ou identifiant USGS, puis sélection d'un séisme à analyser."
    )
    event_id = render_selector()

    st.divider()
    st.subheader("Lancer une analyse")
    st.write(
        "Le pipeline collecte des documents Web/PDF et recherche des citations "
        "vérifiables. La magnitude USGS identifie l'événement, "
        "mais ne constitue pas un vote indépendant."
    )

    if event_id:
        st.caption(f"Événement sélectionné pour la prochaine analyse : `{event_id}`")
    else:
        st.info("Sélectionne un séisme ci-dessus ou saisis un identifiant USGS.")

    if st.button(
        "Analyser le séisme sélectionné",
        type="primary",
        disabled=not bool(event_id),
    ):
        try:
            from pipeline.earthquake_pipeline import run_live_pipeline
            with st.spinner(
                "Collecte Web, extraction des preuves et calcul du consensus en cours..."
            ):
                new_package, _proposal, folder = run_live_pipeline(
                    event_id,
                    output_root=PROJECT_ROOT / "outputs",
                    enable_ollama=True,
                )
            set_current_package(new_package, Path(folder))
            st.success(f"Analyse terminée et enregistrée : {folder}")
        except Exception as exc:
            st.error(f"L'analyse a échoué : {exc}")

    st.divider()
    package = current_package()
    if package is not None:
        render_overview(package)
    else:
        st.info(
            "Aucune analyse affichée. Lance une analyse ou charge un paquet "
            "depuis la barre latérale."
        )

elif section == "Expérimentations":
    render_real_experiments(PROJECT_ROOT, current_package())

elif section == "Human Approval":
    render_human_approval(current_package(), current_folder())

elif section == "Oracle Submission":
    render_oracle_submission(current_package(), current_folder(), PROJECT_ROOT)

elif section == "Disaster Relief":
    render_disaster_relief(
        current_package(),
        current_folder(),
        PROJECT_ROOT,
    )

else:
    package = current_package()
    if package is None:
        st.info("Lance une analyse ou charge un paquet pour accéder à cette section.")
        st.button(
            "Aller à la recherche de séismes",
            on_click=navigate_to,
            args=(SECTIONS[0],),
        )
    elif section == "Sources":
        render_sources(package, current_folder())
    elif section == "Consensus":
        render_consensus(package)
    elif section == "Blockchain":
        st.caption(
            "Lecture seule : cette interface ne signe aucune approbation, "
            "ne soumet aucune transaction et ne déclenche aucun versement."
        )
        render_blockchain(package, PROJECT_ROOT)
