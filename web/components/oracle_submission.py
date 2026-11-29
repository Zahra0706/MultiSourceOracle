"""Local Hardhat Oracle submission and independent on-chain verification.

Submission is restricted to an authenticated reviewer session and requires a new
password check, successful dry run, and exact-event confirmation. Never submits
relief payments or uses a nonlocal Ethereum network.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import streamlit as st

from oracle_service.bridge import (
    BridgeRejected,
    check_onchain,
    find_artifact,
    get_contract,
    send_local_transaction,
    verify_for_submission,
)
from oracle_service.evidence import evidence_hash, load_package
from web.components.human_approval import _authenticated, _check_password, _config

RPC_URL = "http://127.0.0.1:8545"
CHAIN_ID = 31337
PREVIEW_TTL_SECONDS = 5 * 60
PREVIEW_KEY = "mso_oracle_submission_preview"
RECEIPT_FILENAME = "oracle_submission_receipt.json"


class SubmissionBlocked(ValueError):
    """Raised if any local-chain or approval requirement is not satisfied."""


@dataclass
class SubmissionContext:
    package_path: Path
    folder: Path
    candidate: dict
    w3: Any
    contract: Any
    chain_fingerprint: str


def _get_deployment(project_root: Path) -> dict:
    """Read the verified deployment record rather than trusting a typed address."""
    record_path = project_root / "outputs" / "local_oracle_deployment.json"
    if not record_path.is_file():
        raise SubmissionBlocked(
            "Oracle deployment record missing: outputs/local_oracle_deployment.json. "
            "Deploy the local contract before using this page."
        )
    try:
        deployment = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise SubmissionBlocked(f"Invalid deployment record: {exc}") from exc
    if not isinstance(deployment, dict) or deployment.get("chain_id") != CHAIN_ID:
        raise SubmissionBlocked("Deployment record is not for local Hardhat chain 31337.")
    addr = deployment.get("oracle_address")
    if not isinstance(addr, str) or not addr:
        raise SubmissionBlocked("Deployment record does not include an Oracle address.")
    return deployment


def _safe_package_path(project_root: Path, folder: Path) -> Path:
    """Only allow the authoritative generated LIVE packages in outputs/events."""
    root = (project_root / "outputs" / "events").resolve()
    folder = folder.resolve()
    if not folder.is_relative_to(root) or folder == root:
        raise SubmissionBlocked("On-chain submission requires a package under outputs/events/<event_id>.")
    package_path = folder / "oracle_package.json"
    if not package_path.is_file():
        raise SubmissionBlocked("Original oracle_package.json was not found on disk.")
    if not package_path.resolve().is_relative_to(root):
        raise SubmissionBlocked("Package path points outside the allowed output directory.")
    return package_path


def _read_and_validate(project_root: Path, folder: Path, displayed_package: dict | None, cfg: dict) -> tuple[Path, dict]:
    if not isinstance(displayed_package, dict):
        raise SubmissionBlocked("Load an earthquake analysis first.")
    package_path = _safe_package_path(project_root, folder)
    disk_package = load_package(package_path)
    if evidence_hash(displayed_package) != evidence_hash(disk_package):
        raise SubmissionBlocked("Displayed analysis differs from the saved package. Reload the analysis.")
    approval_path = folder / "approval.json"
    if not approval_path.is_file():
        raise SubmissionBlocked("Human approval is missing. Complete Human Approval before submission.")
    try:
        approval_record = json.loads(approval_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise SubmissionBlocked(f"Human approval cannot be read: {exc}") from exc
    key_file = Path(cfg["trusted_public_key_path"]).expanduser().resolve()
    if not key_file.is_file():
        raise SubmissionBlocked("Configured trusted reviewer public key is missing.")
    candidate = verify_for_submission(disk_package, approval_record, key_file)
    return package_path, candidate


def prepare_context(project_root: Path, folder: Path, displayed_package: dict, cfg: dict) -> SubmissionContext:
    """Recheck the disk package and approval, RPC, deployed code, and contract ABI."""
    project_root = project_root.resolve()
    package_path, candidate = _read_and_validate(project_root, folder, displayed_package, cfg)
    if package_path.parent.name != candidate["event_id"]:
        raise SubmissionBlocked("Event ID does not match its event output directory.")
    deployment = _get_deployment(project_root)
    # Web3 imported here so the rest of Streamlit still works without RPC access.
    from web3 import Web3

    w3 = Web3(Web3.HTTPProvider(RPC_URL, request_kwargs={"timeout": 12}))
    if not w3.is_connected():
        raise SubmissionBlocked("Local Hardhat RPC is unreachable at 127.0.0.1:8545.")
    if w3.eth.chain_id != CHAIN_ID:
        raise SubmissionBlocked("Refusing non-Hardhat network.")
    contract = get_contract(w3, deployment["oracle_address"], find_artifact(project_root / "blockchain"))
    operator = w3.to_checksum_address(contract.functions.operator().call())
    if deployment.get("operator") and w3.to_checksum_address(deployment["operator"]) != operator:
        raise SubmissionBlocked("Deployment operator does not match the contract operator.")
    # A restarted Hardhat node may reuse the same address. Actual record existence
    # and deployed bytecode are checked by the bridge on each attempt.
    chain_fingerprint = w3.eth.get_block(0).hash.hex()
    return SubmissionContext(package_path, folder, candidate, w3, contract, chain_fingerprint)


def read_onchain(ctx: SubmissionContext) -> dict | None:
    """Read the on-chain record; only mark it verified after exact field comparison."""
    record = ctx.contract.functions.getEvent(ctx.candidate["event_id"]).call()
    if not bool(record[5]):
        return None
    from scripts.verify_onchain_oracle import compare_record

    result = compare_record(record, ctx.candidate)
    result["contract"] = ctx.contract.address
    result["chain_id"] = ctx.w3.eth.chain_id
    return result


def _preview_token(ctx: SubmissionContext) -> str:
    """Bind the preview to the approved data and the currently deployed contract."""
    payload = {
        "candidate": ctx.candidate,
        "contract": ctx.contract.address,
        "chain_id": ctx.w3.eth.chain_id,
        "genesis": ctx.chain_fingerprint,
        "code_hash": ctx.w3.keccak(ctx.w3.eth.get_code(ctx.contract.address)).hex(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def dry_run(ctx: SubmissionContext) -> dict:
    """Call bridge checks and ensure the permitted local operator is unlocked."""
    gate = check_onchain(ctx.w3, ctx.contract, ctx.candidate)
    accounts = {ctx.w3.to_checksum_address(a) for a in ctx.w3.eth.accounts}
    if gate["operator"] not in accounts:
        raise SubmissionBlocked("Contract operator is not unlocked on the active local Hardhat node.")
    # Gas estimation is a read-only EVM simulation and catches contract reverts.
    fn = ctx.contract.functions.submitEarthquake(
        ctx.candidate["event_id"],
        ctx.candidate["magnitude_x10"],
        ctx.candidate["confidence_bps"],
        ctx.candidate["independent_publishers"],
        bytes.fromhex(ctx.candidate["evidence_hash"][2:]),
    )
    gas = fn.estimate_gas({"from": gate["operator"]})
    return {"policy": gate, "estimated_gas": int(gas), "candidate": ctx.candidate}


def submit_and_verify(ctx: SubmissionContext) -> tuple[dict, dict]:
    """Send once through the existing bridge, then independently verify the record."""
    receipt = send_local_transaction(ctx.w3, ctx.contract, ctx.candidate, confirmation=True)
    verified = read_onchain(ctx)
    if verified is None or verified.get("verified") is not True:
        raise SubmissionBlocked("Transaction succeeded but independent on-chain verification failed.")
    verified["transaction_hash"] = receipt["transaction_hash"]
    verified["transaction_block"] = receipt["block_number"]
    return receipt, verified


def _write_receipt(ctx: SubmissionContext, receipt: dict, verified: dict) -> Path:
    target = ctx.folder / RECEIPT_FILENAME
    document = {"transaction": receipt, "onchain": verified}
    # Do not silently overwrite previous evidence.
    with target.open("x", encoding="utf-8") as stream:
        json.dump(document, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return target


def render_oracle_submission(package: dict | None, folder: Path | None, project_root: Path) -> None:
    st.subheader("Oracle Submission & Verification")
    st.caption(
        "Authorized local Hardhat workflow (chain 31337). The application does not "
        "submit relief payments."
    )
    cfg = _config()
    if cfg is None:
        st.error("Reviewer configuration is missing from local Streamlit secrets.")
        return
    if not _authenticated():
        st.warning("Reviewer authentication is required. Unlock the Human Approval page first.")
        return
    if folder is None or not isinstance(package, dict):
        st.info("Load the approved earthquake analysis from the sidebar first.")
        return
    try:
        ctx = prepare_context(project_root, folder, package, cfg)
    except (BridgeRejected, SubmissionBlocked, FileNotFoundError, ValueError, OSError, KeyError, TypeError) as exc:
        st.error(f"Submission unavailable: {exc}")
        return
    except Exception as exc:
        # Network and RPC providers can raise external web3 errors.
        st.error(f"Cannot connect to the local Oracle: {type(exc).__name__}: {exc}")
        return

    a, b, c = st.columns(3)
    a.metric("Event", ctx.candidate["event_id"])
    b.metric("Approved magnitude", f"{ctx.candidate['magnitude_x10'] / 10:.1f}")
    c.metric("Approved confidence", f"{ctx.candidate['confidence_bps'] / 100:.2f}%")
    st.write("**Independent editorial publishers:**", ctx.candidate["independent_publishers"])
    st.write("**Contract:**", ctx.contract.address)
    st.write("**Chain ID:**", ctx.w3.eth.chain_id)
    st.code(ctx.candidate["evidence_hash"], language="text")

    st.markdown("#### Blockchain record")
    try:
        existing = read_onchain(ctx)
    except (BridgeRejected, SubmissionBlocked, ValueError) as exc:
        st.error(f"An event is stored but it does not match the signed package: {exc}")
        return
    except Exception as exc:
        st.error(f"Blockchain read failed: {type(exc).__name__}: {exc}")
        return
    if existing is not None:
        st.success("ON-CHAIN VERIFICATION SUCCESS — the contract matches the approved package.")
        st.json(existing)
        target = ctx.folder / RECEIPT_FILENAME
        if target.is_file():
            try:
                st.json(json.loads(target.read_text(encoding="utf-8")))
            except (OSError, UnicodeError, ValueError):
                st.warning("The saved local transaction receipt is not readable; on-chain verification still passed.")
        st.caption("The event is already registered. No new transaction is permitted for the same event ID.")
        st.session_state.pop(PREVIEW_KEY, None)
        return

    st.info("The approved event has not yet been registered on this local Oracle contract.")
    token = _preview_token(ctx)
    preview = st.session_state.get(PREVIEW_KEY)
    preview_is_valid = (
        isinstance(preview, dict)
        and preview.get("token") == token
        and time.monotonic() - preview.get("time", 0) <= PREVIEW_TTL_SECONDS
    )
    if st.button("1. Run pre-submission checks (dry run)", use_container_width=True):
        st.session_state.pop(PREVIEW_KEY, None)
        try:
            with st.spinner("Validating contract requirements without broadcasting..."):
                results = dry_run(ctx)
            st.session_state[PREVIEW_KEY] = {"token": token, "time": time.monotonic(), "results": results}
            st.success("Dry run passed. No transaction was submitted.")
            st.json(results)
            preview_is_valid = True
        except Exception as exc:
            st.error(f"Dry run rejected: {type(exc).__name__}: {exc}")
            preview_is_valid = False
    elif preview_is_valid:
        st.success("Dry run passed for the displayed approved package and deployed contract.")
        st.json(preview["results"])
    else:
        st.caption("Run the dry run to unlock the confirmed local transaction step.")

    if not preview_is_valid:
        return

    with st.form("confirmed_local_submission", clear_on_submit=True):
        st.markdown("#### 2. Confirm the local Oracle transaction")
        typed_id = st.text_input("Type the exact USGS event ID")
        reviewer_password = st.text_input("Re-enter reviewer password", type="password")
        confirmed = st.checkbox("I authorize ONE Oracle submission on local Hardhat chain 31337.")
        submitted = st.form_submit_button("Confirm and submit Oracle event", type="primary")
    if not submitted:
        return
    # Clear the session preview immediately so repeating the browser action
    # cannot trigger a second broadcast using a prior approval.
    st.session_state.pop(PREVIEW_KEY, None)
    if typed_id.strip() != ctx.candidate["event_id"] or not confirmed:
        st.error("Event identity and explicit transaction consent are required.")
        return
    if not _authenticated() or not _check_password(reviewer_password, cfg["password_hash"]):
        st.error("Reviewer password verification failed. No transaction was submitted.")
        return
    try:
        with st.spinner("Rechecking approval and sending a local Oracle transaction..."):
            fresh = prepare_context(project_root, folder, package, cfg)
            if _preview_token(fresh) != token:
                raise SubmissionBlocked("The package, contract, or node changed after the dry run.")
            # Re-run policy, duplicate and gas checks immediately before send.
            dry_run(fresh)
            receipt, verified = submit_and_verify(fresh)
        st.success("Transaction confirmed. ON-CHAIN VERIFICATION SUCCESS.")
        st.json({"transaction": receipt, "onchain": verified})
        try:
            path = _write_receipt(fresh, receipt, verified)
            st.caption(f"Local verification receipt: {path.relative_to(project_root)}")
        except FileExistsError:
            st.warning("The event is verified, but a previous local receipt already exists. It was not overwritten.")
        except OSError as exc:
            st.warning(f"The event is verified on-chain, but the local receipt could not be saved: {exc}")
    except Exception as exc:
        st.error(f"Submission or verification failed: {type(exc).__name__}: {exc}")
        st.info("If an RPC failure occurred after broadcast, verify the on-chain event before attempting any new submission.")
