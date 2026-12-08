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


def test_isin_change_after_split_is_one_row_not_exit_plus_new():
    prev = _snap(date(2026, 9, 30), [_h(1, "JSW Dulux", "INE133A01011", 2.0, 3378686), _h(2, "Other", "INE999A01011", 1, 5)])
    cur = _snap(date(2026, 10, 31), [_h(1, "JSW Dulux", "INE133A01029", 1.9, 36720986), _h(2, "Other", "INE999A01011", 1, 5)])
    ch = {c["name"]: c for c in brief.changes(prev, cur)}
    d = ch["JSW Dulux"]
    assert d["action"] == "ISIN changed" and round(d["pct_change"], 6) == -0.1
    assert d["qty_prev"] == 3378686 and "INE133A01011" in d["basis"] and "qty_change_pct" not in d
    assert sum(1 for c in brief.changes(prev, cur) if c["name"] == "JSW Dulux") == 1


def test_isin_pairing_needs_same_issuer_and_equity_series():
    prev = _snap(date(2026, 9, 30), [_h(1, "A", "INE133A01011", 2.0, 10)])
    cur = _snap(date(2026, 10, 31), [_h(1, "B", "INE134A01011", 2.0, 10)])           # different issuer
    assert sorted(c["action"] for c in brief.changes(prev, cur)) == ["Exit", "New"]


def test_rollup_combines_by_value_and_compares_only_schemes_in_both_months():
    from mflens import rollup
    s1p = _snap(date(2026, 9, 30), [_h(1, "A", "INE001A01011", 10, 100)])
    s1c = _snap(date(2026, 10, 31), [_h(1, "A", "INE001A01011", 12, 120)])
    s2c = _snap(date(2026, 10, 31), [_h(1, "A", "INE001A01011", 5, 50)])            # scheme 2 has no Sep portfolio
    prev = [rollup.SchemeMonth(1, "S1", "A", "", s1p), rollup.SchemeMonth(2, "S2", "A", "", None)]
    cur = [rollup.SchemeMonth(1, "S1", "A", "", s1c), rollup.SchemeMonth(2, "S2", "A", "", s2c)]
    hold, tot = rollup.combined_holdings(cur)
    assert hold[0]["mv_lakh"] == 170 and hold[0]["quantity"] == 170 and len(hold[0]["schemes"]) == 2
    assert tot["net_assets_lakh"] == 2000 and round(hold[0]["pct_of_nav"], 6) == 8.5
    ch, left_out = rollup.combined_changes(prev, cur)
    assert ch[0]["action"] == "Added" and ch[0]["qty_prev"] == 100 and ch[0]["qty_cur"] == 120   # S2 not counted as a buy
    assert left_out == ["S2"]


def test_overlap_matrix_on_equity_sleeve():
    from mflens import rollup
    a = _snap(date(2026, 10, 31), [_h(1, "X", "INE001A01011", 40), _h(2, "Y", "INE002A01011", 40), _h(3, "C", None, 20, typ="cash_treps")])
    b = _snap(date(2026, 10, 31), [_h(1, "X", "INE001A01011", 90), _h(2, "Z", "INE003A01011", 10)])
    names, m = rollup.overlap_matrix([rollup.SchemeMonth(1, "A", "A", "", a), rollup.SchemeMonth(2, "B", "A", "", b)])
    assert names == ["A", "B"] and m[0][0] == 100 and m[0][1] == m[1][0] == 50      # min(50, 90) on X
