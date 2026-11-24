
from .schema import magnitude_to_scaled, confidence_to_bps


MIN_PUBLISHERS = 3
MIN_CONFIDENCE = 0.80


def validate_oracle_package(package):
    """Validate the magnitude consensus for Oracle review."""

    if not isinstance(package, dict):
        return False, "Invalid Oracle package", None

    reference = package.get("usgs_reference", {})
    consensus = package.get("field_consensus", {})
    decision = package.get("decision", {})

    event_id = reference.get("event_id")

    if not isinstance(event_id, str) or not event_id.strip():
        return False, "Missing USGS event ID", None

    magnitude = consensus.get("magnitude", {})

    if not isinstance(magnitude, dict):
        return False, "Missing magnitude consensus", None

    if magnitude.get("status") != "CONSENSUS_READY":
        return False, "Magnitude consensus is not ready", None

    publishers = magnitude.get("publisher_count", 0)

    if (
        not isinstance(publishers, int)
        or isinstance(publishers, bool)
        or publishers < MIN_PUBLISHERS
    ):
        return False, "Insufficient independent publishers", None

    confidence = magnitude.get("confidence", 0)

    try:
        confidence_bps = confidence_to_bps(confidence)
        magnitude_scaled = magnitude_to_scaled(magnitude.get("value"))
    except ValueError as exc:
        return False, str(exc), None

    if confidence_bps < confidence_to_bps(MIN_CONFIDENCE):
        return False, "Confidence below required threshold", None

    if decision.get("analysis_status") != "CONSENSUS_READY":
        return False, "Analysis is not ready", None

    if decision.get("eligible_for_blockchain_proposal") is not True:
        return False, "Pipeline has not authorized a proposal", None

    candidate = {
        "event_id": event_id,
        "field": "magnitude",
        "value_scaled": magnitude_scaled,
        "confidence_bps": confidence_bps,
        "publisher_count": publishers,
        "approved": False,
    }

    return True, "Eligible for human review", candidate
