"""Local-only human review and Ed25519 approval for admissible Oracle packages.

This page does not broadcast blockchain transactions. Signing keys remain server-side,
outside the repository. Access requires a reviewer password and a pinned public key.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

import streamlit as st

from oracle_service.approve import sign_approval, verify_approval
from oracle_service.evidence import evidence_hash, load_package
from oracle_service.validate import validate_oracle_package

_SESSION_SECONDS = 15 * 60


def _config() -> dict | None:
    """A missing/incomplete configuration disables signing (fail closed)."""
    try:
        cfg = st.secrets["human_approval"]
        result = {k: str(cfg[k]) for k in (
            "password_hash", "approver_label", "private_key_path", "trusted_public_key_path"
        )}
        if not all(result.values()):
            return None
        return result
    except (KeyError, FileNotFoundError, OSError, TypeError, ValueError):
        return None


def _check_password(password: str, encoded: str) -> bool:
    """Compare a PBKDF2-SHA256 password hash without storing plaintext passwords."""
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        rounds_n = int(rounds)
        if not (200_000 <= rounds_n <= 2_000_000):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if len(salt) < 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds_n)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError):
        return False


def _authenticated() -> bool:
    expiry = st.session_state.get("mso_reviewer_expires", 0)
    if not isinstance(expiry, (float, int)) or time.monotonic() >= expiry:
        st.session_state.pop("mso_reviewer_expires", None)
        return False
    return True


def _approve_to_disk(package_path: Path, cfg: dict) -> tuple[Path, dict]:
    """Reload the authoritative on-disk package, sign and immediately verify.

    Exclusive output creation prevents silently replacing prior approvals.
    """
    if package_path.name != "oracle_package.json":
        raise ValueError("Approval requires the original oracle_package.json")
    package = load_package(package_path)
    valid, reason, candidate = validate_oracle_package(package)
    if not valid or candidate is None:
        raise ValueError(f"The package is not eligible for approval: {reason}")
    if package.get("mode") != "LIVE":
        raise ValueError("Only LIVE packages may be approved")
    private_path = Path(cfg["private_key_path"]).expanduser().resolve()
    public_path = Path(cfg["trusted_public_key_path"]).expanduser().resolve()
    if not private_path.is_file() or not public_path.is_file():
        raise ValueError("The configured reviewer keys could not be found")
    # Refuse keys stored under the project directory.
    project = Path(__file__).resolve().parents[2]
    if private_path.is_relative_to(project):
        raise ValueError("Private signing keys must be stored outside the Git repository")
    record = sign_approval(package, private_path, cfg["approver_label"])
    ok, reason = verify_approval(package, record, public_path)
    if not ok:
        raise ValueError(f"Signature rejected by configured trusted key: {reason}")
    output = package_path.parent / "approval.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
    return output, record


def render_human_approval(package: dict | None, folder: Path | None) -> None:
    st.subheader("Human Approval")
    st.caption("Restricted local review. An approval is an off-chain Ed25519 signature; no Ethereum transaction is sent.")
    cfg = _config()
    if cfg is None:
        st.error("Approval is not configured. Set [human_approval] in local Streamlit secrets before using this page.")
        return

    if not _authenticated():
        attempts = int(st.session_state.get("mso_reviewer_failures", 0))
        blocked_until = float(st.session_state.get("mso_reviewer_blocked_until", 0))
        if time.monotonic() < blocked_until:
            st.error("Too many failed attempts. Login is temporarily blocked for this session.")
            return
        with st.form("reviewer_login", clear_on_submit=True):
            password = st.text_input("Reviewer password", type="password")
            login = st.form_submit_button("Unlock review", type="primary")
        if login:
            if _check_password(password, cfg["password_hash"]):
                st.session_state["mso_reviewer_expires"] = time.monotonic() + _SESSION_SECONDS
                st.session_state["mso_reviewer_failures"] = 0
                st.rerun()
            else:
                failures = attempts + 1
                st.session_state["mso_reviewer_failures"] = failures
                if failures >= 5:
                    st.session_state["mso_reviewer_blocked_until"] = time.monotonic() + 300
                    st.session_state["mso_reviewer_failures"] = 0
                st.error("Authentication failed.")
        return

    st.button("Lock review", on_click=lambda: st.session_state.pop("mso_reviewer_expires", None))
    st.caption("Local reviewer session active. Access expires after 15 minutes.")

    if not isinstance(package, dict) or folder is None:
        st.info("Load an existing event analysis to start the review.")
        return

    package_path = folder / "oracle_package.json"
    if not package_path.is_file():
        st.warning("No original oracle_package.json was found. In-memory analysis data cannot be approved.")
        return
    try:
        disk_package = load_package(package_path)
        # Do not trust a stale/different cached Streamlit session package.
        if evidence_hash(package) != evidence_hash(disk_package):
            st.error("The package has changed on disk. Reload the saved analysis before reviewing it.")
            return
        valid, reason, candidate = validate_oracle_package(disk_package)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        st.error(f"Package validation failed: {exc}")
        return

    event = disk_package.get("usgs_reference") or {}
    consensus = disk_package.get("field_consensus") or {}
    decision = disk_package.get("decision") or {}

    st.markdown("#### Event and decision")
    one, two, three = st.columns(3)
    one.metric("USGS event ID", str(event.get("event_id") or "Unknown"))
    two.metric("NLP decision", str(decision.get("analysis_status") or "Unknown"))
    three.metric("USGS magnitude (reference)", str(event.get("magnitude") or "—"))
    st.write("**Place:**", event.get("place") or "Unknown")
    st.write("**UTC event time:**", event.get("time_utc") or "Unknown")
    st.code(evidence_hash(disk_package), language="text")
    st.caption("The evidence hash binds the signature to the exact JSON content.")

    if valid and candidate is not None:
        st.success("The package passed the Python Oracle validation rules. Human judgment is still required.")
    else:
        st.error(f"This package cannot be approved: {reason}")

    st.markdown("#### Proposed consensus")
    for field_name in ("magnitude", "depth_km"):
        field = consensus.get(field_name) or {}
        with st.expander(field_name, expanded=(field_name == "magnitude")):
            st.write("**Consensus value:**", field.get("value"))
            st.write("**Confidence:**", field.get("confidence"))
            st.write("**Status:**", field.get("status"))
            st.write("**Publisher count:**", field.get("publisher_count"))
            votes = field.get("publisher_votes") or []
            if votes:
                st.dataframe(votes, use_container_width=True)

    st.markdown("#### Source evidence")
    observations = disk_package.get("observations") or []
    if observations:
        for index, item in enumerate(observations):
            if not isinstance(item, dict):
                continue
            publisher = item.get("publisher") or item.get("publisher_name") or "Unknown publisher"
            with st.expander(f"{index + 1}. {publisher} — {item.get('field', 'observation')}"):
                st.write("**Value:**", item.get("value"))
                st.write("**Source URL:**", item.get("source_url") or item.get("url") or "Not recorded")
                st.write("**Verifiable quote:**", item.get("quote") or "Not recorded")
                st.write("**Evidence valid:**", item.get("evidence_valid"))
                st.write("**Event matched:**", item.get("event_match_valid"))
                st.write("**Independent for consensus:**", item.get("independent_for_consensus"))
    else:
        st.warning("The package has no observations.")

    existing_path = package_path.parent / "approval.json"
    if existing_path.exists():
        try:
            record = json.loads(existing_path.read_text(encoding="utf-8"))
            ok, message = verify_approval(disk_package, record, cfg["trusted_public_key_path"])
            (st.success if ok else st.error)(f"Saved approval: {message}")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            st.error(f"Saved approval could not be verified: {exc}")
        st.caption("Existing approvals are never overwritten from the interface.")
        return

    if not valid or candidate is None:
        return

    with st.form("approve_package_form", clear_on_submit=True):
        checked_sources = st.checkbox("I reviewed the original source documents and citations.")
        checked_identity = st.checkbox("I checked the event identity, UTC time, and competing earthquakes.")
        checked_values = st.checkbox("I reviewed the magnitude, confidence, and publisher independence.")
        typed_event = st.text_input("Type the USGS event ID to confirm the approval")
        submitted = st.form_submit_button("Sign human approval", type="primary")
    if submitted:
        if not (checked_sources and checked_identity and checked_values):
            st.error("Every review confirmation is required.")
        elif typed_event.strip() != str(event.get("event_id") or ""):
            st.error("Event ID confirmation does not match.")
        else:
            try:
                # Check the same package is still shown immediately before signing.
                if evidence_hash(load_package(package_path)) != evidence_hash(disk_package):
                    raise ValueError("Package modified during review; reload before signing")
                output, _record = _approve_to_disk(package_path, cfg)
                st.success(f"Signed and verified human approval saved: {output.name}")
                st.info("No blockchain transaction has been submitted. Run the bridge separately after review.")
            except FileExistsError:
                st.error("An approval already exists; no file was overwritten.")
            except (OSError, ValueError, TypeError, KeyError) as exc:
                st.error(f"Approval was not created: {exc}")
