"""Format-4C parser against real AMC files (trimmed to 1-2 sheets, values untouched)."""
from datetime import date
from pathlib import Path
import pytest
from mflens.parsing.format4c import parse_workbook

FX = Path(__file__).parent / "fixtures"

# (fixture, sheet, pct_unit, first ISIN row: (excel_row, isin, qty, mv_lakh, pct_raw))
CASES = [
    ("sbi", "SLMF", "percent", (11, "INE040A01034", 38000000.0, 263264.0, 6.6)),
    ("sbi", "SNIF", "percent", (11, "INE040A01034", 19520237.0, 135236.2, 9.95)),
    ("ppfas", "PPFCF", "fraction", (7, "INE040A01034", 158729224.0, 1099676.06, 0.0749)),
    ("ppfas", "PPLF", "fraction", (7, "INE403D08207", 21500.0, 21505.18, 0.0398)),
    ("absl", "BSL95F", "fraction", (8, "INE090A01021", 3000001.0, 41940.01, 0.0620632357574525)),
    ("absl", "ABSLCONF", "fraction", (8, "INE002A01018", 1466959.0, 17088.61, 0.120045106351684)),
    ("motilal", "YO01", "percent", (13, "INE040A01034", 106741.0, 739.5, 9.95)),
    ("motilal", "YO64", "percent", (13, "INE040A01034", 2587000.0, 17922.74, 5.12)),
    ("dsp", "LARGE", "fraction", (8, "INE090A01021", 4884060.0, 68279.16, 0.1005)),
    ("dsp", "ARBITRAGE", "fraction", (7, "INE226A01021", 129750.0, 1333.83, 0.0019)),
    ("mirae", "MASLF", "fraction", (29, "INF769K01GS9", 19233367.0, 7520.25, 0.99983908457767)),
]


@pytest.fixture(scope="module")
def parsed():
    return {f.name.split("_")[0]: {s.sheet_name: s for s in parse_workbook(f, "xlsx")} for f in FX.glob("*.xlsx")}


@pytest.mark.parametrize("amc,sheet,unit,first", CASES)
def test_sheet(parsed, amc, sheet, unit, first):
    s = parsed[amc][sheet]
    assert s.is_portfolio and s.as_of == date(2026, 10, 31)
    assert s.pct_unit == unit and s.value_unit == "Rs lakh"
    h = next(h for h in s.holdings if h.isin)
    assert (h.source_row, h.isin, h.quantity, h.market_value, h.pct_raw) == first
    assert h.pct_nav == pytest.approx(first[4] * (100 if unit == "fraction" else 1))


@pytest.mark.parametrize("amc,sheet,unit,first", CASES)
def test_weights_reconcile_under_one_convention(parsed, amc, sheet, unit, first):
    s = parsed[amc][sheet]
    ex = sum(h.pct_nav or 0 for h in s.holdings if h.instrument_type != "derivative")
    al = sum(h.pct_nav or 0 for h in s.holdings)
    assert min(abs(ex - 100), abs(al - 100)) <= 1.0


def test_notes_after_grand_total_are_not_holdings(parsed):
    # SBI prints derivative-disclosure tables below the grand total; they must not become holdings
    names = [h.instrument_name for h in parsed["sbi"]["SNIF"].holdings]
    assert not any(n and n.startswith("Nifty Index 23-11-2026") for n in names)


def test_dsp_futures_classified_as_derivatives(parsed):
    s = parsed["dsp"]["ARBITRAGE"]
    futs = [h for h in s.holdings if h.instrument_name and "Nov26" in h.instrument_name]
    assert futs and all(h.instrument_type == "derivative" for h in futs)


def test_less_than_threshold_marker_is_null_not_zero(parsed):
    # DSP prints '*' for "< 0.01%": must be stored as NULL (not disclosed), never 0
    s = parsed["dsp"]["ARBITRAGE"]
    star = [h for h in s.holdings if h.source_row == 10]   # Patanjali Foods, '*'
    assert star and star[0].pct_raw is None and star[0].pct_nav is None


def test_net_receivable_singular_is_nca(parsed):
    types = {h.instrument_name: h.instrument_type for h in parsed["motilal"]["YO01"].holdings}
    assert any(t == "net_current_assets" for t in types.values())
