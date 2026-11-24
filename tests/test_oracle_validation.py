
from oracle_service.schema import (
    magnitude_to_scaled,
    confidence_to_bps,
)

from oracle_service.validate import validate_oracle_package


def make_package(publishers, confidence, status):
    return {
        "usgs_reference": {
            "event_id": "test-event"
        },
        "field_consensus": {
            "magnitude": {
                "value": 6.8,
                "confidence": confidence,
                "publisher_count": publishers,
                "status": status,
            }
        },
        "decision": {
            "analysis_status": status,
            "eligible_for_blockchain_proposal":
                status == "CONSENSUS_READY",
        }
    }


def test_magnitude_conversion():
    assert magnitude_to_scaled(6.8) == 68


def test_confidence_conversion():
    assert confidence_to_bps(0.775) == 7750


def test_reject_insufficient_publishers():
    package = make_package(
        publishers=1,
        confidence=0.95,
        status="CONSENSUS_READY",
    )
    valid, reason, candidate = validate_oracle_package(package)
    assert valid is False
    assert candidate is None


def test_reject_low_confidence():
    package = make_package(
        publishers=4,
        confidence=0.60,
        status="CONSENSUS_READY",
    )
    valid, reason, candidate = validate_oracle_package(package)
    assert valid is False
    assert candidate is None


def test_accept_valid_candidate_for_review():
    package = make_package(
        publishers=4,
        confidence=0.95,
        status="CONSENSUS_READY",
    )
    valid, reason, candidate = validate_oracle_package(package)
    assert valid is True
    assert candidate["value_scaled"] == 68
    assert candidate["confidence_bps"] == 9500
    assert candidate["approved"] is False


def test_reject_insufficient_status():
    package = make_package(
        publishers=1,
        confidence=0.66,
        status="INSUFFICIENT_INDEPENDENT_SOURCES",
    )
    valid, reason, candidate = validate_oracle_package(package)
    assert valid is False
    assert candidate is None
