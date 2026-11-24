"""Safe local Hardhat bridge for vetted LIVE earthquake oracle packages.

This demo only supports chain 31337 and locally unlocked Hardhat accounts.
It never uses synthetic data or submits without a pinned public-key approval.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any

from .approve import verify_approval
from .evidence import evidence_hash, load_package
from .validate import validate_oracle_package

EXPECTED_CHAIN_ID = 31337
MIN_MAGNITUDE = 1

class BridgeRejected(ValueError):
    pass


def verify_for_submission(package: dict, approval_record: dict, trusted_public_key: str | Path) -> dict:
    """Fail closed on all trust gates. Return a contract-compatible candidate."""
    if package.get('mode') != 'LIVE':
        raise BridgeRejected('Only LIVE NLP results can be submitted')
    ok, reason, candidate = validate_oracle_package(package)
    if not ok or candidate is None:
        raise BridgeRejected(f'Validation rejected: {reason}')
    if candidate.get('approved') is not False:
        raise BridgeRejected('Candidate must be unapproved before human sign-off')
    valid, reason = verify_approval(package, approval_record, trusted_public_key)
    if not valid:
        raise BridgeRejected(f'Approval rejected: {reason}')
    event_id = candidate.get('event_id')
    if not isinstance(event_id, str) or not (0 < len(event_id.encode('utf8')) <= 128):
        raise BridgeRejected('Invalid event ID')
    if event_id != package.get('usgs_reference', {}).get('event_id'):
        raise BridgeRejected('Candidate event identity mismatch')
    mag = candidate.get('value_scaled')
    conf = candidate.get('confidence_bps')
    pubs = candidate.get('publisher_count')
    if any(type(x) is not int for x in (mag, conf, pubs)):
        raise BridgeRejected('Invalid candidate integer fields')
    if not (MIN_MAGNITUDE <= mag <= 100 and 0 <= conf <= 10000 and 3 <= pubs <= 65535):
        raise BridgeRejected('Candidate exceeds Solidity input limits')
    if package.get('decision', {}).get('eligible_for_blockchain_submission') is True:
        # This flag is not an authorization and is deliberately ignored.
        pass
    return {
        'event_id': event_id,
        'magnitude_x10': mag,
        'confidence_bps': conf,
        'independent_publishers': pubs,
        'evidence_hash': evidence_hash(package),
    }


def find_artifact(root: str | Path) -> Path:
    root = Path(root)
    candidate = root / 'artifacts' / 'contracts' / 'EarthquakeOracle.sol' / 'EarthquakeOracle.json'
    if candidate.is_file():
        return candidate
    matches = [p for p in (root / 'artifacts').rglob('EarthquakeOracle.json')
               if p.parent.name == 'EarthquakeOracle.sol'] if (root / 'artifacts').exists() else []
    if len(matches) != 1:
        raise FileNotFoundError('EarthquakeOracle artifact missing or ambiguous. Run npx hardhat compile.')
    return matches[0]


def get_contract(w3: Any, address: str, artifact_path: str | Path) -> Any:
    if not w3.is_connected():
        raise BridgeRejected('Hardhat RPC is not reachable')
    if w3.eth.chain_id != EXPECTED_CHAIN_ID:
        raise BridgeRejected(f'Wrong chain: {w3.eth.chain_id}. Expected local {EXPECTED_CHAIN_ID}')
    if not w3.is_address(address):
        raise BridgeRejected('Invalid contract address')
    checksum = w3.to_checksum_address(address)
    if not w3.eth.get_code(checksum):
        raise BridgeRejected('No deployed contract bytecode at this address')
    artifact = json.loads(Path(artifact_path).read_text(encoding='utf8'))
    abi = artifact.get('abi')
    if not isinstance(abi, list):
        raise BridgeRejected('Contract artifact contains no ABI')
    contract = w3.eth.contract(address=checksum, abi=abi)
    # Explicitly verify expected interface before interacting.
    contract.functions.operator()
    contract.functions.getEvent('probe')
    contract.functions.submitEarthquake('probe', 68, 9000, 3, bytes.fromhex('11'*32))
    return contract


def check_onchain(w3: Any, contract: Any, candidate: dict) -> dict:
    operator = w3.to_checksum_address(contract.functions.operator().call())
    chain_conf = int(contract.functions.minimumConfidenceBps().call())
    chain_pubs = int(contract.functions.minimumPublishers().call())
    if candidate['confidence_bps'] < chain_conf or candidate['independent_publishers'] < chain_pubs:
        raise BridgeRejected('Candidate below deployed contract thresholds')
    record = contract.functions.getEvent(candidate['event_id']).call()
    if bool(record[5]):
        raise BridgeRejected('Event already recorded on chain')
    return {'operator': operator, 'min_confidence_bps': chain_conf, 'min_publishers': chain_pubs}


def send_local_transaction(w3: Any, contract: Any, candidate: dict, confirmation: bool = False) -> dict:
    if not confirmation:
        raise BridgeRejected('Explicit --confirm-send required to submit')
    gate = check_onchain(w3, contract, candidate)
    operator = gate['operator']
    available = [w3.to_checksum_address(a) for a in w3.eth.accounts]
    if operator not in available:
        raise BridgeRejected('Contract operator is not an unlocked account on this Hardhat node')
    fn = contract.functions.submitEarthquake(
        candidate['event_id'], candidate['magnitude_x10'], candidate['confidence_bps'],
        candidate['independent_publishers'], bytes.fromhex(candidate['evidence_hash'][2:])
    )
    # estimate_gas also checks contract restrictions before broadcasting
    gas = fn.estimate_gas({'from': operator})
    tx_hash = fn.transact({'from': operator, 'gas': int(gas * 1.25) + 10000})
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    if receipt.status != 1:
        raise BridgeRejected(f'Transaction reverted: {tx_hash.hex()}')
    stored = contract.functions.getEvent(candidate['event_id']).call()
    if (not bool(stored[5]) or int(stored[0]) != candidate['magnitude_x10'] or
        int(stored[1]) != candidate['confidence_bps'] or int(stored[2]) != candidate['independent_publishers'] or
        bytes(stored[3]) != bytes.fromhex(candidate['evidence_hash'][2:])):
        raise BridgeRejected('On-chain record does not match approved candidate')
    return {'status': 'CONFIRMED', 'transaction_hash': tx_hash.hex(),
            'block_number': receipt.blockNumber, 'event_id': candidate['event_id'],
            'evidence_hash': candidate['evidence_hash']}


def main() -> None:
    parser = argparse.ArgumentParser(description='Local Hardhat Oracle bridge. Fail-closed; no synthetic submissions.')
    parser.add_argument('--package', required=True)
    parser.add_argument('--approval', required=True)
    parser.add_argument('--trusted-public-key', required=True)
    parser.add_argument('--contract', required=True)
    parser.add_argument('--blockchain-dir', default='blockchain')
    parser.add_argument('--rpc', default='http://127.0.0.1:8545')
    parser.add_argument('--confirm-send', action='store_true', help='Explicitly authorize local submission')
    args = parser.parse_args()
    # Offline trust checks FIRST: invalid real events must never broadcast.
    package = load_package(args.package)
    record = json.loads(Path(args.approval).read_text(encoding='utf8'))
    candidate = verify_for_submission(package, record, args.trusted_public_key)
    print('Approved package:', json.dumps(candidate, indent=2))
    from web3 import Web3
    w3 = Web3(Web3.HTTPProvider(args.rpc, request_kwargs={'timeout': 20}))
    contract = get_contract(w3, args.contract, find_artifact(args.blockchain_dir))
    gate = check_onchain(w3, contract, candidate)
    print('Contract policy:', json.dumps(gate, indent=2))
    if not args.confirm_send:
        print('DRY RUN: approval and on-chain checks passed. No transaction sent.')
        return
    result = send_local_transaction(w3, contract, candidate, confirmation=True)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (BridgeRejected, FileNotFoundError, ValueError) as exc:
        raise SystemExit(f'BRIDGE BLOCKED: {exc}')
