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


def _sheet(rows):
    import pandas as pd
    hdr = ["Name of the Instrument", "ISIN", "Industry / Rating", "Quantity", "Market/Fair Value (Rs. in Lakhs)", "% to Net Assets"]
    return pd.DataFrame([["Scheme X", None, None, None, None, None], hdr] + rows, dtype=object)


def test_listing_status_subheading_does_not_override_debt_section():
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([
        ["Debt Instruments", None, None, None, None, None],
        ["(a) Listed / awaiting listing on Stock Exchanges", None, None, None, None, None],
        ["7.9% LIC Housing Finance Limited 2027", "INE115A07PV9", "CRISIL AAA", 500000, 501.67, 96.0],
        ["Sub Total", None, None, None, 501.67, 96.0],
        ["Equity & Equity related", None, None, None, None, None],
        ["(a) Listed / awaiting listing on Stock Exchanges", None, None, None, None, None],
        ["HDFC Bank Ltd", "INE040A01034", "Banks", 100, 20.9, 4.0],
        ["Grand Total", None, None, None, 522.57, 100],
    ]))
    assert [h.instrument_type for h in sh.holdings] == ["debt", "equity"]


def test_row_repeating_previous_total_is_not_a_holding():
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([                      # JioBlackRock JBARB layout
        ["Equity & Equity related", None, None, None, None, None],
        ["HDFC Bank Ltd", "INE040A01034", "Banks", 100, 74.0, 74.0],
        ["Sub Total", None, None, None, 74.0, 74.0],
        ["(b) Unlisted", None, None, None, "NIL", "NIL"],
        ["Sub Total", None, None, None, "NIL", "NIL"],
        ["Money Market Instruments", None, None, None, 74.0, 74.0],
        ["Certificate of Deposit", None, None, None, None, None],
        ["Canara Bank (28-Jan-2027)", "INE476A16G28", "CRISIL A1+", 500, 26.0, 26.0],
        ["Grand Total", None, None, None, 100, 100],
    ]))
    assert [h.instrument_name for h in sh.holdings] == ["HDFC Bank Ltd", "Canara Bank (28-Jan-2027)"]
    assert sh.holdings[1].instrument_type == "money_market"
    assert any("repeats the preceding total" in p for p in sh.problems)


def test_unlabelled_subtotal_of_loose_rows_is_skipped():
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([                      # Mahindra MMF08 Apr-2026 rows 42-45
        ["Debt Instruments", None, None, None, None, None],
        ["7.9% LIC Housing Finance Limited 2027", "INE115A07PV9", "CRISIL AAA", 500000, 5015.43, 96.0],
        ["Margin placed with CCIL & ARCL", None, None, None, 12.625, 0.2431756233189293],
        ["Net Receivables / (Payables)", None, None, None, 195.0438416, 3.7568243766810707],
        ["Net Receivables / (Payables)", None, None, None, 207.6688416, 4],
        ["GRAND TOTAL", None, None, None, 5223.1, 100],
    ]))
    assert [h.source_row for h in sh.holdings] == [4, 5, 6]
    assert abs(sum(h.pct_nav for h in sh.holdings) - 100) < 1e-6
    assert any("unlabelled subtotal" in p for p in sh.problems)


def test_unlabelled_subtotal_with_rounded_pct():
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([                      # Mahindra MMF08 Oct-2026 rows 41-44: % printed to 2 dp
        ["Debt Instruments", None, None, None, None, None],
        ["7.9% LIC Housing Finance Limited 2027", "INE115A07PV9", "CRISIL AAA", 500000, 4305.66, 96.9],
        ["Margin placed with CCIL & ARCL", None, None, None, 12.63, 0.28425290826],
        ["Net Receivables / (Payables)", None, None, None, 124.94, 2.81192069345],
        ["Net Receivables / (Payables)", None, None, None, 137.57, 3.1],
        ["GRAND TOTAL", None, None, None, 4443.23, 100],
    ]))
    assert [h.source_row for h in sh.holdings] == [4, 5, 6]


def test_brand_strip_handles_run_together_brand():
    from mflens.matching import _brand_strip, norm
    brands = [norm("Mahindra Manulife")]
    assert _brand_strip(norm("MahindraManulife Banking & Financial Services Fund"), brands) == \
           _brand_strip(norm("Mahindra Manulife Banking & Financial Services Fund"), brands)


def test_title_candidate_from_portfolio_statement_of_line():
    from types import SimpleNamespace
    from mflens.loader import _title_candidates
    sh = SimpleNamespace(scheme_title=None, sheet_name="Sheet1", title_lines=[
        "PURSUANT TO REGULATION 59A OF SECURITIES & EXCHANGE BOARD OF INDIA (MUTUAL FUNDS) REGULATIONS, 1996",
        "MONTHLY PORTFOLIO STATEMENT OF ZERODHA NIFTY 100 ETF FOR DECEMBER 2025"])
    assert "ZERODHA NIFTY 100 ETF" in _title_candidates(sh)
    sh.title_lines = ["MONTHLY PORTFOLIO STATEMENT OF Zerodha Nifty MidSmallcap400 50:50 Index Fund FOR JULY 2026"]
    assert "Zerodha Nifty MidSmallcap400 50:50 Index Fund" in _title_candidates(sh)
    sh.title_lines = ["MONTHLY PORTFOLIO STATEMENT OF ZERODHA NIFTY 50 ETF NOVEMBER 2025"]
    assert "ZERODHA NIFTY 50 ETF" in _title_candidates(sh)


def test_fraction_rows_under_percent_grand_total():
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([
        ["EQUITY & EQUITY RELATED", None, None, None, None, None],
        ["BSE Ltd", "INE118H01025", "Capital Markets", 26056, 1080.3, 0.6],
        ["Hero MotoCorp Limited", "INE158A01026", "Automobiles", 8276, 405.7, 0.4],
        ["GRAND TOTAL (AUM)", None, None, None, 1486.0, "100.00%"],
    ]))
    assert sh.pct_unit == "fraction" and sh.reported_total_pct == 100
    assert [round(h.pct_nav, 6) for h in sh.holdings] == [60.0, 40.0]


def test_robots_exception_is_prefix_scoped(monkeypatch):
    from mflens import fetch
    monkeypatch.setattr(fetch, "ROBOTS_EXCEPTIONS", {})
    monkeypatch.setitem(fetch._robots, "https://x.example", None)       # no robots.txt fetch in tests
    import urllib.robotparser
    rp = urllib.robotparser.RobotFileParser(); rp.parse(["User-agent: *", "Disallow: /wp-content/uploads/", "Disallow: /private/"])
    monkeypatch.setitem(fetch._robots, "https://x.example", rp)
    assert not fetch._robots_ok("https://x.example/wp-content/uploads/a.xlsx")
    fetch.allow_robots_exception("https://x.example/wp-content/uploads/", "D-23")
    assert fetch._robots_ok("https://x.example/wp-content/uploads/a.xlsx")
    assert not fetch._robots_ok("https://x.example/private/b.xlsx")        # other disallowed paths still refused


def test_subtotal_printed_on_heading_rows_above_its_rows():
    # ICICI style: nested headings carry their section subtotals; the physical-silver line has no ISIN
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([
        ["Debt Instruments", None, None, None, 300.0, 0.6],
        ["Government Securities", None, None, None, 200.0, 0.4],
        ["Government Securities", "IN0020250018", "SOV", 1, 120.0, 0.24],
        ["State Government of Bihar", "IN1320250112", "SOV", 1, 80.0, 0.16],
        ["Non-Convertible debentures / Bonds", None, None, None, 100.0, 0.2],
        ["NABARD", "INE261F08EM1", "ICRA AAA", 1, 100.0, 0.2],
        ["Silver", None, None, None, 190.0, 0.38],
        ["Silver ^", None, None, 5, 190.0, 0.38],
        ["TREPS", None, None, None, 6.0, 0.012],
        ["Net Current Assets", None, None, None, 4.0, 0.008],
        ["Total Net Assets", None, None, None, 500.0, 1.0],
    ]))
    names = [h.instrument_name for h in sh.holdings]
    assert names == ["Government Securities", "State Government of Bihar", "NABARD", "Silver ^", "TREPS", "Net Current Assets"]
    assert abs(sum(h.pct_nav for h in sh.holdings) - 100) < 1e-6
    notes = [p for p in sh.problems if "carry the subtotal" in p]
    assert len(notes) == 1 and notes[0].startswith("4 heading rows")


def test_title_candidate_before_sebi_descriptor():
    from types import SimpleNamespace
    from mflens.loader import _title_candidates
    t = ("HSBC Mutual Fund HSBC Large & Mid Cap Fund HSBC Large & Mid Cap Fund(An open ended equity scheme investing in "
         "both large cap and mid cap stocks.) Portfolio Statement as of October 31, 2026")
    assert "HSBC Large & Mid Cap Fund" in _title_candidates(SimpleNamespace(scheme_title=t, title_lines=[], sheet_name="HELMCF"))
    t2 = "HSBC Mutual Fund HSBC Gilt Fund (An open ended debt scheme investing in government securities.) Portfolio Statement as of June 30, 2026"
    assert "HSBC Gilt Fund" in _title_candidates(SimpleNamespace(scheme_title=t2, title_lines=[], sheet_name="HGILTF"))


def test_caret_rows_are_derivatives_only_when_footnote_says_so():
    from mflens.parsing.format4c import parse_sheet
    body = [
        ["EQUITY & EQUITY RELATED", None, None, None, None, None],
        ["RELIANCE INDUSTRIES LTD", "INE002A01018", "Petroleum Products", 100, 66.0, 66.0],
        ["RELIANCE INDUSTRIES LTD^", "INE002A01018", "Petroleum Products", -100, -66.2, -66.2],
        ["TREPS", None, None, None, 34.0, 34.0],
        ["NET ASSETS", None, None, None, 100.0, 100.0],
    ]
    plain = parse_sheet("S", _sheet(body))
    assert [h.instrument_type for h in plain.holdings][:2] == ["equity", "equity"]
    noted = parse_sheet("S", _sheet(body + [["^ Hedging positions through futures as on 2026-10-31", None, None, None, None, None]]))
    assert [h.instrument_type for h in noted.holdings][:2] == ["equity", "derivative"]
    assert noted.holdings[1].pct_raw == -66.2


def test_rows_in_other_pct_unit_checked_against_value_over_net_assets():
    # Groww arbitrage: equity weights as fractions, futures weights as percent, one sheet
    from mflens.parsing.format4c import parse_sheet
    sh = parse_sheet("S", _sheet([
        ["Reliance Industries Ltd", "INE002A01018", "Petroleum Products", 100, 683.0, 0.683],
        ["Reliance Industries Ltd 23/11/2026", None, None, -100, -6.06, -0.606],
        ["TREPS", None, None, None, 323.06, 0.32306],
        ["Grand Total", None, None, None, 1000.0, 1.0],
    ]))
    assert [round(h.pct_nav, 4) for h in sh.holdings] == [68.3, -0.606, 32.306]
    assert any("other % unit" in p for p in sh.problems)


def test_norm_curly_apostrophe_and_abbreviations():
    from mflens.matching import norm
    assert norm("Axis Children’s Fund") == norm("Axis Children's Fund")
    assert norm("THE WEALTH COMPANY BALANCED ADVT FUND") == norm("The Wealth Company Balanced Advantage Fund")
    assert norm("THE WEALTH COMPANY MULTIASSET ALLOC FUND") == norm("The Wealth Company Multi Asset Allocation Fund")
