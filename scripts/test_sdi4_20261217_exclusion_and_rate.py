#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-17 ClawHub public rescan regression tests (insurance-advisor-china).

Official SDI-4 findings covered:
  1) plan_designer.py: whitespace-separated structured exclusions must not be
     ignored (CAR_T not covered / full-width identifier variants).
  2) premium_calculator.py: negative string rates must never become positive
     premiums (whole-value strict parsing, closed unit whitelist).
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import plan_designer as PD  # noqa: E402
import premium_calculator as PC  # noqa: E402

KW = PD._normalize_treatment_identifier("CAR-T")
CLAIM = "\u542bCAR-T\u6cbb\u7597\u8d39\u7528\u62a5\u9500"


@pytest.mark.parametrize("text", [
    "CAR_T not covered",
    "CAR-T not covered",
    "car-t not covered",
    "CAR-T  not  covered",
    "\uff23\uff21\uff32\uff0d\uff34 not covered",
    "CAR-T excluded",
    "excluded CAR-T",
])
def test_whitespace_separated_exclusion_matches_identifier(text):
    assert PD._structured_treatment_identifier_matches(text, KW), (
        "whitespace-separated structured exclusion was ignored: %r" % (text,))


def test_identifier_boundary_still_holds():
    assert not PD._structured_treatment_identifier_matches("CAR-TX not covered", KW)
    assert not PD._structured_treatment_identifier_matches("CAR-TX excluded", KW)


def test_structured_exclusion_suppresses_claim():
    product = {
        "name": "\u6d4b\u8bd5\u533b\u7597\u9669",
        "covered_treatments": ["CAR_T not covered"],
        "highlights": CLAIM,
    }
    claims = PD._medical_treatment_claims(product)
    assert not any("CAR-T" in c for c in claims), (
        "structured exclusion ignored, CAR-T still claimed: %r" % (claims,))


@pytest.mark.parametrize("value", [
    "-50", "-0", "0", "1-2", "100~200", "abc", "1,000", "50%", "5e3", "",
    None, True, False, 0, -1, float("inf"), float("nan"),
])
def test_invalid_rates_rejected(value):
    assert PC._parse_rate_per_10k(value) is None


@pytest.mark.parametrize("value,expected", [
    (3000, 3000.0), (50.5, 50.5), ("50", 50.0), (" 50 ", 50.0),
    ("+50", 50.0), ("50\u5143", 50.0), ("50\u5143/\u4e07", 50.0),
])
def test_valid_rates_parsed(value, expected):
    assert PC._parse_rate_per_10k(value) == expected