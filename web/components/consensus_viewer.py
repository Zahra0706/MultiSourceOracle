"""Display publisher votes, consensus and methodological warnings."""
import pandas as pd
import streamlit as st


def _fmt(value, precision=3):
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value:.{precision}f}"
    return str(value)


def render_consensus(package: dict) -> None:
    st.subheader("Consensus et confiance")
    decision = package.get("decision") or {}
    status = decision.get("analysis_status", "INCONNU")
    st.write(f"**Décision globale :** `{status}`")
    st.caption("Les scores sont heuristiques et ne sont pas des probabilités calibrées.")
    fields = package.get("field_consensus") or {}
    if not fields:
        st.warning("Aucun consensus disponible.")
        return
    for key, field in fields.items():
        if not isinstance(field, dict):
            continue
        st.markdown(f"#### {key}")
        m, c, p, s = st.columns(4)
        m.metric("Valeur retenue", _fmt(field.get("value"), 2))
        conf = field.get("confidence")
        c.metric("Confiance", f"{conf*100:.2f} %" if isinstance(conf, (int, float)) else "—")
        p.metric("Éditeurs recensés", field.get("publisher_count", "—"))
        s.metric("Accord", f"{field['agreement']*100:.0f} %" if isinstance(field.get("agreement"), (int, float)) else "—")
        st.write(f"**Statut :** `{field.get('status', 'INCONNU')}`")
        votes = field.get("publisher_votes") or {}
        if votes:
            df = pd.DataFrame([{"éditeur": k, "valeur": v} for k, v in votes.items()])
            st.bar_chart(df.set_index("éditeur")["valeur"])
            st.dataframe(df, use_container_width=True, hide_index=True)
        if field.get("outlier_publishers"):
            st.warning("Éditeurs atypiques : " + ", ".join(map(str, field["outlier_publishers"])))
        if field.get("publisher_independence_warning"):
            st.caption(field["publisher_independence_warning"])
        with st.expander("Détails du consensus"):
            st.json(field)

    st.divider()
    if decision.get("eligible_for_blockchain_proposal") is False:
        st.error("Aucune proposition Blockchain autorisée par le pipeline.")
    st.json(decision)
