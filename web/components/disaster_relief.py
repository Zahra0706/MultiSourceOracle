"""Local Hardhat disaster relief interface."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from oracle_service.relief_bridge import (
    connect_local_hardhat,
    validate_relief_deployment,
    verify_oracle_record,
    check_eligibility,
    create_payment_preview,
    validate_payment_preview,
    register_payment_preview,
    execute_relief_payment,
    ReliefRejected,
)

from web.components.human_approval import _config
from web.components.oracle_submission import (
    _read_and_validate,
)

PREVIEW_KEY = "mso_relief_payment_preview"
RECEIPT_FILENAME = "relief_payment_receipt.json"


def render_disaster_relief(
    package: dict | None,
    folder: Path | None,
    project_root: Path,
) -> None:

    st.subheader("Disaster Relief & ETH Disbursement")

    st.caption(
        "Parametric earthquake relief demonstration "
        "on local Hardhat chain 31337."
    )

    st.info(
        "Simulation environment: all ETH used here "
        "is local test ETH with no real monetary value."
    )

    deployment_path = (
        project_root / "outputs" / "local_relief_deployment.json"
    )

    blockchain_dir = project_root / "blockchain"

    # --------------------------------------------------
    # 1. Blockchain connection and contract configuration
    # --------------------------------------------------

    st.markdown("#### 1. Blockchain & Relief Contract")

    try:
        w3 = connect_local_hardhat()

        relief = validate_relief_deployment(
            w3,
            deployment_path,
            blockchain_dir,
        )

        oracle_address = (
            relief.functions.earthquakeOracle().call()
        )

        administrator = (
            relief.functions.administrator().call()
        )

        threshold = (
            relief.functions.triggerMagnitudeX10().call()
        )

        payout_wei = relief.functions.payoutWei().call()

        balance_wei = w3.eth.get_balance(relief.address)

        oracle_deployment_path = (
            project_root / "outputs" / "local_oracle_deployment.json"
        )

        oracle_deployment = json.loads(
            oracle_deployment_path.read_text(encoding="utf-8")
        )

        if (
            oracle_deployment.get("chain_id") != 31337
            or oracle_deployment.get("oracle_address", "").lower()
            != oracle_address.lower()
        ):
            raise ReliefRejected(
                "Relief contract does not reference the expected Oracle."
            )

    except Exception as exc:
        st.session_state.pop(PREVIEW_KEY, None)
        st.error(f"Relief contract unavailable: {exc}")
        if "Relief deployment file missing" in str(exc):
            st.info(
                "Déploie le contrat Relief en local dans CMD avec :\n"
                "`set PYTHONPATH=.` puis `python scripts\\deploy_local_relief.py`"
            )
        return

    st.success("Connected to local Hardhat — Chain ID 31337")

    a, b, c = st.columns(3)

    a.metric(
        "Contract balance",
        f"{w3.from_wei(balance_wei, 'ether')} ETH",
    )

    b.metric(
        "Fixed payout",
        f"{w3.from_wei(payout_wei, 'ether')} ETH",
    )

    c.metric(
        "Magnitude threshold",
        f"{threshold / 10:.1f}",
    )

    with st.expander("Contract configuration"):
        st.write("**Relief contract:**", relief.address)
        st.write("**Earthquake Oracle:**", oracle_address)
        st.write("**Administrator:**", administrator)
        st.write("**RPC:**", "http://127.0.0.1:8545")
        st.write("**Chain ID:**", w3.eth.chain_id)

    # --------------------------------------------------
    # 2. Verify the approved earthquake
    # --------------------------------------------------

    st.divider()
    st.markdown("#### 2. Verified Earthquake")

    if folder is None or not isinstance(package, dict):
        st.session_state.pop(PREVIEW_KEY, None)
        st.info(
            "Load an approved earthquake analysis "
            "from the sidebar first."
        )
        return

    cfg = _config()

    if cfg is None:
        st.session_state.pop(PREVIEW_KEY, None)
        st.error("Trusted reviewer configuration is missing.")
        return

    try:
        package_path, candidate = _read_and_validate(
            project_root,
            folder,
            package,
            cfg,
        )

        approval_path = package_path.parent / "approval.json"

        trusted_public_key = Path(
            cfg["trusted_public_key_path"]
        ).expanduser().resolve()

        if package_path.parent.name != candidate["event_id"]:
            raise ReliefRejected("Event directory mismatch.")

        event = verify_oracle_record(
            w3,
            oracle_address,
            package_path,
            approval_path,
            trusted_public_key,
            blockchain_dir,
        )

        if event.get("verified") is not True:
            raise ReliefRejected("Oracle record verification failed.")

    except Exception as exc:
        st.session_state.pop(PREVIEW_KEY, None)
        st.error(f"Earthquake verification failed: {exc}")
        return

    st.success(
        "ON-CHAIN VERIFICATION SUCCESS — "
        "Oracle record matches the approved package."
    )

    a, b, c = st.columns(3)

    a.metric("Event ID", event["event_id"])

    b.metric(
        "Verified magnitude",
        f"{event['magnitude_x10'] / 10:.1f}",
    )

    c.metric(
        "Confidence",
        f"{event['confidence_bps'] / 100:.2f}%",
    )

    st.write(
        "**Independent publishers:**",
        event["independent_publishers"],
    )

    with st.expander("Evidence hash"):
        st.code(event["evidence_hash"], language="text")

    # --------------------------------------------------
    # 3. Beneficiary selection and eligibility
    # --------------------------------------------------

    st.divider()
    st.markdown("#### 3. Beneficiary & Payment Eligibility")

    accounts = [
        account
        for account in w3.eth.accounts
        if account.lower() != administrator.lower()
    ]

    if not accounts:
        st.session_state.pop(PREVIEW_KEY, None)
        st.error("No local test beneficiary account available.")
        return

    recipient = st.selectbox(
        "Select a local Hardhat beneficiary",
        accounts,
        key="mso_relief_recipient",
    )

    try:
        eligibility = check_eligibility(
            w3,
            package_path,
            approval_path,
            trusted_public_key,
            recipient,
            deployment_path,
            blockchain_dir,
        )

    except Exception as exc:
        st.session_state.pop(PREVIEW_KEY, None)
        st.error(f"Eligibility verification failed: {exc}")
        return

    labels = {
        "deployment_valid": "Valid Relief deployment",
        "oracle_verified": "Verified Oracle record",
        "magnitude_sufficient": "Magnitude reaches the threshold",
        "not_already_paid": "Event has not already been paid",
        "balance_sufficient": "Sufficient contract balance",
        "recipient_valid": "Valid local beneficiary",
        "administrator_available": "Local administrator available",
    }

    for name, passed in eligibility["checks"].items():
        label = labels.get(name, name)

        if passed:
            st.write(f"[OK] {label}")
        else:
            st.write(f"[FAIL] {label}")

    if eligibility["eligible"]:
        st.success("Earthquake eligible for relief payment.")
    else:
        st.session_state.pop(PREVIEW_KEY, None)
        st.warning("Earthquake is not eligible for a new payment.")

        for reason in eligibility["reasons"]:
            st.write(f"- {reason}")

    # --------------------------------------------------
    # 4. Payment simulation
    # --------------------------------------------------

    st.divider()
    st.markdown("#### 4. Payment Simulation (Dry Run)")

    if st.button(
        "Simulate ETH Payment",
        type="primary",
        disabled=not eligibility["eligible"],
        use_container_width=True,
        key="mso_relief_simulate",
    ):
        st.session_state.pop(PREVIEW_KEY, None)

        try:
            with st.spinner("Simulating local ETH disbursement..."):
                preview = create_payment_preview(
                    w3,
                    package_path,
                    approval_path,
                    trusted_public_key,
                    recipient,
                    deployment_path,
                    blockchain_dir,
                )

            register_payment_preview(preview)

            st.session_state[PREVIEW_KEY] = {
                "preview": preview,
                "trusted_hash": preview["preview_hash"],
            }

        except Exception as exc:
            st.error(f"Payment simulation failed: {exc}")

    preview_ready = False
    saved_preview = st.session_state.get(PREVIEW_KEY)

    if saved_preview is not None:
        try:
            preview = saved_preview["preview"]
            payload = preview["payload"]

            if (
                payload["event_id"] != event["event_id"]
                or payload["evidence_hash"] != event["evidence_hash"]
                or payload["recipient"].lower() != recipient.lower()
                or not eligibility["eligible"]
            ):
                raise ReliefRejected(
                    "Payment parameters changed. Run a new simulation."
                )

            report = validate_payment_preview(
                w3,
                preview,
                saved_preview["trusted_hash"],
                deployment_path,
                blockchain_dir,
            )

        except Exception as exc:
            st.session_state.pop(PREVIEW_KEY, None)
            st.warning(f"Payment preview invalid: {exc}")

        else:
            preview_ready = True
            st.success(
                "Dry run successful. No transaction was submitted."
            )

            a, b, c = st.columns(3)

            a.metric(
                "Simulated payout",
                f"{w3.from_wei(payload['payout_wei'], 'ether')} ETH",
            )

            b.metric(
                "Estimated gas",
                payload["estimated_gas"],
            )

            c.metric(
                "Estimated network fee",
                f"{w3.from_wei(payload['estimated_fee_wei'], 'ether'):.8f} ETH",
            )

            st.caption(
                f"Preview validity at last check: "
                f"{report['remaining_seconds']} seconds."
            )

            with st.expander("Payment preview details"):
                st.json(preview)

    # --------------------------------------------------
    # 5. Administrator confirmation
    # --------------------------------------------------
    st.divider()
    st.markdown("#### 5. Administrator Confirmation")

    if preview_ready and eligibility["eligible"]:
        st.write("**Event:**", event["event_id"])
        st.write("**Beneficiary:**", recipient)
        st.write("**Payment amount:**", f"{w3.from_wei(payout_wei, 'ether')} ETH")

        with st.form("mso_relief_confirmation_form", clear_on_submit=True):
            confirmed_event_id = st.text_input("Type the exact earthquake event ID")
            administrator_password = st.text_input("Administrator password", type="password")
            confirmation = st.checkbox("I authorize one local Hardhat test ETH payment.")
            submitted = st.form_submit_button("Confirm & Disburse ETH", type="primary", use_container_width=True)

        if submitted:
            payment_context = st.session_state.pop(PREVIEW_KEY, None)
            if payment_context is None:
                st.error("Run a new payment simulation.")
                return

            try:
                with st.spinner("Executing and verifying local ETH payment..."):
                    result = execute_relief_payment(
                        w3=w3,
                        preview=payment_context["preview"],
                        trusted_preview_hash=payment_context["trusted_hash"],
                        package_path=package_path,
                        approval_path=approval_path,
                        trusted_public_key=trusted_public_key,
                        administrator_password=administrator_password,
                        confirmed_event_id=confirmed_event_id,
                        confirmation=confirmation,
                        deployment_path=deployment_path,
                        blockchain_dir=blockchain_dir,
                    )
            except Exception as exc:
                st.error(f"Payment execution or verification failed: {exc}")
                st.warning("Check the blockchain payment state before attempting another transaction.")
                return

            st.divider()
            st.markdown("#### 6. Payout Verification")
            st.success("ETH DISBURSEMENT SUCCESS - Payment verified on-chain.")
            receipt_path = package_path.parent / RECEIPT_FILENAME
            try:
                with receipt_path.open("x", encoding="utf-8") as stream:
                    json.dump(result, stream, indent=2, ensure_ascii=False)
                st.caption(f"Payment receipt saved: {receipt_path.name}")
            except OSError as exc:
                st.warning(f"Payment verified, but receipt could not be saved: {exc}")

            a, b, c = st.columns(3)
            a.metric("Payout", f"{result['payout_eth']} ETH")
            b.metric("Contract balance after payment", f"{w3.from_wei(result['contract_balance_after_wei'], 'ether')} ETH")
            c.metric("Receipt status", result["receipt_status"])
            st.json(result)
            st.button("Refresh blockchain status", key="mso_relief_refresh")
            return

    elif eligibility["already_paid"]:
        st.info("This earthquake has already received a payment.")
    else:
        st.info("Complete a successful payment simulation before confirming the transaction.")

    # --------------------------------------------------
    # 6. Payout verification
    # --------------------------------------------------
    st.divider()
    st.markdown("#### 6. Payout Verification")

    if eligibility["already_paid"]:
        st.success("The Relief contract confirms that this earthquake has been paid.")
        receipt_path = package_path.parent / RECEIPT_FILENAME
        if receipt_path.is_file():
            try:
                saved_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                st.caption("Saved payment report - independent receipt verification pending.")
                st.json(saved_receipt)
            except (OSError, ValueError) as exc:
                st.warning(f"Cannot read payment report: {exc}")
        else:
            st.warning("Payment recorded on-chain, but no local receipt was found.")
    else:
        st.info("No payment is recorded for this earthquake on the current Relief contract.")
