from datetime import date
import pytest
from mflens.dates import find_month
from mflens.matching import norm, score
from mflens.recon import isin_valid
from mflens.parsing.format4c import isin_type
from mflens.amfi import cap_period_from_url
from mflens.runner import last_n_month_ends


@pytest.mark.parametrize("text,expected", [
    ("all-schemes-monthly-portfolio---as-on-31st-october-2026.xlsx", date(2026, 10, 31)),
    ("31102026_abslmf_monthlydisclosure.zip", date(2026, 10, 31)),
    ("PPFAS_Monthly_Portfolio_Report_October_31_2026.xls", date(2026, 10, 31)),
    ("Scheme%20Portfolio%20Details%20October%202026.xlsx", date(2026, 10, 31)),
    ("maslf_oct2026.xlsx", date(2026, 10, 31)),
    ("dsp-monthend-portfolio-as-on-28-february-2026.zip", date(2026, 2, 28)),
    ("Monthly-Portfolio-June-2013.xls", date(2013, 6, 30)),
    ("Monthly Portfolio-31 03 26", date(2026, 3, 31)),
    ("NIMF-MONTHLY-PORTFOLIO-31-July-26.xls", date(2026, 7, 31)),
    ("no date here.xlsx", None),
])
def test_find_month(text, expected):
    assert find_month(text) == expected


def test_isin_checksum():
    assert isin_valid("INE040A01034") and isin_valid("INE002A01018") and isin_valid("INF769K01GS9")
    assert not isin_valid("INE040A01035") and not isin_valid("XYZ")


def test_isin_type():
    assert isin_type("INE040A01034") == "equity"
    assert isin_type("INF769K01GS9") == "mf_units"
    assert isin_type("INE403D08207") == "debt"


def test_matching_never_confuses_numbered_series():
    assert score(norm("SBI Fixed Maturity Plan (FMP)- Series 60"), norm("SBI Fixed Maturity Plan (FMP) - Series 61 (1927 Days)")) == 0
    assert score(norm("Nifty 50 Index Fund"), norm("Nifty Next 50 Index Fund")) == 0
    assert norm("SBI Smallcap Fund") == norm("SBI Small Cap Fund")
    assert norm("DSP Money Market Fund (Ex:DSP Savings Fund )") == norm("DSP Money Market Fund")


@pytest.mark.parametrize("url,period", [
    ("https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx", date(2026, 6, 30)),
    ("https://www.amfiindia.com/Themes/Theme1/downloads/AverageMarketCapitalization31Dec2025.xlsx", date(2025, 12, 31)),
    ("https://x/Avg.%20Market%20Capitalization%20of%20listed%20companies%20during%20-Jan-June%202019.xlsx", date(2019, 6, 30)),
    ("https://x/Average%20Market%20Capitalisation%20of%20Listed%20Companies%20during%20Jul%20-%20Dec%202021.xlsx", date(2021, 12, 31)),
])
def test_cap_period(url, period):
    assert cap_period_from_url(url) == period


def test_month_window_respects_disclosure_deadline():
    assert last_n_month_ends(2, today=date(2026, 11, 5)) == [date(2026, 8, 31), date(2026, 9, 30)]
    assert last_n_month_ends(2, today=date(2026, 11, 25)) == [date(2026, 9, 30), date(2026, 10, 31)]


def test_total_row_variants():
    from mflens.parsing.format4c import TOTAL_RX, GRAND_RX
    for lbl in ["Sub Total", "Total", "GRAND_TOTAL", "EQUITY & EQUITY RELATED TOTAL", "PORTFOLIO TOTAL"]:
        assert TOTAL_RX.search(lbl), lbl
    assert GRAND_RX.search("GRAND_TOTAL") and GRAND_RX.search("Grand Total") and not GRAND_RX.search("PORTFOLIO TOTAL")


def test_company_named_total_with_isin_is_a_holding():
    import pandas as pd
    from mflens.parsing.format4c import parse_sheet
    df = pd.DataFrame([["Scheme X", None, None, None, None, None], ["Portfolio as on 31 October 2026", None, None, None, None, None],
                       ["Name of Instrument", "ISIN", "Industry", "Quantity", "Market value (Rs. in Lakhs)", "% to NAV"],
                       ["Equity", None, None, None, None, None],
                       ["Total Energies Ltd", "INE040A01034", "Oil", 10, 50.0, 50.0],
                       ["Other Co", "INE002A01018", "Oil", 10, 50.0, 50.0],
                       ["Grand Total", None, None, None, 100.0, 100.0]], dtype=object)
    s = parse_sheet("t", df)
    assert [h.instrument_name for h in s.holdings] == ["Total Energies Ltd", "Other Co"]
    assert s.reported_total_pct == 100.0


def test_find_month_comma_between_month_and_year():
    from mflens.dates import find_month
    assert str(find_month("Monthly Portfolio Disclosure - October, 2026")) == "2026-10-31"
    assert str(find_month("Oct '26")) == "2026-10-31"
