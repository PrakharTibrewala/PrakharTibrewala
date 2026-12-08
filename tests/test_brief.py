"""Meeting Brief calculations on hand-built snapshots (no database)."""
from datetime import date

from mflens import brief


def _h(row, name, isin, pct, qty=None, typ="equity", ind="Banks"):
    return {"source_row": row, "section": "", "instrument_type": typ, "instrument_name": name, "isin": isin,
            "industry_or_rating": ind, "quantity": qty, "market_value_lakh": pct * 10, "pct_nav": pct}


def _snap(as_of, holdings):
    return brief.Snapshot(1, as_of, 1000.0, 100.0, "S", "f.xlsx", None, "t", holdings)


def test_concentration_and_effective_n():
    s = _snap(date(2026, 10, 31), [_h(1, "A", "INE000A01011", 40), _h(2, "B", "INE000B01011", 40),
                                   _h(3, "TREPS", None, 20, typ="cash_treps")])
    c = brief.concentration(s)
    assert c["stocks"] == 2 and c["equity_pct"] == 80 and c["top5_pct"] == 80
    assert round(c["hhi"]) == 5000 and round(c["effective_n"], 6) == 2      # two equal stocks
    assert c["top10_share_of_equity"] == 100


def test_same_isin_rows_are_summed_and_missing_quantity_propagates():
    a = brief.by_isin([_h(1, "X", "INE111A01011", 2, 100), _h(2, "X PP", "INE111A01011", 1, None)])
    assert a["INE111A01011"]["pct_nav"] == 3 and a["INE111A01011"]["quantity"] is None
    assert a["INE111A01011"]["rows"] == [1, 2]


def test_changes_actions_from_quantity_and_weight_fallback():
    prev = _snap(date(2026, 9, 30), [_h(1, "Keep", "INE001", 5, 100), _h(2, "Cut", "INE002", 5, 100),
                                     _h(3, "Gone", "INE003", 2, 10), _h(4, "NoQty", "INE004", 1, None)])
    cur = _snap(date(2026, 10, 31), [_h(1, "Keep", "INE001", 6, 100), _h(2, "Cut", "INE002", 6, 80),
                                     _h(5, "Fresh", "INE005", 3, 50), _h(4, "NoQty", "INE004", 2, None)])
    act = {c["name"]: c for c in brief.changes(prev, cur)}
    assert act["Keep"]["action"] == "Unchanged"            # weight rose with price, share count flat
    assert act["Cut"]["action"] == "Trimmed" and act["Cut"]["qty_change_pct"] == -20
    assert act["Gone"]["action"] == "Exit" and act["Gone"]["pct_change"] == -2
    assert act["Fresh"]["action"] == "New"
    assert act["NoQty"]["action"] == "Added" and act["NoQty"]["basis"].startswith("weight")


def test_sector_mix_ignores_footnote_markers():
    s = _snap(date(2026, 10, 31), [_h(1, "A", "INE1", 3, ind="Movies & Entertainment ##"),
                                   _h(2, "B", "INE2", 2, ind="Movies & Entertainment"), _h(3, "C", "INE3", 1, ind=None)])
    assert brief.sector_mix(s) == [("Movies & Entertainment", 5, 2), ("Not stated in file", 1, 1)]


def test_month_ends_to():
    assert brief.month_ends_to(date(2026, 2, 28), 3) == [date(2025, 12, 31), date(2026, 1, 31), date(2026, 2, 28)]
