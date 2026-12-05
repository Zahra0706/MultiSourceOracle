"""MultiSourceOracle — Unified earthquake NLP, human approval, and local Oracle UI.

The only supported blockchain write is explicitly reviewed Oracle submission
and parametric relief on the local Hardhat chain.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from web.i18n import get_lang, tr
from web.components.event_selector import parse_utc_iso, render_selector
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

if "mso_theme" not in st.session_state:
    st.session_state["mso_theme"] = "light"
if "mso_lang" not in st.session_state:
    st.session_state["mso_lang"] = "fr"
if "active_section_idx" not in st.session_state:
    st.session_state["active_section_idx"] = 0

alt.theme.enable("dark" if st.session_state["mso_theme"] == "dark" else "default")

style_file = PROJECT_ROOT / "web" / "styles" / "main.css"
if style_file.is_file():
    st.markdown(
        f"<style>{style_file.read_text(encoding='utf-8')}</style>",
        unsafe_allow_html=True,
    )

DARK_CSS = """
<style>
:root {
    --mso-bg: #0b1220;
    --mso-white: #131c2e;
    --mso-text: #f1f5f9;
    --mso-muted: #cbd5e1;
    --mso-border: #2b3b59;
    --mso-accent-soft: #0f2e33;
    --mso-success-bg: #082f25;
    --mso-success-fg: #6ee7b7;
    --mso-warn-bg: #2c1f08;
    --mso-warn-fg: #fcd34d;
    --mso-danger-bg: #2e1116;
    --mso-danger-fg: #fca5a5;
    --mso-info-bg: #102442;
    --mso-info-fg: #93c5fd;
}
[data-testid="stAppViewContainer"],
[data-testid="stHeader"] {
    background-color: #0b1220 !important;
    color: #f1f5f9 !important;
}
[data-testid="stMain"] h1,
[data-testid="stMain"] h2,
[data-testid="stMain"] h3,
[data-testid="stMain"] h4,
[data-testid="stMain"] p,
[data-testid="stMain"] label,
[data-testid="stMain"] li,
[data-testid="stMain"] [data-testid="stMarkdownContainer"],
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {
    color: #f1f5f9 !important;
}
[data-testid="stMain"] [data-testid="stCaptionContainer"],
[data-testid="stMain"] [data-testid="stCaptionContainer"] p,
[data-testid="stMain"] small {
    color: #cbd5e1 !important;
}
[data-testid="stMain"] [data-testid="stMetric"] {
    background-color: #131c2e !important;
    border-color: #2b3b59 !important;
}
[data-testid="stMain"] [data-testid="stMetricValue"] {
    color: #ffffff !important;
}
[data-testid="stMain"] [data-testid="stMetricLabel"],
[data-testid="stMain"] [data-testid="stMetricLabel"] p {
    color: #cbd5e1 !important;
}
[data-testid="stMain"] [data-testid="stExpander"] {
    background-color: #131c2e !important;
    border-color: #2b3b59 !important;
}
[data-testid="stMain"] [data-testid="stExpander"] summary,
[data-testid="stMain"] [data-testid="stExpander"] summary p {
    color: #f1f5f9 !important;
}
[data-testid="stMain"] [data-testid="stExpander"] svg {
    fill: #cbd5e1 !important;
}
[data-testid="stMain"] [data-testid="stAlert"],
[data-testid="stMain"] [data-testid="stAlertContainer"],
[data-testid="stMain"] [data-testid="stAlert"] > div,
[data-testid="stMain"] [data-baseweb="notification"] {
    background-color: #132238 !important;
    border: 1px solid #2b3b59 !important;
    color: #f1f5f9 !important;
}
[data-testid="stMain"] [data-testid="stAlert"] p,
[data-testid="stMain"] [data-testid="stAlert"] div,
[data-testid="stMain"] [data-testid="stAlert"] span {
    color: #f1f5f9 !important;
}
[data-testid="stMain"] [data-testid="stMetricDelta"] {
    background-color: #082f25 !important;
    color: #6ee7b7 !important;
    border-radius: 6px;
    padding: 2px 6px;
}
[data-testid="stMain"] [data-testid="stMetricDelta"] div,
[data-testid="stMain"] [data-testid="stMetricDelta"] span,
[data-testid="stMain"] [data-testid="stMetricDelta"] svg {
    color: #6ee7b7 !important;
    fill: #6ee7b7 !important;
}
[data-testid="stMain"] .mso-card,
[data-testid="stMain"] .mso-step {
    background-color: #131c2e !important;
    border-color: #2b3b59 !important;
    color: #cbd5e1 !important;
}
[data-testid="stMain"] .mso-step.is-done {
    background-color: #082f25 !important;
    border-color: #065f46 !important;
    color: #6ee7b7 !important;
}
[data-testid="stMain"] .mso-step.is-active {
    background-color: #0f2e33 !important;
    border-color: #0d9488 !important;
    color: #5eead4 !important;
}
[data-testid="stMain"] .mso-step.is-warn {
    background-color: #2c1f08 !important;
    border-color: #92400e !important;
    color: #fcd34d !important;
}
[data-testid="stMain"] .mso-card-warn {
    background-color: #2c1f08 !important;
    color: #fde68a !important;
}
[data-testid="stMain"] .mso-card-ok {
    background-color: #082f25 !important;
    color: #a7f3d0 !important;
}
[data-testid="stMain"] .mso-quote-box {
    background-color: #0f172a !important;
    color: #f1f5f9 !important;
}
[data-testid="stMain"] [data-baseweb="input"],
[data-testid="stMain"] [data-baseweb="select"] > div {
    background-color: #1a263b !important;
    color: #f1f5f9 !important;
    border-color: #334669 !important;
}
[data-testid="stMain"] [data-baseweb="select"] span,
[data-testid="stMain"] input {
    color: #f1f5f9 !important;
}
[data-testid="stMain"] input::placeholder {
    color: #94a3b8 !important;
    opacity: 1 !important;
}
[data-testid="stMain"] [data-baseweb="select"] svg {
    fill: #cbd5e1 !important;
}
[data-testid="stMain"] code {
    background-color: #1e293b !important;
    color: #5eead4 !important;
}
[data-testid="stMain"] .stButton button[kind="secondary"] {
    background-color: #1a263b !important;
    color: #f1f5f9 !important;
    border-color: #334669 !important;
}
[data-baseweb="popover"],
[data-baseweb="menu"],
[role="listbox"] {
    background-color: #131c2e !important;
    color: #f1f5f9 !important;
}
[role="option"] {
    color: #f1f5f9 !important;
}
</style>
"""
if st.session_state["mso_theme"] == "dark":
    st.markdown(DARK_CSS, unsafe_allow_html=True)

SECTION_KEYS = [
    "sec_1",
    "sec_2",
    "sec_3",
    "sec_4",
    "sec_5",
    "sec_6",
    "sec_7",
    "sec_8",
]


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


def load_saved(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Invalid JSON package.")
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


def navigate_to_idx(idx: int) -> None:
    if 0 <= idx < len(SECTION_KEYS):
        st.session_state["active_section_idx"] = idx
        st.session_state["nav_radio_fr"] = idx
        st.session_state["nav_radio_en"] = idx


def load_selected_archive() -> None:
    selected = st.session_state.get("selected_saved_package")
    if selected is None:
        return
    try:
        package = load_saved(Path(selected))
        set_current_package(package, Path(selected).parent)
        navigate_to_idx(0)
        st.session_state.pop("archive_error", None)
        st.session_state["archive_notice"] = (
            "Analyse enregistrée chargée." if get_lang() == "fr" else "Saved analysis loaded."
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        st.session_state["archive_error"] = str(exc)


def clear_current_package() -> None:
    st.session_state.pop("package", None)
    st.session_state.pop("package_folder", None)
    st.session_state.pop("archive_notice", None)
    navigate_to_idx(0)


def _pipeline_flags(package: dict | None, folder: Path | None) -> dict[str, bool]:
    if package is None:
        return {
            "loaded": False,
            "has_obs": False,
            "consensus_ready": False,
            "approved": False,
            "submitted": False,
            "relief_paid": False,
        }
    decision = package.get("decision") or {}
    return {
        "loaded": True,
        "has_obs": len(package.get("observations") or []) > 0,
        "consensus_ready": decision.get("analysis_status") == "CONSENSUS_READY",
        "approved": bool(folder and (folder / "approval.json").is_file()),
        "submitted": bool(folder and (folder / "oracle_submission_receipt.json").is_file()),
        "relief_paid": bool(folder and (folder / "relief_payment_receipt.json").is_file()),
    }


def render_hero_and_stepper(package: dict | None, folder: Path | None) -> None:
    if package is not None:
        ref = package.get("usgs_reference") or {}
        dt = parse_utc_iso(ref.get("time_utc"))
        dt_label = dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "—"
        mag = ref.get("magnitude")
        mag_str = f"M {mag}" if mag is not None else "M —"
        badge_html = (
            f"<div class='mso-hero-badge'>"
            f"{tr('active_event')} : <strong>{ref.get('event_id', '—')}</strong> · {mag_str}<br/>"
            f"<span>{ref.get('place', '—')} · {dt_label}</span>"
            f"</div>"
        )
    else:
        badge_html = (
            f"<div class='mso-hero-badge'>"
            f"{tr('no_event')}<br/>"
            f"<span>{tr('no_event_sub')}</span>"
            f"</div>"
        )

    st.markdown(
        f"""
        <div class="mso-hero">
            <div>
                <div class="mso-hero-title">{tr('hero_title')}</div>
                <div class="mso-hero-sub">{tr('hero_sub')}</div>
            </div>
            {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    flags = _pipeline_flags(package, folder)
    steps = [
        ("1", tr("step_1"), "is-done" if flags["loaded"] else "is-active"),
        ("2", tr("step_2"), "is-done" if flags["has_obs"] else ("is-warn" if flags["loaded"] else "")),
        ("3", tr("step_3"), "is-done" if flags["consensus_ready"] else ("is-warn" if flags["loaded"] else "")),
        ("4", tr("step_4"), "is-done" if flags["approved"] else ""),
        ("5", tr("step_5"), "is-done" if flags["submitted"] else ""),
        ("6", tr("step_6"), "is-done" if flags["relief_paid"] else ""),
    ]
    step_html = "".join(
        f"<div class='mso-step {cls}'><span class='mso-step-num'>{num}</span><span>{label}</span></div>"
        for num, label, cls in steps
    )
    st.markdown(f"<div class='mso-stepper'>{step_html}</div>", unsafe_allow_html=True)


def show_decision(decision: dict) -> None:
    lang = get_lang()
    status = str(decision.get("analysis_status") or "UNKNOWN")
    st.markdown("#### " + ("Décision de l'analyse" if lang == "fr" else "Analysis Decision"))
    if status in {
        "INSUFFICIENT_EVIDENCE",
        "REVIEW_REQUIRED_OR_INSUFFICIENT",
        "REVIEW_REQUIRED",
    }:
        st.warning(f"{'Statut' if lang == 'fr' else 'Status'} : **{status}**")
    elif status == "CONSENSUS_READY":
        st.success(
            f"{'Consensus NLP' if lang == 'fr' else 'NLP Consensus'} : **{status}** — "
            + ("approbation humaine requise." if lang == "fr" else "human approval required.")
        )
    else:
        st.info(f"{'Statut' if lang == 'fr' else 'Status'} : **{status}**")


def render_overview(package: dict) -> None:
    lang = get_lang()
    reference = package.get("usgs_reference") or {}
    decision = package.get("decision") or {}
    diagnostics = package.get("collection_diagnostics") or {}
    field_cons = package.get("field_consensus") or {}
    mag_cons = field_cons.get("magnitude") or {}

    st.subheader(tr("overview_title"))
    dt = parse_utc_iso(reference.get("time_utc"))
    dt_label = dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else (reference.get("time_utc") or "—")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Identifiant USGS" if lang == "fr" else "USGS ID", str(reference.get("event_id") or "—"))
    c2.metric(
        "Magnitude USGS (réf.)" if lang == "fr" else "USGS Magnitude (ref.)",
        reference.get("magnitude") if reference.get("magnitude") is not None else "—",
    )
    c3.metric(
        "Magnitude Consensus" if lang == "fr" else "Consensus Magnitude",
        f"{mag_cons['value']:.2f}" if isinstance(mag_cons.get("value"), (int, float)) else "—",
    )
    conf = mag_cons.get("confidence")
    c4.metric(
        "Score de confiance" if lang == "fr" else "Confidence Score",
        f"{conf * 100:.1f} %" if isinstance(conf, (int, float)) else "—",
    )

    info_col, map_col = st.columns([3, 2])
    with info_col:
        st.write("**Localisation :**" if lang == "fr" else "**Location:**", reference.get("place") or "—")
        st.write("**Date & Heure UTC :**" if lang == "fr" else "**Exact UTC Time:**", f"`{dt_label}`")
        st.write(
            "**Profondeur USGS :**" if lang == "fr" else "**USGS Depth:**",
            f"{reference.get('depth_km')} km" if reference.get("depth_km") is not None else "—",
        )
        attempts = package.get("search_attempts") or []
        disambig = [a for a in attempts if a.get("channel") == "usgs_same_day_event_disambiguation"]
        if disambig:
            competing = sum(int(a.get("added") or 0) for a in disambig)
            if competing > 0:
                st.warning(
                    f"[Collision] {competing} autre(s) séisme(s) détecté(s) le même jour (50 km) — filtrage temporel strict appliqué."
                    if lang == "fr"
                    else f"[Collision] {competing} other same-day earthquake(s) detected (50 km) — strict time filter applied."
                )
            else:
                st.success(
                    "[OK] Aucun séisme concurrent le même jour (50 km)."
                    if lang == "fr"
                    else "[OK] No competing same-day earthquake within 50 km."
                )
        show_decision(decision)
    with map_col:
        lat, lon = reference.get("latitude"), reference.get("longitude")
        if lat is not None and lon is not None:
            st.map(pd.DataFrame([{"lat": float(lat), "lon": float(lon)}]), zoom=5)

    # Rich logical visualizations on the dashboard
    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown(f"#### {tr('funnel_title')}")
        funnel_df = pd.DataFrame(
            [
                {
                    "stage": "1. URLs découvertes" if lang == "fr" else "1. Discovered URLs",
                    "count": int(diagnostics.get("discovered_urls") or 0),
                },
                {
                    "stage": "2. Docs exploitables" if lang == "fr" else "2. Usable Docs",
                    "count": int(diagnostics.get("usable_documents") or 0),
                },
                {
                    "stage": "3. Obs. acceptées" if lang == "fr" else "3. Accepted Obs.",
                    "count": int(diagnostics.get("accepted_observations") or 0),
                },
                {
                    "stage": "4. Éditeurs indép." if lang == "fr" else "4. Indep. Publishers",
                    "count": int(mag_cons.get("publisher_count") or 0),
                },
            ]
        )
        f_chart = (
            alt.Chart(funnel_df)
            .mark_bar(cornerRadiusEnd=5, color="#087f79")
            .encode(
                x=alt.X("count:Q", title="Volume" if lang == "fr" else "Count"),
                y=alt.Y("stage:N", sort=None, title=None),
                tooltip=["stage", "count"],
            )
            .properties(height=180)
        )
        st.altair_chart(f_chart, use_container_width=True)

    with ch2:
        st.markdown(f"#### {tr('mag_compare_title')}")
        usgs_mag = reference.get("magnitude")
        cons_mag = mag_cons.get("value")
        comp_rows = []
        if isinstance(usgs_mag, (int, float)):
            comp_rows.append(
                {
                    "source": "USGS (Référence)" if lang == "fr" else "USGS (Reference)",
                    "magnitude": float(usgs_mag),
                }
            )
        if isinstance(cons_mag, (int, float)):
            comp_rows.append(
                {
                    "source": "Consensus NLP/LLM",
                    "magnitude": float(cons_mag),
                }
            )
        comp_rows.append(
            {
                "source": "Seuil Relief (6.5)" if lang == "fr" else "Relief Threshold (6.5)",
                "magnitude": 6.5,
            }
        )
        m_df = pd.DataFrame(comp_rows)
        m_chart = (
            alt.Chart(m_df)
            .mark_bar(cornerRadiusEnd=5)
            .encode(
                x=alt.X("magnitude:Q", scale=alt.Scale(domain=[0, 10]), title="Magnitude"),
                y=alt.Y("source:N", sort=None, title=None),
                color=alt.Color(
                    "source:N",
                    scale=alt.Scale(range=["#f59e0b", "#087f79", "#6366f1"]),
                    legend=None,
                ),
                tooltip=["source", "magnitude"],
            )
            .properties(height=180)
        )
        st.altair_chart(m_chart, use_container_width=True)

    st.markdown(f"#### {tr('quick_nav')}")
    b1, b2, b3, b4, b5 = st.columns(5)
    with b1:
        st.button(tr("sec_2"), key="open_sources", use_container_width=True, on_click=navigate_to_idx, args=(1,))
    with b2:
        st.button(tr("sec_3"), key="open_consensus", use_container_width=True, on_click=navigate_to_idx, args=(2,))
    with b3:
        st.button(tr("sec_4"), key="open_approval", use_container_width=True, on_click=navigate_to_idx, args=(3,))
    with b4:
        st.button(tr("sec_5"), key="open_submission", use_container_width=True, on_click=navigate_to_idx, args=(4,))
    with b5:
        st.button(tr("sec_7"), key="open_blockchain", use_container_width=True, on_click=navigate_to_idx, args=(6,))


# Sidebar
with st.sidebar:
    st.markdown(
        f"""
        <div class="mso-brand">
            <div class="mso-brand-name">{tr('brand_name')}</div>
            <div class="mso-brand-sub">{tr('brand_sub')}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(f"### {tr('prefs_title')}")
    p1, p2 = st.columns(2)
    with p1:
        st.radio(
            tr("theme_label"),
            ["light", "dark"],
            format_func=lambda v: tr("theme_light") if v == "light" else tr("theme_dark"),
            horizontal=True,
            key="mso_theme",
        )
    with p2:
        st.radio(
            tr("lang_label"),
            ["fr", "en"],
            format_func=lambda v: v.upper(),
            horizontal=True,
            key="mso_lang",
        )

    st.divider()
    st.header(tr("nav_title"))
    nav_key = f"nav_radio_{get_lang()}"
    if nav_key not in st.session_state:
        st.session_state[nav_key] = st.session_state.get("active_section_idx", 0)
    section_idx = st.radio(
        tr("nav_step"),
        options=list(range(len(SECTION_KEYS))),
        format_func=lambda i: tr(SECTION_KEYS[i]),
        key=nav_key,
    )
    st.session_state["active_section_idx"] = section_idx
    st.divider()

    package = current_package()
    folder = current_folder()
    flags = _pipeline_flags(package, folder)

    st.markdown(f"**{tr('active_analysis')}**")
    if package is None:
        st.caption(tr("no_quake_loaded"))
    else:
        reference = package.get("usgs_reference") or {}
        decision = package.get("decision") or {}
        dt = parse_utc_iso(reference.get("time_utc"))
        dt_short = dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "—"
        st.markdown(
            f"""
            <div class="mso-sidebar-card">
                <div class="mso-sb-id">{reference.get('event_id') or '—'}</div>
                <div>{reference.get('place') or '—'}</div>
                <div style="opacity:0.85; font-size:0.78rem; margin-top:4px;">
                    UTC: {dt_short} · M {reference.get('magnitude', '—')}
                </div>
                <div style="margin-top:6px; font-size:0.78rem;">
                    <strong>{decision.get('analysis_status', '—')}</strong><br/>
                    {tr('step_4')}: {'OK' if flags['approved'] else 'En attente'} ·
                    On-Chain: {'OK' if flags['submitted'] else 'En attente'}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with st.expander(tr("saved_analyses"), expanded=package is None):
        saved_files = list_packages()
        if saved_files:
            st.selectbox(
                tr("archived_pkg"),
                saved_files,
                format_func=lambda path: f"{path.parent.name} · {path.parent.parent.parent.name}",
                key="selected_saved_package",
            )
            st.button(tr("load_analysis"), use_container_width=True, on_click=load_selected_archive)
            if st.session_state.get("archive_error"):
                st.error(st.session_state["archive_error"])
        else:
            st.caption(tr("no_saved"))

    if package is not None:
        st.button(tr("clear_analysis"), use_container_width=True, on_click=clear_current_package)
    st.divider()
    st.caption(tr("sidebar_footer"))

# Top Hero + Stepper
render_hero_and_stepper(current_package(), current_folder())

notice = st.session_state.pop("archive_notice", None)
if notice:
    st.success(notice)

# Page content
if section_idx == 0:
    event_id = render_selector()

    st.divider()
    st.subheader(tr("launch_title"))
    st.write(tr("launch_desc"))

    if event_id:
        st.caption(f"Target ID : `{event_id}`")

    if st.button(tr("launch_btn"), type="primary", disabled=not bool(event_id)):
        try:
            from pipeline.earthquake_pipeline import run_live_pipeline

            with st.spinner(tr("launch_spinner")):
                new_package, _proposal, out_folder = run_live_pipeline(
                    event_id,
                    output_root=PROJECT_ROOT / "outputs",
                    enable_ollama=True,
                )
            set_current_package(new_package, Path(out_folder))
            st.success(f"{out_folder}")
            st.rerun()
        except Exception as exc:
            st.error(f"Error: {exc}")

    st.divider()
    package = current_package()
    if package is not None:
        render_overview(package)
    else:
        st.info(tr("no_event_sub"))

elif section_idx == 7:
    render_real_experiments(PROJECT_ROOT, current_package())

elif section_idx == 3:
    render_human_approval(current_package(), current_folder())

elif section_idx == 4:
    render_oracle_submission(current_package(), current_folder(), PROJECT_ROOT)

elif section_idx == 5:
    render_disaster_relief(current_package(), current_folder(), PROJECT_ROOT)

else:
    package = current_package()
    if package is None:
        st.info(tr("need_package"))
        st.button(tr("go_search"), on_click=navigate_to_idx, args=(0,))
    elif section_idx == 1:
        render_sources(package, current_folder())
    elif section_idx == 2:
        render_consensus(package)
    elif section_idx == 6:
        render_blockchain(package, PROJECT_ROOT)
