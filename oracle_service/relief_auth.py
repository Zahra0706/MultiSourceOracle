"""Independent administrator authentication for local Relief payments."""

from __future__ import annotations

import hashlib
import hmac
import tomllib
from pathlib import Path


def verify_admin_password(
    password: str,
    encoded_hash: str,
) -> bool:
    """Verify a PBKDF2-SHA256 administrator password."""

    if not isinstance(password, str):
        return False

    if not isinstance(encoded_hash, str):
        return False

    if not password or not encoded_hash:
        return False

    try:
        algorithm, rounds, salt_hex, digest_hex = (
            encoded_hash.split("$")
        )

        if algorithm != "pbkdf2_sha256":
            return False

        rounds_n = int(rounds)

        if not 200_000 <= rounds_n <= 2_000_000:
            return False

        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)

        if len(salt) < 16 or len(expected) != 32:
            return False

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            rounds_n,
        )

        return hmac.compare_digest(actual, expected)

    except (ValueError, TypeError, UnicodeError):
        return False

def authenticate_relief_admin(password: str) -> bool:
    """Authenticate against the trusted local administrator configuration."""

    project_root = Path(__file__).resolve().parents[1]

    config_path = (
        project_root / ".streamlit" / "secrets.toml"
    )

    try:
        with config_path.open("rb") as stream:
            config = tomllib.load(stream)

        admin_config = config["relief_admin"]

        return verify_admin_password(
            password,
            admin_config["password_hash"],
        )

    except (OSError, ValueError, KeyError, TypeError):
        return False
