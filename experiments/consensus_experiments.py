
"""Compare consensus methods on archived real earthquake analyses."""

from __future__ import annotations

import math

import pandas as pd

from pipeline.earthquake_pipeline import (
    aggregate_field,
    baseline_predictions,
)


METHOD_LABELS = {
    "single_source": "Single Source",
    "mean": "Mean",
    "median": "Median",
    "majority_binned": "Majority Binned",
    "proposed_robust": "Proposed Robust",
}


def compare_real_event(package: dict) -> dict:
    """Compare five methods using the same screened publisher votes."""

    if not isinstance(package, dict):
        raise ValueError("Invalid earthquake package.")

    if package.get("mode") != "LIVE":
        raise ValueError("A real LIVE earthquake analysis is required.")

    reference = package.get("usgs_reference") or {}
    event_id = reference.get("event_id")
    reference_magnitude = reference.get("magnitude")

    if not event_id:
        raise ValueError("Missing earthquake event ID.")

    if (
        isinstance(reference_magnitude, bool)
        or not isinstance(reference_magnitude, (int, float))
        or not math.isfinite(reference_magnitude)
    ):
        raise ValueError("Invalid USGS reference magnitude.")

    observations = package.get("observations")

    if not isinstance(observations, list) or not observations:
        raise ValueError("No observations available for comparison.")

    # Reuse the actual production consensus algorithm.
    robust = aggregate_field(observations, "magnitude")

    publisher_votes = robust.get("publisher_votes") or {}

    if not publisher_votes:
        raise ValueError("No eligible publisher votes available.")

    # Fixed alphabetical order, independent of the USGS magnitude.
    ordered_votes = sorted(publisher_votes.items())
    values = [float(value) for _, value in ordered_votes]

    if not all(math.isfinite(value) for value in values):
        raise ValueError("Invalid publisher magnitude.")

    # All methods receive the same votes before outlier removal.
    predictions = baseline_predictions(values)
    predictions["proposed_robust"] = robust.get("value")

    rows = []

    for method, prediction in predictions.items():
        error = (
            abs(float(prediction) - reference_magnitude)
            if prediction is not None
            else None
        )

        rows.append({
            "method": method,
            "label": METHOD_LABELS[method],
            "prediction": prediction,
            "reference_magnitude": reference_magnitude,
            "absolute_error": error,
            "prediction_available": prediction is not None,
            "confidence": (
                robust["confidence"]
                if method == "proposed_robust"
                else None
            ),
            "status": (
                robust["status"]
                if method == "proposed_robust"
                else "NO_CONFIDENCE_GATE"
            ),
        })

    comparison = pd.DataFrame(rows)

    accepted_publishers = robust.get("accepted_publishers", [])
    outlier_publishers = robust.get("outlier_publishers", [])

    publisher_details = pd.DataFrame([
        {
            "publisher": publisher,
            "magnitude": value,
            "status": (
                "OUTLIER"
                if publisher in outlier_publishers
                else "RETAINED"
            ),
        }
        for publisher, value in ordered_votes
    ])

    return {
        "event_id": event_id,
        "place": reference.get("place"),
        "time_utc": reference.get("time_utc"),
        "reference_magnitude": reference_magnitude,
        "single_source_publisher": ordered_votes[0][0],
        "publisher_count": len(publisher_votes),
        "accepted_publisher_count": len(accepted_publishers),
        "accepted_publishers": accepted_publishers,
        "outlier_publishers": outlier_publishers,
        "robust_magnitude": robust.get("value"),
        "robust_confidence": robust.get("confidence"),
        "robust_status": robust.get("status"),
        "score_components": robust.get("score_components", {}),
        "comparison": comparison,
        "publisher_details": publisher_details,
    }
