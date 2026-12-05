"""Tests for independent Relief administrator authentication."""

import hashlib

import pytest

from oracle_service.relief_auth import verify_admin_password


# Test credentials only. Never use real passwords here.
ADMIN_PASSWORD = "TestReliefAdmin2026!"
REVIEWER_PASSWORD = "TestHumanReviewer2026!"
ROUNDS = 600_000


def make_password_hash(password: str) -> str:
    """Generate a deterministic password hash for testing."""

    salt = bytes.fromhex("ab" * 24)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        ROUNDS,
    )

    return (
        f"pbkdf2_sha256${ROUNDS}"
        f"${salt.hex()}${digest.hex()}"
    )


@pytest.fixture(scope="module")
def admin_hash():
    return make_password_hash(ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def reviewer_hash():
    return make_password_hash(REVIEWER_PASSWORD)


def test_correct_admin_password(admin_hash):
    assert verify_admin_password(
        ADMIN_PASSWORD,
        admin_hash,
    ) is True


def test_wrong_admin_password(admin_hash):
    assert verify_admin_password(
        "WrongPassword123!",
        admin_hash,
    ) is False


def test_empty_password(admin_hash):
    assert verify_admin_password(
        "",
        admin_hash,
    ) is False


def test_empty_hash():
    assert verify_admin_password(
        ADMIN_PASSWORD,
        "",
    ) is False


def test_malformed_hash():
    assert verify_admin_password(
        ADMIN_PASSWORD,
        "invalid_hash",
    ) is False


def test_unsupported_algorithm(admin_hash):
    invalid_hash = admin_hash.replace(
        "pbkdf2_sha256",
        "sha256",
        1,
    )

    assert verify_admin_password(
        ADMIN_PASSWORD,
        invalid_hash,
    ) is False


@pytest.mark.parametrize(
    "rounds",
    ["199999", "2000001", "0", "-1", "invalid"],
)
def test_invalid_iteration_count(admin_hash, rounds):
    parts = admin_hash.split("$")
    parts[1] = rounds

    invalid_hash = "$".join(parts)

    assert verify_admin_password(
        ADMIN_PASSWORD,
        invalid_hash,
    ) is False


def test_salt_too_short(admin_hash):
    parts = admin_hash.split("$")
    parts[2] = "ab" * 8

    assert verify_admin_password(
        ADMIN_PASSWORD,
        "$".join(parts),
    ) is False


def test_invalid_digest_length(admin_hash):
    parts = admin_hash.split("$")
    parts[3] = "ab" * 16

    assert verify_admin_password(
        ADMIN_PASSWORD,
        "$".join(parts),
    ) is False


def test_invalid_hexadecimal_salt(admin_hash):
    parts = admin_hash.split("$")
    parts[2] = "zz" * 24

    assert verify_admin_password(
        ADMIN_PASSWORD,
        "$".join(parts),
    ) is False


def test_invalid_hexadecimal_digest(admin_hash):
    parts = admin_hash.split("$")
    parts[3] = "zz" * 32

    assert verify_admin_password(
        ADMIN_PASSWORD,
        "$".join(parts),
    ) is False


def test_non_string_password(admin_hash):
    assert verify_admin_password(
        None,
        admin_hash,
    ) is False


def test_non_string_hash():
    assert verify_admin_password(
        ADMIN_PASSWORD,
        None,
    ) is False


def test_reviewer_cannot_authenticate_as_admin(admin_hash):
    assert verify_admin_password(
        REVIEWER_PASSWORD,
        admin_hash,
    ) is False


def test_admin_and_reviewer_credentials_are_distinct(
    admin_hash,
    reviewer_hash,
):
    assert admin_hash != reviewer_hash

    assert verify_admin_password(
        ADMIN_PASSWORD,
        admin_hash,
    ) is True

    assert verify_admin_password(
        REVIEWER_PASSWORD,
        reviewer_hash,
    ) is True

    assert verify_admin_password(
        ADMIN_PASSWORD,
        reviewer_hash,
    ) is False

    assert verify_admin_password(
        REVIEWER_PASSWORD,
        admin_hash,
    ) is False