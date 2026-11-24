"""Phase-2 regression tests; run from project root with python -m pytest tests/ -v."""
from copy import deepcopy
import pytest

from oracle_service.evidence import canonical_json, evidence_hash, keccak256
from oracle_service.approve import generate_keypair, sign_approval, verify_approval


def valid_fixture():
    return {"mode": "LIVE", "usgs_reference": {"event_id": "unit-test-event"},
            "field_consensus": {"magnitude": {"value": 6.8, "confidence": .95,
                            "publisher_count": 4, "status": "CONSENSUS_READY"}},
            "decision": {"analysis_status": "CONSENSUS_READY", "eligible_for_blockchain_proposal": True},
            "observations": [{"quote": "Magnitude 6.8 for event unit-test-event", "publisher": "test-a.org"}]}


def test_keccak_vectors():
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert keccak256(b"abc").hex() == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"


def test_hash_is_stable_under_key_reordering():
    a = {"b": 2, "a": [1, 2]}
    b = {"a": [1, 2], "b": 2}
    assert evidence_hash(a) == evidence_hash(b)


def test_hash_changes_when_evidence_changes():
    a = valid_fixture()
    b = deepcopy(a)
    b["observations"][0]["quote"] = "Different quotation"
    assert evidence_hash(a) != evidence_hash(b)


def test_hash_rejects_nan():
    with pytest.raises(ValueError):
        canonical_json({"nan": float("nan")})


def test_signed_approval_verifies_and_cannot_be_reused(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    generate_keypair(private, public)
    package = valid_fixture()
    record = sign_approval(package, private, "Academic reviewer")
    assert verify_approval(package, record, public)[0]

    tampered = deepcopy(package)
    tampered["observations"][0]["quote"] = "Tampered quote"
    assert not verify_approval(tampered, record, public)[0]

    another_event = deepcopy(package)
    another_event["usgs_reference"]["event_id"] = "other-event"
    assert not verify_approval(another_event, record, public)[0]

    another_record = deepcopy(record)
    another_record["payload"]["approver_label"] = "Changed"
    assert not verify_approval(package, another_record, public)[0]


def test_sign_rejects_not_ready(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    generate_keypair(private, public)
    package = valid_fixture()
    package["field_consensus"]["magnitude"]["status"] = "REVIEW_REQUIRED"
    with pytest.raises(ValueError):
        sign_approval(package, private, "Reviewer")


def test_sign_rejects_synthetic(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    generate_keypair(private, public)
    package = valid_fixture()
    package["mode"] = "SIMULATION"
    with pytest.raises(ValueError):
        sign_approval(package, private, "Reviewer")


def test_refuse_key_overwrite(tmp_path):
    private = tmp_path / "private.pem"
    public = tmp_path / "public.pem"
    generate_keypair(private, public)
    with pytest.raises(FileExistsError):
        generate_keypair(private, public)
