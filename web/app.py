"""MultiSourceOracle — Streamlit interface for real NLP results (safe/read-only MVP)."""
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

st.set_page_config(page_title="MultiSourceOracle", page_icon="🌐", layout="wide")
style_file = PROJECT_ROOT / "web" / "styles" / "main.css"
if style_file.is_file():
    st.markdown(f"<style>{style_file.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def list_packages() -> list[Path]:
    roots = [PROJECT_ROOT / "outputs" / "events",
             PROJECT_ROOT / "notebooks" / "multisource_oracle_new" / "events",
             PROJECT_ROOT / "multisource_oracle_new" / "events"]
    files = []
    for root in roots:
        if root.exists():
            files.extend(root.glob("*/oracle_package.json"))
    return sorted(set(files), key=lambda p: p.stat().st_mtime, reverse=True)


def load_saved(path: Path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Le fichier sélectionné n'est pas un paquet JSON valide")
    return value


st.title("MultiSourceOracle")
st.caption("Validation d'événements sismiques par sources textuelles indépendantes, NLP/Ollama et Oracle Blockchain local")

with st.sidebar:
    st.header("Navigation")
    section = st.radio("Section", ["Séismes et analyses", "Sources", "Consensus", "Blockchain", "Expérimentations"])
    st.divider()
    saved_files = list_packages()
    st.write("**Analyses enregistrées**")
    if saved_files:
        selected_file = st.selectbox("Paquet archivé", saved_files,
                                     format_func=lambda p: f"{p.parent.name} · {p.parent.parent.parent.name}")
        if st.button("Charger le paquet enregistré"):
            try:
                st.session_state.package = load_saved(selected_file)
                st.session_state.package_folder = str(selected_file.parent)
                st.success("Paquet chargé depuis les fichiers locaux.")
            except Exception as exc:
                st.error(f"Chargement impossible : {exc}")
    else:
        st.caption("Aucun paquet enregistré pour l'instant.")
    if st.button("Effacer l'analyse affichée"):
        st.session_state.pop("package", None)
        st.session_state.pop("package_folder", None)
        st.rerun()

if section == "Séismes et analyses":
    event_id = render_selector()
    st.divider()
    st.subheader("2 · Lancer le pipeline NLP")
    st.write("Le programme recherchera automatiquement des sources Web/PDF et utilisera l'extraction Ollama selon la configuration du pipeline.")
    ollama = st.checkbox("Activer Ollama local", value=True)
    if st.button("Lancer l'analyse", type="primary", disabled=not bool(event_id)):
        try:
            from pipeline.earthquake_pipeline import run_live_pipeline
            with st.spinner("Collecte, extraction et agrégation en cours. Consulte aussi le terminal Streamlit pour les journaux."):
                package, proposal, folder = run_live_pipeline(
                    event_id, output_root=PROJECT_ROOT / "outputs", enable_ollama=ollama
                )
            st.session_state.package = package
            st.session_state.package_folder = str(folder)
            st.success(f"Analyse enregistrée : {folder}")
        except Exception as exc:
            st.error(f"Échec de l'analyse : {exc}")
    st.divider()
    package = st.session_state.get("package")
    if package:
        ref = package.get("usgs_reference") or {}
        a, b, c, d = st.columns(4)
        a.metric("Séisme", ref.get("event_id", "—"))
        b.metric("Magnitude USGS (référence)", ref.get("magnitude", "—"))
        c.metric("Profondeur USGS (km)", ref.get("depth_km", "—"))
        d.metric("Décision", (package.get("decision") or {}).get("analysis_status", "—"))
        st.write("**Lieu :**", ref.get("place", "—"))
        st.write("**Date UTC :**", ref.get("time_utc", "—"))
        st.caption("La magnitude USGS sert à identifier l'événement et ne compte pas comme vote éditorial indépendant.")
    else:
        st.info("Sélectionne un séisme et lance l'analyse, ou charge une analyse enregistrée dans la barre latérale.")

else:
    package = st.session_state.get("package")
    if not isinstance(package, dict):
        st.info("Charge d'abord un paquet dans la barre latérale ou lance une analyse.")
    elif section == "Sources":
        folder_str = st.session_state.get("package_folder")
        render_sources(package, Path(folder_str) if folder_str else None)
    elif section == "Consensus":
        render_consensus(package)
    elif section == "Blockchain":
        render_blockchain(package, PROJECT_ROOT)
    elif section == "Expérimentations":
        st.subheader("Expérimentations comparatives")
        st.caption("Résultats de benchmark synthétique uniquement. Ne pas les présenter comme des validations réelles.")
        folder_str = st.session_state.get("package_folder")
        file = Path(folder_str) / "synthetic_benchmark.csv" if folder_str else None
        if file and file.is_file():
            df = pd.read_csv(file)
            st.dataframe(df, use_container_width=True, hide_index=True)
            if {"method", "mae"}.issubset(df.columns):
                st.bar_chart(df.groupby("method")["mae"].mean())
        else:
            st.info("Aucun synthetic_benchmark.csv n'est associé à cette analyse. Les expériences réelles seront ajoutées séparément.")
