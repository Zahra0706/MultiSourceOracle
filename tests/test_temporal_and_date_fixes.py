"""Regression tests for date parsing, UTC clock extraction, hyphenated magnitudes, and same-day disambiguation."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipeline import earthquake_pipeline as ep


AL_HAOUZ_EVENT = {
    "event_id": "us7000kufc",
    "place": "Al Haouz, Morocco",
    "time_utc": "2023-09-08T22:11:01.405000+00:00",
    "magnitude": 6.8,
}


def test_single_digit_and_french_target_dates():
    for txt in (
        "September 8, 2023",
        "September 08, 2023",
        "8 September 2023",
        "Sept. 8, 2023",
        "September 8th, 2023",
        "8 septembre 2023",
        "2023-09-08",
    ):
        assert ep._has_target_date(txt, AL_HAOUZ_EVENT), f"Failed for {txt}"
        assert ep.explicit_target_date(txt, AL_HAOUZ_EVENT), f"Failed explicit for {txt}"

    assert not ep._has_target_date("September 18, 2023", AL_HAOUZ_EVENT)
    assert not ep._has_target_date("September 8, 2022", AL_HAOUZ_EVENT)


def test_magnitude_regex_hyphen_and_meter_rejection():
    m1 = ep._all_matches("A powerful 6.8-magnitude earthquake struck Morocco.")
    assert ("magnitude", 6.8, "Mw_or_unspecified") in m1

    # Lowercase 'm' for meters must not be confused with magnitude 3.
    m2 = ep._all_matches("Camera at 3,803 m 31°12'48 N 8°16'55 W.")
    assert m2 == []


def test_utc_clock_candidates_formats():
    cases = [
        ("Friday, September 8, 2023 at 22:11:01 UTC", 22, 11, True),
        ("on September 8, 2023, at 11:11 pm local time (10:11 pm UTC)", 22, 11, True),
        ("at 11 p.m. local time (UTC 22:11)", 22, 11, True),
        ("à 23 h 11 locale (22 h 11 UTC)", 22, 11, True),
        ("survenu à 22 h 11 min 2,2 s UTC", 22, 11, True),
    ]
    for text, exp_h, exp_m, exp_utc in cases:
        clocks = ep._clock_candidates(text)
        assert any(
            c["hour"] == exp_h and c["minute"] == exp_m and c["utc"] is exp_utc
            for c in clocks
        ), f"Clock parse failed for: {text} -> {clocks}"

    # Unzoned local time must never be promoted to UTC.
    local_only = ep._clock_candidates("It struck at 11:11 p.m. local time.")
    assert len(local_only) == 1 and local_only[0]["utc"] is False


def test_country_date_utc_anchoring_and_country_only_rejection():
    doc = {
        "status": "success",
        "url": "https://example.org/earthscope-morocco",
        "publisher": "example.org",
        "title": "Magnitude 6.8 MOROCCO Friday, September 8, 2023 at 22:11:01 UTC",
        "text": (
            "Magnitude 6.8 MOROCCO Friday, September 8, 2023 at 22:11:01 UTC "
            "A magnitude 6.8 earthquake occurred 71 km southwest of Marrakesh at a depth of 18.5 km."
        ),
        "text_sha256": "abc123",
    }
    doc_ok, doc_reason = ep.document_event_identity(doc, AL_HAOUZ_EVENT)
    assert doc_ok is True
    assert doc_reason == "doc_country_date_exact_utc_time"

    accepted, rejected, _ = ep.quotes_from_doc(doc, AL_HAOUZ_EVENT)
    assert any(o["field"] == "magnitude" and o["value"] == 6.8 for o in accepted)
    assert any(o["field"] == "depth_km" and o["value"] == 18.5 for o in accepted)
    assert rejected == []

    # Country alone without date or UTC clock must still be rejected.
    vague_doc = {
        "status": "success",
        "url": "https://example.org/vague",
        "publisher": "example.org",
        "title": "Morocco earthquake history",
        "text": "A magnitude 6.8 earthquake once hit Morocco and caused severe damage across the region.",
        "text_sha256": "def456",
    }
    assert ep.document_event_identity(vague_doc, AL_HAOUZ_EVENT)[0] is False
    v_acc, v_rej, _ = ep.quotes_from_doc(vague_doc, AL_HAOUZ_EVENT)
    assert v_acc == []
    assert len(v_rej) >= 1


def test_same_day_same_location_disambiguation_blocks_aftershock_magnitude():
    mainshock = {
        "event_id": "us_main_0800",
        "place": "15 km N of TestCity, TestLand",
        "time_utc": "2026-05-10T08:00:00+00:00",
        "magnitude": 7.0,
        "_same_day_nearby_collision": True,
    }
    ok_main, reason_main = ep._context_anchor(
        "On May 10, 2026 at 08:00:12 UTC, a magnitude 7.0 earthquake struck TestCity, TestLand.",
        "On May 10, 2026 at 08:00:12 UTC, a magnitude 7.0 earthquake struck TestCity, TestLand.",
        "TestCity 7.0 earthquake",
        mainshock,
        True,
    )
    assert ok_main is True
    assert reason_main == "claim_utc_time_matches_usgs_event"

    # Competing M4.0 at 11:00 UTC on the exact same day & city must be rejected!
    ok_after, reason_after = ep._context_anchor(
        "On May 10, 2026 at 11:00:05 UTC, a magnitude 4.0 earthquake struck TestCity, TestLand.",
        "On May 10, 2026 at 11:00:05 UTC, a magnitude 4.0 earthquake struck TestCity, TestLand.",
        "TestCity 4.0 earthquake",
        mainshock,
        True,
    )
    assert ok_after is False
    assert reason_after == "claim_utc_time_differs_from_usgs_event"

    # Unzoned local clock on collision day must also be rejected.
    ok_local, reason_local = ep._context_anchor(
        "On May 10, 2026 at 11:00 a.m., a magnitude 4.0 earthquake struck TestCity, TestLand.",
        "On May 10, 2026 at 11:00 a.m., a magnitude 4.0 earthquake struck TestCity, TestLand.",
        "TestCity earthquake",
        mainshock,
        True,
    )
    assert ok_local is False
    assert reason_local == "claim_clock_timezone_unknown"
