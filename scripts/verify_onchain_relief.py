"""Read-only verification of a local Hardhat relief payment."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from oracle_service.relief_bridge import (
    connect_local_hardhat, validate_relief_deployment,
    verify_oracle_record, ReliefRejected,
)


def verify_payment(w3, package_path, approval_path, trusted_public_key,
                   transaction_hash, recipient,
                   deployment_path="outputs/local_relief_deployment.json",
                   blockchain_dir="blockchain") -> dict:
    relief = validate_relief_deployment(w3, deployment_path, blockchain_dir)
    oracle = relief.functions.earthquakeOracle().call()
    admin = relief.functions.administrator().call()
    payout = relief.functions.payoutWei().call()
    threshold = relief.functions.triggerMagnitudeX10().call()
    metadata = json.loads((Path(deployment_path).parent /
                           "local_oracle_deployment.json").read_text(encoding="utf-8"))
    if metadata.get("chain_id") != 31337 or metadata.get("oracle_address", "").lower() != oracle.lower():
        raise ReliefRejected("Unexpected Oracle deployment")
    event = verify_oracle_record(w3, oracle, package_path, approval_path,
                                 trusted_public_key, blockchain_dir)
    if event.get("verified") is not True or event["magnitude_x10"] < threshold:
        raise ReliefRejected("Oracle record or magnitude verification failed")
    if not w3.is_address(recipient) or int(recipient, 16) == 0:
        raise ReliefRejected("Invalid expected recipient")
    recipient = w3.to_checksum_address(recipient)
    receipt = w3.eth.get_transaction_receipt(transaction_hash)
    tx = w3.eth.get_transaction(transaction_hash)
    if receipt["status"] != 1:
        raise ReliefRejected("Payment transaction failed")
    if not receipt["to"] or receipt["to"].lower() != relief.address.lower():
        raise ReliefRejected("Unexpected transaction destination")
    if tx["from"].lower() != admin.lower() or not tx["to"] or tx["to"].lower() != relief.address.lower() or tx["value"] != 0:
        raise ReliefRejected("Unexpected transaction sender, destination or value")
    block = receipt["blockNumber"]
    if w3.eth.get_block(block).hash != receipt["blockHash"]:
        raise ReliefRejected("Receipt block is not canonical")
    function, args = relief.decode_function_input(tx["input"])
    if function.fn_name != "disburse" or args["eventId"] != event["event_id"] or args["recipient"].lower() != recipient.lower():
        raise ReliefRejected("Transaction arguments do not match expected payment")
    logs = relief.events.ReliefPaid().process_receipt(receipt)
    if len(logs) != 1:
        raise ReliefRejected("Expected exactly one ReliefPaid event")
    log = logs[0]
    args = log["args"]
    if (log["address"].lower() != relief.address.lower()
            or args["eventId"] != event["event_id"]
            or args["recipient"].lower() != recipient.lower()
            or args["amount"] != payout):
        raise ReliefRejected("ReliefPaid event mismatch")
    if not relief.functions.paidEvents(w3.keccak(text=event["event_id"])).call():
        raise ReliefRejected("Event is not marked paid")
    fee = int(receipt["gasUsed"]) * int(receipt["effectiveGasPrice"])
    return {"verified": True, "chain_id": w3.eth.chain_id,
            "event_id": event["event_id"], "evidence_hash": event["evidence_hash"],
            "oracle_address": oracle, "relief_address": relief.address,
            "administrator": admin, "recipient": recipient,
            "transaction_hash": w3.to_hex(receipt["transactionHash"]),
            "block_number": block, "receipt_status": 1,
            "payout_wei": payout, "payout_eth": str(w3.from_wei(payout, "ether")),
            "relief_paid_event_verified": True, "paid_events": True,
            "gas_used": int(receipt["gasUsed"]), "transaction_fee_wei": fee,
            "contract_balance_wei": w3.eth.get_balance(relief.address)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "approval", "trusted-public-key", "transaction-hash", "recipient"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--deployment", default="outputs/local_relief_deployment.json")
    parser.add_argument("--blockchain-dir", default="blockchain")
    args = parser.parse_args()
    result = verify_payment(connect_local_hardhat(), args.package, args.approval,
                            args.trusted_public_key, args.transaction_hash, args.recipient,
                            args.deployment, args.blockchain_dir)
    print(json.dumps(result, indent=2))
    print("INDEPENDENT RELIEF VERIFICATION SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("VERIFICATION FAILED: " + str(exc)) from exc
