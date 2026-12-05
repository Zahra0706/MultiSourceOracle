"""Deploy ParametricDisasterRelief to the local Hardhat node and write outputs/local_relief_deployment.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from web3 import Web3

from oracle_service.relief_bridge import EXPECTED_CHAIN_ID, find_relief_artifact


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deploy ParametricDisasterRelief to local Hardhat chain 31337"
    )
    parser.add_argument("--rpc", default="http://127.0.0.1:8545")
    parser.add_argument("--blockchain-dir", default="blockchain")
    parser.add_argument("--oracle-deployment", default="outputs/local_oracle_deployment.json")
    parser.add_argument("--output", default="outputs/local_relief_deployment.json")
    parser.add_argument("--account-index", type=int, default=0)
    parser.add_argument("--trigger-magnitude-x10", type=int, default=65)
    parser.add_argument("--payout-eth", type=float, default=0.01)
    parser.add_argument("--fund-eth", type=float, default=1.0)
    args = parser.parse_args()

    oracle_path = Path(args.oracle_deployment)
    if not oracle_path.is_file():
        raise SystemExit(
            f"Missing Oracle deployment file: {oracle_path}. "
            "Run scripts/deploy_local_oracle.py first."
        )
    oracle_data = json.loads(oracle_path.read_text(encoding="utf-8"))
    oracle_address = oracle_data.get("oracle_address")
    if not oracle_address:
        raise SystemExit("oracle_address missing from local_oracle_deployment.json")

    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={"timeout": 20}))
    if not w3.is_connected() or w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise SystemExit("A local Hardhat node on chain ID 31337 is required.")

    accounts = w3.eth.accounts
    if args.account_index < 0 or args.account_index >= len(accounts):
        raise SystemExit("Invalid Hardhat account index.")

    administrator = w3.to_checksum_address(accounts[args.account_index])
    oracle_checksum = w3.to_checksum_address(oracle_address)
    if not w3.eth.get_code(oracle_checksum):
        raise SystemExit(f"No Oracle contract deployed at {oracle_checksum}.")

    artifact_path = find_relief_artifact(args.blockchain_dir)
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    abi, bytecode = artifact.get("abi"), artifact.get("bytecode")
    if not isinstance(abi, list) or not isinstance(bytecode, str) or not bytecode.startswith("0x"):
        raise SystemExit("Missing ParametricDisasterRelief ABI/bytecode. Run npx hardhat compile.")

    payout_wei = int(w3.to_wei(args.payout_eth, "ether"))
    factory = w3.eth.contract(abi=abi, bytecode=bytecode)
    fn = factory.constructor(oracle_checksum, args.trigger_magnitude_x10, payout_wei)
    estimated = fn.estimate_gas({"from": administrator})
    tx_hash = fn.transact({"from": administrator, "gas": int(estimated * 1.25) + 10000})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    if receipt.status != 1 or not receipt.contractAddress:
        raise SystemExit("ParametricDisasterRelief deployment failed.")

    relief_address = w3.to_checksum_address(receipt.contractAddress)

    # Fund the contract with local test ETH
    fund_wei = int(w3.to_wei(args.fund_eth, "ether"))
    if fund_wei > 0:
        fund_tx = w3.eth.send_transaction(
            {"from": administrator, "to": relief_address, "value": fund_wei}
        )
        fund_receipt = w3.eth.wait_for_transaction_receipt(fund_tx, timeout=120)
        if fund_receipt.status != 1:
            raise SystemExit("Funding transaction failed.")

    snapshot_block = w3.eth.block_number
    result = {
        "chain_id": EXPECTED_CHAIN_ID,
        "rpc": args.rpc,
        "genesis_hash": w3.eth.get_block(0).hash.hex(),
        "snapshot_block_number": snapshot_block,
        "snapshot_block_hash": w3.eth.get_block(snapshot_block).hash.hex(),
        "relief_address": relief_address,
        "oracle_address": oracle_checksum,
        "administrator": administrator,
        "trigger_magnitude_x10": args.trigger_magnitude_x10,
        "payout_wei": payout_wei,
        "deployment_tx": tx_hash.hex(),
        "funded_eth": args.fund_eth,
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print("LOCAL relief deployment file:", output)


if __name__ == "__main__":
    main()
