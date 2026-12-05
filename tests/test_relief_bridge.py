"""Unit tests for the local Disaster Relief bridge."""

import json
from unittest.mock import MagicMock, patch

import pytest
from web3 import Web3

from oracle_service.relief_bridge import (
    LOCAL_RPC,
    ReliefRejected,
    check_eligibility,
    validate_relief_deployment,
    dry_run_disbursement,
)


ADMIN = Web3.to_checksum_address("0x" + "1" * 40)
RECIPIENT = Web3.to_checksum_address("0x" + "2" * 40)
ORACLE = Web3.to_checksum_address("0x" + "3" * 40)
RELIEF = Web3.to_checksum_address("0x" + "4" * 40)

PAYOUT = 10**16
BALANCE = 10**18


@pytest.fixture
def context():
    """Create a simulated blockchain and Relief contract."""

    w3 = MagicMock()
    w3.is_address.side_effect = Web3.is_address
    w3.to_checksum_address.side_effect = Web3.to_checksum_address
    w3.keccak.side_effect = Web3.keccak

    w3.eth.chain_id = 31337
    w3.eth.accounts = [ADMIN, RECIPIENT]
    w3.eth.get_balance.return_value = BALANCE

    relief = MagicMock()
    relief.address = RELIEF

    relief.functions.earthquakeOracle().call.return_value = ORACLE
    relief.functions.administrator().call.return_value = ADMIN
    relief.functions.triggerMagnitudeX10().call.return_value = 65
    relief.functions.payoutWei().call.return_value = PAYOUT
    relief.functions.paidEvents().call.return_value = False

    event = {
        "event_id": "test-earthquake",
        "magnitude_x10": 67,
        "confidence_bps": 9500,
        "independent_publishers": 7,
        "evidence_hash": "0x" + "ab" * 32,
        "verified": True,
    }

    return w3, relief, event


def evaluate(context, recipient=RECIPIENT):
    """Run eligibility checks using simulated dependencies."""

    w3, relief, event = context

    with patch(
        "oracle_service.relief_bridge.validate_relief_deployment",
        return_value=relief,
    ), patch(
        "oracle_service.relief_bridge.verify_oracle_record",
        return_value=event,
    ):
        return check_eligibility(
            w3,
            "test_package.json",
            "test_approval.json",
            "test_public.pem",
            recipient,
        )


def test_eligible_event(context):
    result = evaluate(context)

    assert result["eligible"] is True
    assert result["reasons"] == []
    assert all(result["checks"].values())


def test_magnitude_below_trigger(context):
    _, _, event = context
    event["magnitude_x10"] = 58

    result = evaluate(context)

    assert result["eligible"] is False
    assert result["checks"]["magnitude_sufficient"] is False
    assert "Magnitude below trigger" in result["reasons"]


def test_magnitude_equal_to_trigger(context):
    _, _, event = context
    event["magnitude_x10"] = 65

    result = evaluate(context)

    assert result["eligible"] is True


def test_insufficient_balance(context):
    w3, _, _ = context
    w3.eth.get_balance.return_value = 0

    result = evaluate(context)

    assert result["eligible"] is False
    assert result["checks"]["balance_sufficient"] is False
    assert "Insufficient Relief balance" in result["reasons"]


def test_balance_equal_to_payout(context):
    w3, _, _ = context
    w3.eth.get_balance.return_value = PAYOUT

    result = evaluate(context)

    assert result["eligible"] is True


def test_already_paid(context):
    _, relief, _ = context
    relief.functions.paidEvents().call.return_value = True

    result = evaluate(context)

    assert result["eligible"] is False
    assert result["already_paid"] is True
    assert result["checks"]["not_already_paid"] is False
    assert "Earthquake already paid" in result["reasons"]


@pytest.mark.parametrize(
    "recipient",
    [
        "invalid",
        "0x" + "0" * 40,
        ADMIN,
        "0x" + "9" * 40,
    ],
)
def test_invalid_recipient(context, recipient):
    result = evaluate(context, recipient)

    assert result["eligible"] is False
    assert result["checks"]["recipient_valid"] is False
    assert "Invalid local test recipient" in result["reasons"]


def test_administrator_unavailable(context):
    w3, _, _ = context
    w3.eth.accounts = [RECIPIENT]

    result = evaluate(context)

    assert result["eligible"] is False
    assert result["checks"]["administrator_available"] is False
    assert "Administrator unavailable" in result["reasons"]


def test_stale_deployment(tmp_path):
    w3 = MagicMock()
    w3.provider.endpoint_uri = LOCAL_RPC
    w3.is_connected.return_value = True
    w3.eth.chain_id = 31337
    w3.eth.block_number = 0

    genesis = bytes.fromhex("ab" * 32)
    w3.eth.get_block.return_value.hash = genesis

    deployment = {
        "chain_id": 31337,
        "rpc": LOCAL_RPC,
        "genesis_hash": genesis.hex(),
        "snapshot_block_number": 4,
        "snapshot_block_hash": "cd" * 32,
    }

    path = tmp_path / "local_relief_deployment.json"
    path.write_text(json.dumps(deployment), encoding="utf-8")

    with pytest.raises(
        ReliefRejected,
        match="Blockchain has been reset",
    ):
        validate_relief_deployment(w3, path)
@pytest.fixture
def dry_run_context(context):
    """Prepare simulated dependencies for a Relief dry run."""

    w3, relief, event = context

    eligibility = evaluate(context)
    w3.eth.get_balance.reset_mock()

    disbursement = relief.functions.disburse.return_value

    disbursement.call.return_value = []
    disbursement.estimate_gas.return_value = 72000

    w3.eth.gas_price = 10**9
    w3.eth.get_balance.return_value = BALANCE
    w3.from_wei.side_effect = Web3.from_wei

    return w3, relief, eligibility, disbursement


def simulate_payment(dry_run_context):
    """Execute a dry run using mocked dependencies."""

    w3, relief, eligibility, _ = dry_run_context

    with patch(
        "oracle_service.relief_bridge.check_eligibility",
        return_value=eligibility,
    ), patch(
        "oracle_service.relief_bridge.validate_relief_deployment",
        return_value=relief,
    ):
        return dry_run_disbursement(
            w3,
            "test_package.json",
            "test_approval.json",
            "test_public.pem",
            RECIPIENT,
        )


def test_dry_run_success(dry_run_context):
    _, relief, eligibility, disbursement = dry_run_context

    result = simulate_payment(dry_run_context)

    assert result["dry_run_success"] is True
    assert result["transaction_sent"] is False
    assert result["estimated_gas"] == 72000
    assert result["gas_price_wei"] == 10**9
    assert result["estimated_fee_wei"] == 72000 * 10**9
    assert result["chain_id"] == 31337

    relief.functions.disburse.assert_called_once_with(
        eligibility["event_id"],
        RECIPIENT,
    )

    disbursement.call.assert_called_once_with(
        {"from": ADMIN, "value": 0}
    )

    disbursement.estimate_gas.assert_called_once_with(
        {"from": ADMIN, "value": 0}
    )


def test_dry_run_ineligible_event(dry_run_context):
    _, _, eligibility, disbursement = dry_run_context

    eligibility["eligible"] = False
    eligibility["reasons"] = ["Magnitude below trigger"]

    with pytest.raises(
        ReliefRejected,
        match="Payment not eligible",
    ):
        simulate_payment(dry_run_context)

    disbursement.call.assert_not_called()
    disbursement.estimate_gas.assert_not_called()
    disbursement.transact.assert_not_called()


def test_dry_run_contract_revert(dry_run_context):
    _, _, _, disbursement = dry_run_context

    disbursement.call.side_effect = RuntimeError(
        "execution reverted: AlreadyPaid"
    )

    with pytest.raises(
        ReliefRejected,
        match="Disbursement simulation failed",
    ):
        simulate_payment(dry_run_context)

    disbursement.estimate_gas.assert_not_called()
    disbursement.transact.assert_not_called()


def test_dry_run_insufficient_admin_balance(dry_run_context):
    w3, _, _, disbursement = dry_run_context

    w3.eth.get_balance.return_value = 0

    with pytest.raises(
        ReliefRejected,
        match="Administrator has insufficient ETH for gas",
    ):
        simulate_payment(dry_run_context)

    w3.eth.get_balance.assert_called_once_with(ADMIN)
    disbursement.transact.assert_not_called()


def test_dry_run_never_sends_transaction(dry_run_context):
    w3, _, _, disbursement = dry_run_context

    result = simulate_payment(dry_run_context)

    assert result["transaction_sent"] is False

    disbursement.call.assert_called_once()
    disbursement.estimate_gas.assert_called_once()

    disbursement.transact.assert_not_called()
    w3.eth.send_transaction.assert_not_called()
    w3.eth.send_raw_transaction.assert_not_called()