"""Human approval with Ed25519 signatures (OFF-CHAIN governance only).

The future EVM contract must separately restrict who can submit transactions.
An approval does not authorize a low-confidence / insufficient-evidence event.
"""
from __future__ import annotations
import base64
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .evidence import canonical_json, evidence_hash
from .validate import validate_oracle_package

APPROVAL_VERSION = "mso-human-approval-v1"


def generate_keypair(private_path: str | Path, public_path: str | Path) -> None:
    private_path, public_path = Path(private_path), Path(public_path)
    if private_path.exists() or public_path.exists():
        raise FileExistsError("Refusing to overwrite existing signing keys")
    private_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    private_bytes = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    private_path.write_bytes(private_bytes)
    try:
        private_path.chmod(0o600)  # Windows ACLs need separate OS configuration
    except OSError:
        pass
    public_path.write_bytes(key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))


def _load_private(path: str | Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Expected Ed25519 private key")
    return key


def _load_public(path: str | Path) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(Path(path).read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Expected Ed25519 public key")
    return key


def _eligible(package: dict) -> dict:
    if package.get("mode") != "LIVE":
        raise ValueError("Only verified LIVE pipeline packages may be approved")
    valid, reason, candidate = validate_oracle_package(package)
    if not valid or candidate is None:
        raise ValueError(f"Oracle candidate rejected: {reason}")
    if candidate.get("approved") is not False:
        raise ValueError("Expected unapproved candidate")
    return candidate


def sign_approval(package: dict, private_key_path: str | Path, approver_label: str) -> dict:
    if not approver_label.strip():
        raise ValueError("Approver label is required")
    candidate = _eligible(package)
    event_id = package["usgs_reference"]["event_id"]
    payload: dict[str, Any] = {
        "version": APPROVAL_VERSION,
        "event_id": event_id,
        "package_hash": evidence_hash(package),
        "candidate": candidate,
        "decision": "APPROVED_FOR_LOCAL_ORACLE_REVIEW",
        "approver_label": approver_label.strip(),
        "signed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    signature = _load_private(private_key_path).sign(canonical_json(payload))
    return {"payload": payload, "signature_b64": base64.b64encode(signature).decode("ascii"), "signature_scheme": "Ed25519"}


def verify_approval(package: dict, record: dict, trusted_public_key_path: str | Path) -> tuple[bool, str]:
    try:
        candidate = _eligible(package)  # Do not accept a formerly approved but now insufficient event
        payload = record["payload"]
        if record.get("signature_scheme") != "Ed25519":
            return False, "Unexpected signature scheme"
        if payload["version"] != APPROVAL_VERSION or payload["decision"] != "APPROVED_FOR_LOCAL_ORACLE_REVIEW":
            return False, "Invalid approval version/decision"
        if payload["event_id"] != package["usgs_reference"]["event_id"]:
            return False, "Event identity mismatch"
        if payload["package_hash"] != evidence_hash(package):
            return False, "Package changed since approval"
        if payload["candidate"] != candidate:
            return False, "Candidate data changed"
        signature = base64.b64decode(record["signature_b64"], validate=True)
        _load_public(trusted_public_key_path).verify(signature, canonical_json(payload))
        return True, "Signature valid and package unchanged"
    except InvalidSignature:
        return False, "Invalid approver signature"
    except (ValueError, TypeError, KeyError, OSError, AttributeError) as exc:
        return False, str(exc)
