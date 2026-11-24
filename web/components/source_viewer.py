"""Transparent view of retrieved publications and verbatim evidence."""
from pathlib import Path
import json
import pandas as pd
import streamlit as st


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


def render_sources(package: dict, folder: Path | None) -> None:
    st.subheader("Sources, observations et citations")
    diagnostics = package.get("collection_diagnostics") or {}
    a, b, c = st.columns(3)
    a.metric("URLs découvertes", diagnostics.get("discovered_urls", "—"))
    b.metric("Documents exploitables", diagnostics.get("usable_documents", "—"))
    c.metric("Observations acceptées", len(package.get("observations") or []))

    observations = package.get("observations") or []
    if observations:
        df = pd.DataFrame(observations)
        preferred = ["field", "value", "unit", "publisher", "source_url", "quote", "method", "measurement_origin", "independent_for_consensus", "event_match_valid", "evidence_valid"]
        st.dataframe(df[[x for x in preferred if x in df.columns]], use_container_width=True, hide_index=True)
        for i, item in enumerate(observations):
            title = f"{item.get('publisher', 'Source inconnue')} · {item.get('field', 'champ')} = {item.get('value', '—')}"
            with st.expander(title):
                st.write("**Citation extraite :**")
                st.write(item.get("quote") or "Citation absente")
                url = item.get("source_url")
                if isinstance(url, str) and url.startswith(("https://", "http://")):
                    st.link_button("Consulter la source", url)
                st.json({k: v for k, v in item.items() if k not in {"quote", "source_url"}})
    else:
        st.info("Aucune observation acceptée dans ce paquet.")

    rejected = package.get("rejected_candidates") or []
    with st.expander(f"Observations rejetées ({len(rejected)})"):
        if rejected:
            st.dataframe(pd.DataFrame(rejected), use_container_width=True, hide_index=True)
        else:
            st.write("Aucun rejet disponible.")

    if folder:
        raw = _read_jsonl(folder / "raw_documents.jsonl")
        with st.expander(f"Journal de collecte des documents ({len(raw)})"):
            if raw:
                df = pd.DataFrame(raw)
                visible = [c for c in ("publisher", "url", "status", "source_type", "reason") if c in df.columns]
                st.dataframe(df[visible] if visible else df, use_container_width=True, hide_index=True)
            else:
                st.write("Journal des documents non disponible.")
        errors = folder / "llm_errors.json"
        if errors.is_file():
            with st.expander("Erreurs et exclusions LLM"):
                st.json(json.loads(errors.read_text(encoding="utf-8")))
