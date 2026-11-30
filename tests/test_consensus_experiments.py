
import pytest

from experiments.consensus_experiments import compare_real_event


def make_package(values, reference=6.7):
    return {
        "mode": "LIVE",
        "usgs_reference": {
            "event_id": "test_event",
            "magnitude": reference,
            "place": "Test location",
            "time_utc": "2026-01-01T12:00:00Z",
        },
        "observations": [
            {
                "eligible": True,
                "field": "magnitude",
                "publisher": f"publisher_{i}",
                "value": value,
                "independent_for_consensus": True,
            }
            for i, value in enumerate(values)
        ],
    }


def test_five_methods():
    result = compare_real_event(make_package([6.7, 6.7, 6.7]))

    assert set(result["comparison"]["method"]) == {
        "single_source",
        "mean",
        "median",
        "majority_binned",
        "proposed_robust",
    }


def test_single_source():
    result = compare_real_event(make_package([6.7]))

    assert result["robust_magnitude"] == pytest.approx(6.7)
    assert result["robust_confidence"] == pytest.approx(0.6625)
    assert result["accepted_publisher_count"] == 1
    assert result["robust_status"] == (
        "INSUFFICIENT_INDEPENDENT_SOURCES"
    )


def test_two_sources():
    result = compare_real_event(make_package([6.7, 6.7]))

    assert result["robust_confidence"] == pytest.approx(0.775)
    assert result["robust_status"] == (
        "INSUFFICIENT_INDEPENDENT_SOURCES"
    )


def test_concordant_sources():
    result = compare_real_event(make_package([6.7, 6.7, 6.7]))

    assert result["robust_magnitude"] == pytest.approx(6.7)
    assert result["robust_confidence"] == pytest.approx(0.8875)
    assert result["robust_status"] == "CONSENSUS_READY"


def test_outlier_filtering():
    result = compare_real_event(
        make_package([6.7, 6.7, 4.6, 6.7, 6.7, 6.7])
    )

    assert result["publisher_count"] == 6
    assert result["accepted_publisher_count"] == 5
    assert result["outlier_publishers"] == ["publisher_2"]
    assert result["robust_magnitude"] == pytest.approx(6.7)
    assert result["robust_confidence"] == pytest.approx(0.9417)
    assert result["robust_status"] == "CONSENSUS_READY"


def test_comparative_errors():
    result = compare_real_event(
        make_package([6.7, 6.7, 4.6, 6.7, 6.7, 6.7])
    )

    comparison = result["comparison"].set_index("method")

    assert comparison.loc["mean", "prediction"] == pytest.approx(6.35)
    assert comparison.loc["mean", "absolute_error"] == pytest.approx(0.35)

    assert comparison.loc[
        "median", "absolute_error"
    ] == pytest.approx(0)

    assert comparison.loc[
        "proposed_robust", "absolute_error"
    ] == pytest.approx(0)


def test_baselines_have_no_confidence_gate():
    result = compare_real_event(make_package([6.7, 6.7, 6.7]))

    comparison = result["comparison"]

    baselines = comparison[
        comparison["method"] != "proposed_robust"
    ]

    assert baselines["confidence"].isna().all()
    assert (baselines["status"] == "NO_CONFIDENCE_GATE").all()


def test_non_independent_source_excluded():
    package = make_package([6.7, 6.7, 4.6])

    package["observations"][2]["independent_for_consensus"] = False

    result = compare_real_event(package)

    assert result["publisher_count"] == 2
    assert result["robust_magnitude"] == pytest.approx(6.7)


def test_duplicate_publisher():
    package = make_package([6.7, 6.7, 6.7])

    package["observations"][1]["publisher"] = "publisher_0"

    result = compare_real_event(package)

    assert result["publisher_count"] == 2


def test_non_live_package_rejected():
    package = make_package([6.7])
    package["mode"] = "SYNTHETIC"

    with pytest.raises(ValueError):
        compare_real_event(package)


def test_empty_observations_rejected():
    with pytest.raises(ValueError):
        compare_real_event(make_package([]))


def test_missing_event_id_rejected():
    package = make_package([6.7])
    del package["usgs_reference"]["event_id"]

    with pytest.raises(ValueError):
        compare_real_event(package)


@pytest.mark.parametrize("reference", [None, "6.7", float("nan")])
def test_invalid_reference_rejected(reference):
    with pytest.raises(ValueError):
        compare_real_event(
            make_package([6.7], reference=reference)
        )


def test_no_eligible_publishers():
    package = make_package([6.7])
    package["observations"][0]["eligible"] = False

    with pytest.raises(ValueError):
        compare_real_event(package)
