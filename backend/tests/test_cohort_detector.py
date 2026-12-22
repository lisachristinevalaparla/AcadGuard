"""Pytest suite for cohort_detector.parse_regd_no()."""

import pytest

from app.cohort_detector import parse_regd_no


@pytest.mark.parametrize(
    ("regd_no", "expected_reg", "expected_entry", "expected_year"),
    [
        ("23FE1A0542", "R23", "regular", 2023),
        ("24FE1A4205", "R23", "regular", 2024),
        ("24FE5A4210", "R23", "lateral", 2024),
        ("25FE1A4201", "R23", "regular", 2025),
        ("26FE1A0501", "R26", "regular", 2026),
        ("23fe1a0542", "R23", "regular", 2023),  # lowercase normalization
    ],
)
def test_valid_regd_numbers(regd_no, expected_reg, expected_entry, expected_year):
    result = parse_regd_no(regd_no)
    assert result["valid"] is True
    assert result["regulation"] == expected_reg
    assert result["entry_type"] == expected_entry
    assert result["admission_year"] == expected_year
    assert result["regd_no"] == regd_no.strip().upper()


@pytest.mark.parametrize(
    "bad_input",
    [
        "",
        "   ",
        None,
        "INVALID",
        "23XX1A0542",
        "23FE2A0542",
        "23FE1A05",
        "23FE1A054299",
    ],
)
def test_invalid_regd_formats(bad_input):
    result = parse_regd_no(bad_input)
    assert result["valid"] is False
    assert result["regulation"] is None
    assert result["entry_type"] is None
    assert result["admission_year"] is None


def test_unknown_future_and_legacy_prefixes():
    future = parse_regd_no("29FE1A0501")
    assert future["valid"] is False
    assert future["entry_type"] == "regular"
    assert future["admission_year"] == 2029
    assert future["regulation"] is None
    assert "not yet mapped" in future["message"]

    r16_legacy = parse_regd_no("18FE1A0501")
    assert r16_legacy["valid"] is True
    assert r16_legacy["regulation"] == "R16"

    legacy = parse_regd_no("15FE1A0501")
    assert legacy["valid"] is False
    assert legacy["admission_year"] == 2015
    assert legacy["regulation"] is None
