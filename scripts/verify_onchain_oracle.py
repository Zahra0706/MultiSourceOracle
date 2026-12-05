"""Independently compare an approved LIVE package with its on-chain Oracle record."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from web3 import Web3
from oracle_service.bridge import BridgeRejected, find_artifact, get_contract, verify_for_submission
from oracle_service.evidence import load_package


def compare_record(record: tuple, candidate: dict) -> dict:
    if len(record) < 6 or not bool(record[5]):
        raise BridgeRejected("Event is NOT recorded on this contract")
    expected_hash = bytes.fromhex(candidate["evidence_hash"][2:])
    mismatches = []
    for key, actual, expected in [
        ("magnitude_x10", int(record[0]), candidate["magnitude_x10"]),
        ("confidence_bps", int(record[1]), candidate["confidence_bps"]),
        ("independent_publishers", int(record[2]), candidate["independent_publishers"]),
        ("evidence_hash", bytes(record[3]), expected_hash),
    ]:
        if actual != expected:
            mismatches.append(key)
    if mismatches:
        raise BridgeRejected("On-chain mismatch: " + ", ".join(mismatches))
    return {"event_id": candidate["event_id"], "magnitude_x10": int(record[0]),
            "confidence_bps": int(record[1]), "independent_publishers": int(record[2]),
            "evidence_hash": "0x" + bytes(record[3]).hex(),
            "recorded_at_unix": int(record[4]), "exists": True, "verified": True}


def main() -> None:
    p = argparse.ArgumentParser(description="Verify approved NLP data against an on-chain Oracle record")
    p.add_argument("--package", required=True)
    p.add_argument("--approval", required=True)
    p.add_argument("--trusted-public-key", required=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--blockchain-dir", default="blockchain")
    p.add_argument("--rpc", default="http://127.0.0.1:8545")
    p.add_argument("--transaction-hash", default="")
    args = p.parse_args()
    package = load_package(args.package)
    approval = json.loads(Path(args.approval).read_text(encoding="utf-8"))
    candidate = verify_for_submission(package, approval, args.trusted_public_key)
    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 20}))
    contract = get_contract(w3, args.contract, find_artifact(args.blockchain_dir))
    actual = contract.functions.getEvent(candidate["event_id"]).call()
    result = compare_record(actual, candidate)
    result["contract"] = contract.address
    result["chain_id"] = w3.eth.chain_id
    if args.transaction_hash:
        receipt = w3.eth.get_transaction_receipt(args.transaction_hash)
        if receipt.status != 1 or receipt.to is None or w3.to_checksum_address(receipt.to) != contract.address:
            raise BridgeRejected("Transaction receipt failed or targets a different contract")
        result["transaction_hash"] = args.transaction_hash
        result["transaction_block"] = receipt.blockNumber
    print(json.dumps(result, indent=2))
    print("ON-CHAIN VERIFICATION SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except (BridgeRejected, ValueError, FileNotFoundError) as exc:
        raise SystemExit("VERIFICATION FAILED: " + str(exc))
