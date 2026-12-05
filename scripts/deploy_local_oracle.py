"""Deploy the existing EarthquakeOracle artifact to an unlocked local Hardhat node.

This script is local-only. It never imports signing keys and never changes Solidity sources.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from web3 import Web3

EXPECTED_CHAIN_ID = 31337


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy the existing EarthquakeOracle to local Hardhat")
    parser.add_argument("--rpc", default="http://127.0.0.1:8545")
    parser.add_argument("--blockchain-dir", default="blockchain")
    parser.add_argument("--account-index", type=int, default=0)
    parser.add_argument("--minimum-confidence-bps", type=int, default=8000)
    parser.add_argument("--minimum-publishers", type=int, default=3)
    parser.add_argument("--output", default="outputs/local_oracle_deployment.json")
    args = parser.parse_args()
    if not (0 <= args.minimum_confidence_bps <= 10000 and 3 <= args.minimum_publishers <= 65535):
        parser.error("Invalid policy thresholds")
    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 20}))
    if not w3.is_connected() or w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise SystemExit("A local Hardhat node on chain ID 31337 is required")
    accounts = w3.eth.accounts
    if args.account_index < 0 or args.account_index >= len(accounts):
        raise SystemExit("Invalid Hardhat account index")
    operator = w3.to_checksum_address(accounts[args.account_index])
    from oracle_service.bridge import find_artifact
    path = find_artifact(args.blockchain_dir)
    artifact = json.loads(path.read_text(encoding="utf-8"))
    abi, bytecode = artifact.get("abi"), artifact.get("bytecode")
    if not isinstance(abi, list) or not isinstance(bytecode, str) or not bytecode.startswith("0x") or len(bytecode) < 4:
        raise SystemExit("Missing compiled contract ABI/bytecode. Compile the project with Hardhat.")
    constructor = next((x for x in abi if x.get("type") == "constructor"), None)
    signature = [x["type"] for x in constructor.get("inputs", [])] if constructor else []
    if signature != ["address", "uint16", "uint16"]:
        raise SystemExit("Wrong EarthquakeOracle contract version. Expected constructor(address,uint16,uint16).")
    factory = w3.eth.contract(abi=abi, bytecode=bytecode)
    fn = factory.constructor(operator, args.minimum_confidence_bps, args.minimum_publishers)
    estimated = fn.estimate_gas({"from": operator})
    tx_hash = fn.transact({"from": operator, "gas": int(estimated * 1.25) + 10000})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    if receipt.status != 1 or not receipt.contractAddress:
        raise SystemExit("Deployment failed")
    contract = w3.eth.contract(address=receipt.contractAddress, abi=abi)
    if (w3.to_checksum_address(contract.functions.operator().call()) != operator or
            int(contract.functions.minimumConfidenceBps().call()) != args.minimum_confidence_bps or
            int(contract.functions.minimumPublishers().call()) != args.minimum_publishers):
        raise SystemExit("Deployed contract configuration mismatch")
    result = {"chain_id": EXPECTED_CHAIN_ID, "rpc": args.rpc, "oracle_address": receipt.contractAddress,
              "operator": operator, "minimum_confidence_bps": args.minimum_confidence_bps,
              "minimum_publishers": args.minimum_publishers, "deployment_tx": tx_hash.hex(),
              "block_number": receipt.blockNumber}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print("LOCAL deployment file:", output)


if __name__ == "__main__":
    main()
