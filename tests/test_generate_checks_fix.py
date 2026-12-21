"""Amounts like "1,000k" are read, and monthly/annual conversions of described amounts pass."""

from payloq_llm.stated_checks import (
    _join_grouped_units,
    check_stated_values,
    scan_description_numbers,
)


def test_grouped_thousands_with_unit_are_read():
    assert 1_000_000.0 in scan_description_numbers("about 1,000k euro yearly revenue")
    assert 2_000_000.0 in scan_description_numbers("revenue 2 000 k per year")
    assert _join_grouped_units("1 000k") == "1000k"


def test_monthly_from_described_annual_passes():
    description = "Revenue is 1,000k euro per year and the overdraft limit is 150k."
    result = check_stated_values(
        description=description,
        stated={"revenue_annual_eur": "1000000", "revenue_monthly_eur": "83333"},
        parameters={"revenue_annual_eur": 1_000_000, "revenue_monthly_eur": 83_333},
    )
    assert result.ok, [i.message for i in result.issues]


def test_invented_annual_still_fails():
    description = "Revenue is 1,000k euro per year."
    result = check_stated_values(
        description=description,
        stated={"revenue_annual_eur": "1200000"},
        parameters={"revenue_annual_eur": 1_200_000},
    )
    assert not result.ok
