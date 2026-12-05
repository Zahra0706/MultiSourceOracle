"""Secure local Hardhat bridge for disaster relief payments.

Only local test ETH on chain 31337 is supported.
"""

from __future__ import annotations
from pathlib import Path
from threading import Lock
from .relief_auth import authenticate_relief_admin


from typing import Any
import json
import hashlib
import hmac
import secrets
import time

from web3 import Web3

from .bridge import (
    BridgeRejected,
    EXPECTED_CHAIN_ID,
    find_artifact,
    get_contract,
    verify_for_submission,
)

from .evidence import load_package
from scripts.verify_onchain_oracle import compare_record

LOCAL_RPC = "http://127.0.0.1:8545"
PREVIEW_TTL_SECONDS = 300
PREVIEW_FIELDS = frozenset({
    "preview_id",
    "chain_id",
    "rpc",
    "genesis_hash",
    "snapshot_block_number",
    "snapshot_block_hash",
    "oracle_address",
    "relief_address",
    "administrator",
    "event_id",
    "evidence_hash",
    "magnitude_x10",
    "confidence_bps",
    "independent_publishers",
    "trigger_magnitude_x10",
    "recipient",
    "payout_wei",
    "estimated_gas",
    "estimated_fee_wei",
    "created_at",
    "expires_at",
})


class ReliefRejected(BridgeRejected):
    """Raised when a disaster relief safety check fails."""


def connect_local_hardhat(rpc: str = LOCAL_RPC) -> Any:
    """Connect exclusively to the local Hardhat blockchain."""

    if rpc != LOCAL_RPC:
        raise ReliefRejected(
            "Only the local Hardhat RPC endpoint is allowed"
        )

    w3 = Web3(
        Web3.HTTPProvider(
            rpc,
            request_kwargs={"timeout": 20}
        )
    )

    if not w3.is_connected():
        raise ReliefRejected("Hardhat RPC is not reachable")

    if w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise ReliefRejected(
            f"Wrong chain: {w3.eth.chain_id}. "
            f"Expected {EXPECTED_CHAIN_ID}"
        )

    return w3
def find_relief_artifact(
    root: str | Path = "blockchain"
) -> Path:
    """Locate the compiled Disaster Relief artifact."""

    root = Path(root)

    candidate = (
        root
        / "artifacts"
        / "contracts"
        / "ParametricDisasterRelief.sol"
        / "ParametricDisasterRelief.json"
    )

    if candidate.is_file():
        return candidate

    artifacts_dir = root / "artifacts"

    matches = [
        p
        for p in artifacts_dir.rglob(
            "ParametricDisasterRelief.json"
        )
        if p.parent.name == "ParametricDisasterRelief.sol"
    ]

    if len(matches) != 1:
        raise ReliefRejected(
            "Disaster Relief artifact missing or ambiguous. "
            "Run npx hardhat compile."
        )

    return matches[0]
def get_relief_contract(
    w3: Any,
    address: str,
    artifact_path: str | Path
) -> Any:
    """Load and validate a deployed Disaster Relief contract."""

    if not w3.is_connected():
        raise ReliefRejected("Hardhat RPC is not reachable")

    if w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise ReliefRejected("Wrong blockchain network")

    if not w3.is_address(address):
        raise ReliefRejected("Invalid Relief contract address")

    checksum = w3.to_checksum_address(address)

    if not w3.eth.get_code(checksum):
        raise ReliefRejected(
            "No deployed contract bytecode at this address"
        )

    artifact = json.loads(
        Path(artifact_path).read_text(encoding="utf-8")
    )

    abi = artifact.get("abi")

    if not isinstance(abi, list):
        raise ReliefRejected("Relief artifact contains no ABI")

    contract = w3.eth.contract(
        address=checksum,
        abi=abi
    )

    # Check the expected ABI interface.
    contract.functions.earthquakeOracle()
    contract.functions.administrator()
    contract.functions.triggerMagnitudeX10()
    contract.functions.payoutWei()
    contract.functions.paidEvents(bytes(32))
    contract.functions.disburse("probe", checksum)

    # Read the deployed contract configuration.
    oracle = contract.functions.earthquakeOracle().call()
    administrator = contract.functions.administrator().call()
    trigger = contract.functions.triggerMagnitudeX10().call()
    payout = contract.functions.payoutWei().call()

    zero_address = "0x" + "0" * 40

    if (
        oracle == zero_address
        or administrator == zero_address
        or not 1 <= trigger <= 100
        or payout <= 0
    ):
        raise ReliefRejected("Invalid Relief configuration")

    return contract
def verify_oracle_record(
    w3: Any,
    oracle_address: str,
    package_path: str | Path,
    approval_path: str | Path,
    trusted_public_key: str | Path,
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Verify an approved LIVE event against its Oracle record."""

    # 1. Load the original package and signed approval.
    package = load_package(package_path)

    approval = json.loads(
        Path(approval_path).read_text(encoding="utf-8")
    )

    # 2. Validate the package and the human approval.
    candidate = verify_for_submission(
        package,
        approval,
        trusted_public_key,
    )

    # 3. Connect to the deployed EarthquakeOracle.
    oracle = get_contract(
        w3,
        oracle_address,
        find_artifact(blockchain_dir),
    )

    # 4. Read the event stored on the blockchain.
    record = oracle.functions.getEvent(
        candidate["event_id"]
    ).call()

    # 5. Compare the approved data with the on-chain data.
    result = compare_record(record, candidate)

    result["oracle_address"] = oracle.address
    result["chain_id"] = w3.eth.chain_id

    return result
def validate_relief_deployment(
    w3: Any,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> Any:
    """Validate saved Relief deployment against the local chain."""

    # 1. Verify the local network.
    if getattr(w3.provider, "endpoint_uri", None) != LOCAL_RPC:
        raise ReliefRejected("Invalid RPC endpoint")

    if not w3.is_connected():
        raise ReliefRejected("Hardhat RPC is not reachable")

    if w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise ReliefRejected("Wrong blockchain network")

    # 2. Load saved deployment metadata.
    path = Path(deployment_path)

    if not path.is_file():
        raise ReliefRejected("Relief deployment file missing")

    data = json.loads(path.read_text(encoding="utf-8"))

    if (
        data["chain_id"] != EXPECTED_CHAIN_ID
        or data["rpc"] != LOCAL_RPC
    ):
        raise ReliefRejected("Invalid deployment network")

    # 3. Verify blockchain identity.
    genesis_hash = w3.eth.get_block(0).hash.hex()

    if genesis_hash != data["genesis_hash"]:
        raise ReliefRejected("Blockchain genesis has changed")

    snapshot_number = data["snapshot_block_number"]

    if w3.eth.block_number < snapshot_number:
        raise ReliefRejected("Blockchain has been reset")

    snapshot_hash = w3.eth.get_block(snapshot_number).hash.hex()

    if snapshot_hash != data["snapshot_block_hash"]:
        raise ReliefRejected("Deployment snapshot has changed")

    # 4. Load the deployed Relief contract.
    relief = get_relief_contract(
        w3,
        data["relief_address"],
        find_relief_artifact(blockchain_dir),
    )

    # 5. Read the current contract configuration.
    actual = {
        "oracle_address": (
            relief.functions.earthquakeOracle().call()
        ),
        "administrator": (
            relief.functions.administrator().call()
        ),
        "trigger_magnitude_x10": (
            relief.functions.triggerMagnitudeX10().call()
        ),
        "payout_wei": (
            relief.functions.payoutWei().call()
        ),
    }

    # 6. Compare saved and current configuration.
    for field, value in actual.items():
        if field in ("oracle_address", "administrator"):
            matches = value.lower() == data[field].lower()
        else:
            matches = value == data[field]

        if not matches:
            raise ReliefRejected(
                f"Deployment mismatch: {field}"
            )

    return relief
def check_eligibility(
    w3: Any,
    package_path: str | Path,
    approval_path: str | Path,
    trusted_public_key: str | Path,
    recipient: str,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Check payout eligibility without sending a transaction."""

    # 1. Validate the Relief deployment.
    relief = validate_relief_deployment(
        w3,
        deployment_path,
        blockchain_dir,
    )

    # 2. Read the actual Relief configuration.
    oracle_address = (
        relief.functions.earthquakeOracle().call()
    )

    administrator = (
        relief.functions.administrator().call()
    )

    trigger = (
        relief.functions.triggerMagnitudeX10().call()
    )

    payout = relief.functions.payoutWei().call()

    balance = w3.eth.get_balance(relief.address)

    # 3. Verify the approved earthquake.
    event = verify_oracle_record(
        w3,
        oracle_address,
        package_path,
        approval_path,
        trusted_public_key,
        blockchain_dir,
    )

    event_id = event["event_id"]
    magnitude = event["magnitude_x10"]

    # 4. Check whether the earthquake was already paid.
    event_key = w3.keccak(text=event_id)

    already_paid = (
        relief.functions.paidEvents(event_key).call()
    )

    # 5. Validate the recipient.
    recipient_valid = False
    recipient_address = None

    local_accounts = {
        account.lower()
        for account in w3.eth.accounts
    }

    if isinstance(recipient, str) and w3.is_address(recipient):
        recipient_address = w3.to_checksum_address(recipient)

        recipient_valid = (
            int(recipient_address, 16) != 0
            and recipient_address.lower() in local_accounts
            and recipient_address.lower() != administrator.lower()
        )

    # 6. Check administrator availability.
    administrator_available = (
        administrator.lower() in local_accounts
    )

    # 7. Evaluate eligibility conditions.
    checks = {
        "deployment_valid": True,
        "oracle_verified": event["verified"],
        "magnitude_sufficient": magnitude >= trigger,
        "not_already_paid": not already_paid,
        "balance_sufficient": balance >= payout,
        "recipient_valid": recipient_valid,
        "administrator_available": administrator_available,
    }

    # 8. Collect rejection reasons.
    messages = {
        "deployment_valid": "Invalid Relief deployment",
        "oracle_verified": "Oracle record verification failed",
        "magnitude_sufficient": "Magnitude below trigger",
        "not_already_paid": "Earthquake already paid",
        "balance_sufficient": "Insufficient Relief balance",
        "recipient_valid": "Invalid local test recipient",
        "administrator_available": "Administrator unavailable",
    }

    reasons = [
        messages[name]
        for name, passed in checks.items()
        if not passed
    ]

    # 9. Return the eligibility report.
    return {
        "eligible": all(checks.values()),
        "event_id": event_id,
        "magnitude_x10": magnitude,
        "trigger_magnitude_x10": trigger,
        "confidence_bps": event["confidence_bps"],
        "independent_publishers": event["independent_publishers"],
        "evidence_hash": event["evidence_hash"],
        "relief_address": relief.address,
        "oracle_address": oracle_address,
        "administrator": administrator,
        "recipient": recipient_address,
        "payout_wei": payout,
        "balance_wei": balance,
        "already_paid": already_paid,
        "checks": checks,
        "reasons": reasons,
    }
def dry_run_disbursement(
    w3: Any,
    package_path: str | Path,
    approval_path: str | Path,
    trusted_public_key: str | Path,
    recipient: str,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Simulate a local Relief payment without sending ETH."""

    # 1. Recheck all eligibility conditions.
    eligibility = check_eligibility(
        w3,
        package_path,
        approval_path,
        trusted_public_key,
        recipient,
        deployment_path,
        blockchain_dir,
    )

    if not eligibility["eligible"]:
        raise ReliefRejected(
            "Payment not eligible: "
            + "; ".join(eligibility["reasons"])
        )

    # 2. Validate the deployed Relief contract.
    relief = validate_relief_deployment(
        w3,
        deployment_path,
        blockchain_dir,
    )

    if relief.address != eligibility["relief_address"]:
        raise ReliefRejected("Relief deployment changed")

    event_id = eligibility["event_id"]
    recipient_address = eligibility["recipient"]
    administrator = eligibility["administrator"]

    # 3. Prepare the contract function.
    disbursement = relief.functions.disburse(
        event_id,
        recipient_address,
    )

    tx_params = {
        "from": administrator,
        "value": 0,
    }

    # 4. Simulate the Solidity execution.
    try:
        disbursement.call(tx_params)

        # 5. Estimate gas and transaction fees.
        estimated_gas = disbursement.estimate_gas(tx_params)
        gas_price = w3.eth.gas_price
        estimated_fee = estimated_gas * gas_price

    except Exception as exc:
        raise ReliefRejected(
            f"Disbursement simulation failed: {exc}"
        ) from exc

    # 6. Check the administrator's ability to pay gas.
    administrator_balance = w3.eth.get_balance(
        administrator
    )

    if administrator_balance < estimated_fee:
        raise ReliefRejected(
            "Administrator has insufficient ETH for gas"
        )

    # 7. Return the simulation report.
    return {
        **eligibility,
        "dry_run_success": True,
        "transaction_sent": False,
        "chain_id": w3.eth.chain_id,
        "estimated_gas": estimated_gas,
        "gas_price_wei": gas_price,
        "estimated_fee_wei": estimated_fee,
        "estimated_fee_eth": str(
            w3.from_wei(estimated_fee, "ether")
        ),
        "administrator_balance_wei": administrator_balance,
    }
def compute_preview_hash(payload: dict) -> str:
    """Compute a deterministic SHA-256 hash of a payment preview."""

    canonical_json = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        canonical_json.encode("utf-8")
    ).hexdigest()
def create_payment_preview(
    w3: Any,
    package_path: str | Path,
    approval_path: str | Path,
    trusted_public_key: str | Path,
    recipient: str,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Create a time-limited preview after a successful dry run."""
    if getattr(w3.provider, "endpoint_uri", None) != LOCAL_RPC:
        raise ReliefRejected("Invalid RPC endpoint")

    if not w3.is_connected() or w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise ReliefRejected("Invalid local Hardhat network")

    # 1. Capture the current blockchain identity.
    genesis_hash = w3.eth.get_block(0).hash.hex()

    snapshot = w3.eth.get_block("latest")

    # 2. Run a fresh payment simulation.
    simulation = dry_run_disbursement(
        w3,
        package_path,
        approval_path,
        trusted_public_key,
        recipient,
        deployment_path,
        blockchain_dir,
    )

    if not simulation["dry_run_success"]:
        raise ReliefRejected("Dry run was not successful")

    # 3. Reject a changed blockchain history.
    if w3.eth.get_block(0).hash.hex() != genesis_hash:
        raise ReliefRejected("Blockchain genesis changed")

    if (
        w3.eth.get_block(snapshot.number).hash.hex()
        != snapshot.hash.hex()
    ):
        raise ReliefRejected("Blockchain snapshot changed")

    # 4. Define the preview validity period.
    created_at = int(time.time())

    # 5. Bind the exact payment parameters.
    payload = {
        "preview_id": secrets.token_hex(16),
        "chain_id": simulation["chain_id"],
        "rpc": LOCAL_RPC,
        "genesis_hash": genesis_hash,
        "snapshot_block_number": snapshot.number,
        "snapshot_block_hash": snapshot.hash.hex(),
        "oracle_address": simulation["oracle_address"],
        "relief_address": simulation["relief_address"],
        "administrator": simulation["administrator"],
        "event_id": simulation["event_id"],
        "evidence_hash": simulation["evidence_hash"],
        "magnitude_x10": simulation["magnitude_x10"],
        "confidence_bps": simulation["confidence_bps"],
        "independent_publishers": (
            simulation["independent_publishers"]
        ),
        "trigger_magnitude_x10": (
            simulation["trigger_magnitude_x10"]
        ),
        "recipient": simulation["recipient"],
        "payout_wei": simulation["payout_wei"],
        "estimated_gas": simulation["estimated_gas"],
        "estimated_fee_wei": simulation["estimated_fee_wei"],
        "created_at": created_at,
        "expires_at": created_at + PREVIEW_TTL_SECONDS,
    }

    # 6. Compute the preview fingerprint.
    return {
        "payload": payload,
        "preview_hash": compute_preview_hash(payload),
    }
def validate_payment_preview(
    w3: Any,
    preview: dict,
    trusted_preview_hash: str,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Validate a payment preview without sending a transaction."""

    # 1. Validate the preview structure.
    if not isinstance(preview, dict):
        raise ReliefRejected("Invalid preview structure")

    if set(preview) != {"payload", "preview_hash"}:
        raise ReliefRejected("Invalid preview fields")

    payload = preview["payload"]
    supplied_hash = preview["preview_hash"]

    if not isinstance(payload, dict):
        raise ReliefRejected("Invalid preview payload")

    if set(payload) != PREVIEW_FIELDS:
        raise ReliefRejected(
            "Missing or unexpected preview payload fields"
        )

    # 2. Validate both hash formats.
    for digest in (supplied_hash, trusted_preview_hash):
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(
                char not in "0123456789abcdef"
                for char in digest
            )
        ):
            raise ReliefRejected("Invalid preview hash format")

    # 3. Recompute the preview fingerprint.
    try:
        calculated_hash = compute_preview_hash(payload)
    except (TypeError, ValueError) as exc:
        raise ReliefRejected(
            "Invalid preview payload encoding"
        ) from exc

    if not hmac.compare_digest(
        calculated_hash,
        supplied_hash,
    ):
        raise ReliefRejected("Preview integrity check failed")

    # 4. Compare against the trusted server-side reference.
    if not hmac.compare_digest(
        calculated_hash,
        trusted_preview_hash,
    ):
        raise ReliefRejected("Preview differs from trusted reference")

    # 5. Validate the expiration period.
    created_at = payload["created_at"]
    expires_at = payload["expires_at"]

    if (
        type(created_at) is not int
        or type(expires_at) is not int
    ):
        raise ReliefRejected("Invalid preview timestamps")

    if expires_at - created_at != PREVIEW_TTL_SECONDS:
        raise ReliefRejected("Invalid preview validity period")

    now = int(time.time())

    if created_at > now:
        raise ReliefRejected("Preview creation time is in the future")

    if now >= expires_at:
        raise ReliefRejected("Payment preview has expired")

    # 6. Validate the local blockchain network.
    if getattr(w3.provider, "endpoint_uri", None) != LOCAL_RPC:
        raise ReliefRejected("Invalid RPC endpoint")

    if not w3.is_connected():
        raise ReliefRejected("Hardhat RPC is not reachable")

    if (
        type(payload["chain_id"]) is not int
        or payload["chain_id"] != EXPECTED_CHAIN_ID
        or w3.eth.chain_id != EXPECTED_CHAIN_ID
        or payload["rpc"] != LOCAL_RPC
    ):
        raise ReliefRejected("Preview network mismatch")

    # 7. Validate the blockchain genesis.
    current_genesis = w3.eth.get_block(0).hash.hex()

    if current_genesis != payload["genesis_hash"]:
        raise ReliefRejected("Preview blockchain genesis changed")

    # 8. Validate the preview snapshot.
    snapshot_number = payload["snapshot_block_number"]

    if type(snapshot_number) is not int or snapshot_number < 0:
        raise ReliefRejected("Invalid preview snapshot number")

    if w3.eth.block_number < snapshot_number:
        raise ReliefRejected("Blockchain has been reset")

    current_snapshot_hash = (
        w3.eth.get_block(snapshot_number).hash.hex()
    )

    if current_snapshot_hash != payload["snapshot_block_hash"]:
        raise ReliefRejected("Preview blockchain snapshot changed")

    # 9. Validate the current Relief deployment.
    relief = validate_relief_deployment(
        w3,
        deployment_path,
        blockchain_dir,
    )

    current_configuration = {
        "relief_address": relief.address,
        "oracle_address": (
            relief.functions.earthquakeOracle().call()
        ),
        "administrator": (
            relief.functions.administrator().call()
        ),
        "trigger_magnitude_x10": (
            relief.functions.triggerMagnitudeX10().call()
        ),
        "payout_wei": relief.functions.payoutWei().call(),
    }

    # 10. Compare preview and current configuration.
    for field, current_value in current_configuration.items():
        preview_value = payload[field]

        if field in (
            "relief_address",
            "oracle_address",
            "administrator",
        ):
            matches = (
                isinstance(preview_value, str)
                and preview_value.lower() == current_value.lower()
            )
        else:
            matches = (
                type(preview_value) is int
                and preview_value == current_value
            )

        if not matches:
            raise ReliefRejected(
                f"Preview configuration changed: {field}"
            )

    # 11. Recheck expiration after blockchain reads.
    remaining_seconds = expires_at - int(time.time())

    if remaining_seconds <= 0:
        raise ReliefRejected("Payment preview has expired")

    # 12. Return the validation report.
    return {
        "preview_valid": True,
        "integrity_verified": True,
        "trusted_reference_verified": True,
        "blockchain_verified": True,
        "deployment_verified": True,
        "preview_id": payload["preview_id"],
        "preview_hash": calculated_hash,
        "remaining_seconds": remaining_seconds,
        "transaction_sent": False,
    }

# Serialize payment execution inside the local application.
_PAYMENT_LOCK = Lock()



def execute_relief_payment(
    w3: Any,
    preview: dict,
    trusted_preview_hash: str,
    package_path: str | Path,
    approval_path: str | Path,
    trusted_public_key: str | Path,
    administrator_password: str,
    confirmed_event_id: str,
    confirmation: bool,
    deployment_path: str | Path = (
        "outputs/local_relief_deployment.json"
    ),
    blockchain_dir: str | Path = "blockchain",
) -> dict:
    """Execute and verify one authorized local test ETH payment."""

    if confirmation is not True:
        raise ReliefRejected(
            "Explicit payment confirmation is required"
        )

    if not authenticate_relief_admin(administrator_password):
        raise ReliefRejected(
            "Administrator authentication failed"
        )

    with _PAYMENT_LOCK:

        # 0. Consume the registered server-side preview.
        registered = consume_payment_preview(
            preview["payload"]["preview_id"]
        )

        if registered != preview:
            raise ReliefRejected(
                "Payment preview differs from server reference"
            )

        preview = registered
        trusted_preview_hash = registered["preview_hash"]

        # 1. Validate the payment preview.
        validate_payment_preview(
            w3,
            preview,
            trusted_preview_hash,
            deployment_path,
            blockchain_dir,
        )

        payload = preview["payload"]

        event_id = payload["event_id"]
        recipient = payload["recipient"]

        if confirmed_event_id.strip() != event_id:
            raise ReliefRejected(
                "Event confirmation does not match the preview"
            )

        # 2. Re-run all eligibility and simulation checks.
        fresh = dry_run_disbursement(
            w3,
            package_path,
            approval_path,
            trusted_public_key,
            recipient,
            deployment_path,
            blockchain_dir,
        )

        # 3. Ensure payment parameters have not changed.
        fields = (
            "event_id",
            "evidence_hash",
            "magnitude_x10",
            "confidence_bps",
            "independent_publishers",
            "oracle_address",
            "relief_address",
            "administrator",
            "recipient",
            "trigger_magnitude_x10",
            "payout_wei",
        )

        for field in fields:
            if fresh[field] != payload[field]:
                raise ReliefRejected(
                    f"Payment parameters changed: {field}"
                )

        # 4. Validate the current Relief contract.
        relief = validate_relief_deployment(
            w3,
            deployment_path,
            blockchain_dir,
        )

        # Independently check the expected Oracle deployment.
        oracle_metadata_path = (
            Path(deployment_path).parent
            / "local_oracle_deployment.json"
        )

        oracle_metadata = json.loads(
            oracle_metadata_path.read_text(encoding="utf-8")
        )

        if (
            oracle_metadata.get("chain_id") != EXPECTED_CHAIN_ID
            or oracle_metadata.get("oracle_address", "").lower()
            != fresh["oracle_address"].lower()
        ):
            raise ReliefRejected(
                "Unexpected Oracle deployment"
            )

        administrator = w3.to_checksum_address(
            fresh["administrator"]
        )

        recipient = w3.to_checksum_address(recipient)

        payout_wei = fresh["payout_wei"]

        event_key = w3.keccak(text=event_id)

        # 5. Capture balances before the transaction.
        contract_balance_before = w3.eth.get_balance(
            relief.address
        )

        recipient_balance_before = w3.eth.get_balance(
            recipient
        )

        if relief.functions.paidEvents(event_key).call():
            raise ReliefRejected("Event already paid")

        # 6. Prepare the local transaction.
        function = relief.functions.disburse(
            event_id,
            recipient,
        )

        tx_parameters = {
            "from": administrator,
            "value": 0,
        }

        function.call(tx_parameters)

        estimated_gas = function.estimate_gas(
            tx_parameters
        )

        gas_limit = int(estimated_gas * 1.25) + 10000
        gas_price = w3.eth.gas_price

        if w3.eth.get_balance(administrator) < (
            gas_limit * gas_price
        ):
            raise ReliefRejected(
                "Insufficient administrator balance for gas"
            )

        # Final preview and network check before broadcasting.
        validate_payment_preview(
            w3,
            preview,
            trusted_preview_hash,
            deployment_path,
            blockchain_dir,
        )

        # 7. Broadcast exactly one local transaction.
        tx_hash = function.transact({
            **tx_parameters,
            "gas": gas_limit,
            "gasPrice": gas_price,
        })

        transaction_hash = w3.to_hex(tx_hash)

        # 8. Wait for the blockchain receipt.
        try:
            receipt = w3.eth.wait_for_transaction_receipt(
                tx_hash,
                timeout=120,
            )
        except Exception as exc:
            raise ReliefRejected(
                f"Transaction broadcast: {transaction_hash}. "
                "Receipt unavailable. Verify the blockchain "
                "before attempting another payment."
            ) from exc

        if receipt["status"] != 1:
            raise ReliefRejected(
                f"Payment transaction reverted: {transaction_hash}"
            )

        # 9. Verify the transaction destination.
        if (
            not receipt["to"]
            or receipt["to"].lower() != relief.address.lower()
        ):
            raise ReliefRejected(
                "Unexpected transaction destination"
            )

        # 10. Decode the ReliefPaid event.
        logs = relief.events.ReliefPaid().process_receipt(
            receipt
        )

        if len(logs) != 1:
            raise ReliefRejected(
                "Expected exactly one ReliefPaid event"
            )

        payment_log = logs[0]
        payment_event = payment_log["args"]

        if (
            payment_log["address"].lower()
            != relief.address.lower()
            or payment_event["eventId"] != event_id
            or payment_event["recipient"].lower()
            != recipient.lower()
            or payment_event["amount"] != payout_wei
        ):
            raise ReliefRejected(
                "ReliefPaid event does not match the payment"
            )

        # 11. Verify the contract payment state.
        paid = relief.functions.paidEvents(
            event_key
        ).call()

        if not paid:
            raise ReliefRejected(
                "Payment state verification failed"
            )

        # 12. Read balances after payment.
        contract_balance_after = w3.eth.get_balance(
            relief.address
        )

        recipient_balance_after = w3.eth.get_balance(
            recipient
        )

        gas_used = int(receipt["gasUsed"])
        effective_gas_price = int(
            receipt["effectiveGasPrice"]
        )

        fee_wei = gas_used * effective_gas_price

        # 13. Return the verified payment report.
        return {
            "transaction_sent": True,
            "verified": True,
            "chain_id": w3.eth.chain_id,
            "transaction_hash": transaction_hash,
            "block_number": receipt["blockNumber"],
            "receipt_status": receipt["status"],
            "event_id": event_id,
            "evidence_hash": fresh["evidence_hash"],
            "oracle_address": fresh["oracle_address"],
            "relief_address": relief.address,
            "administrator": administrator,
            "recipient": recipient,
            "payout_wei": payout_wei,
            "payout_eth": str(
                w3.from_wei(payout_wei, "ether")
            ),
            "relief_paid_event_verified": True,
            "paid_events": bool(paid),
            "gas_used": gas_used,
            "transaction_fee_wei": fee_wei,
            "transaction_fee_eth": str(
                w3.from_wei(fee_wei, "ether")
            ),
            "contract_balance_before_wei": (
                contract_balance_before
            ),
            "contract_balance_after_wei": (
                contract_balance_after
            ),
            "recipient_balance_before_wei": (
                recipient_balance_before
            ),
            "recipient_balance_after_wei": (
                recipient_balance_after
            ),
            "recipient_balance_increase_wei": (
                recipient_balance_after
                - recipient_balance_before
            ),
        }
_PREVIEW_LOCK = Lock()
_PENDING_PREVIEWS = {}
def register_payment_preview(preview: dict) -> str:
    """Register a payment preview in server-side memory."""

    payload = preview["payload"]
    preview_id = payload["preview_id"]
    preview_hash = preview["preview_hash"]

    if compute_preview_hash(payload) != preview_hash:
        raise ReliefRejected("Invalid payment preview")

    with _PREVIEW_LOCK:
        now = int(time.time())

        expired = [
            key
            for key, value in _PENDING_PREVIEWS.items()
            if value["payload"]["expires_at"] <= now
        ]

        for key in expired:
            _PENDING_PREVIEWS.pop(key, None)

        if payload["expires_at"] <= now:
            raise ReliefRejected("Payment preview expired")

        _PENDING_PREVIEWS[preview_id] = json.loads(
            json.dumps(preview)
        )

    return preview_id


def consume_payment_preview(preview_id: str) -> dict:
    """Retrieve and remove a registered preview atomically."""

    with _PREVIEW_LOCK:
        preview = _PENDING_PREVIEWS.pop(
            preview_id,
            None,
        )

    if preview is None:
        raise ReliefRejected(
            "Payment preview unavailable or already used"
        )

    if preview["payload"]["expires_at"] <= int(time.time()):
        raise ReliefRejected("Payment preview expired")

    return preview
