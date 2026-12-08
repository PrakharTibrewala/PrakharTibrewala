"""Phase 2 AMC roll-up: one AMC's in-scope schemes combined for a month (data layer, no formatting).

Rules (D-30):
* Schemes = live, open-ended schemes of the AMC in the chosen scope tiers (default A+B). A scheme with no reconciled
  portfolio for the month is listed as missing and left out of every total; nothing is carried over.
* Combined figures are sums of rupee market values (₹ lakh in the files, shown as ₹ cr). Weights are shares of the
  combined net assets of the schemes included. Rows without a market value are counted and reported, never estimated.
* Month-on-month uses only schemes reconciled in *both* months, so a scheme dropping in or out of the data never shows
  up as buying or selling. Direction comes from total shares held.
* Overlap between two schemes = sum over common ISINs of min(weight_a, weight_b), weights normalised to each scheme's
  equity sleeve (0–100%).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import brief


@dataclass
class SchemeMonth:
    scheme_id: int
    name: str
    tier: str
    category: str
    snap: brief.Snapshot | None


def schemes(conn, amc: str, tiers: list[str]) -> tuple[dict, list[dict]]:
    a = conn.execute("SELECT amc_id, amfi_name, short_code FROM amc WHERE short_code=%s", (amc,)).fetchone()
    if not a:
        raise ValueError(f"unknown AMC short code {amc!r}")
    rows = conn.execute("""SELECT scheme_id, scheme_name, scope_tier, COALESCE(category_raw, category_canonical) AS category
                           FROM scheme WHERE amc_id=%s AND is_live AND scheme_type='Open Ended' AND scope_tier = ANY(%s)
                           ORDER BY scheme_name""", (a["amc_id"], tiers)).fetchall()
    return dict(a), [dict(r) for r in rows]


def load_month(conn, scheme_rows: list[dict], as_of: date) -> list[SchemeMonth]:
    return [SchemeMonth(r["scheme_id"], r["scheme_name"], r["scope_tier"], r["category"],
                        brief.load_snapshot(conn, r["scheme_id"], as_of)) for r in scheme_rows]


def latest_month(conn, scheme_rows: list[dict]) -> date | None:
    ids = [r["scheme_id"] for r in scheme_rows]
    r = conn.execute("SELECT MAX(as_of_date) d FROM v_portfolio WHERE scheme_id = ANY(%s)", (ids,)).fetchone()
    return r["d"]


def combined_holdings(sms: list[SchemeMonth]) -> tuple[list[dict], dict]:
    """Equity across schemes, per ISIN: ₹ lakh, shares, schemes holding, largest holder. Also totals."""
    agg: dict[str, dict] = {}
    no_mv = 0
    nav = sum(sm.snap.net_assets_lakh or 0 for sm in sms if sm.snap)
    for sm in sms:
        if not sm.snap:
            continue
        for k, h in brief.by_isin(sm.snap.equity).items():
            if h["market_value_lakh"] is None:
                no_mv += 1
                continue
            a = agg.setdefault(k, {"isin": h["isin"], "name": h["name"], "industry": h["industry"], "mv_lakh": 0.0,
                                   "quantity": 0.0, "schemes": [], "top_scheme": None, "top_mv": None})
            a["mv_lakh"] += h["market_value_lakh"]
            a["quantity"] = None if a["quantity"] is None or h["quantity"] is None else a["quantity"] + h["quantity"]
            a["schemes"].append((sm.name, h["market_value_lakh"], h["pct_nav"]))
            if a["top_mv"] is None or h["market_value_lakh"] > a["top_mv"]:
                a["top_scheme"], a["top_mv"] = sm.name, h["market_value_lakh"]
    out = sorted(agg.values(), key=lambda a: -a["mv_lakh"])
    eq_total = sum(a["mv_lakh"] for a in out)
    for a in out:
        a["pct_of_nav"] = a["mv_lakh"] / nav * 100 if nav else None
        a["pct_of_equity"] = a["mv_lakh"] / eq_total * 100 if eq_total else None
    return out, {"net_assets_lakh": nav, "equity_lakh": eq_total, "rows_without_value": no_mv,
                 "schemes_in": sum(1 for sm in sms if sm.snap), "schemes_missing": sum(1 for sm in sms if not sm.snap)}


def mix_by_value(conn, sms: list[SchemeMonth], key: str) -> list[tuple[str, float, float]]:
    """(label, ₹ lakh, % of combined equity) by sector ('sector') or AMFI cap bucket ('cap')."""
    import re
    agg: dict[str, float] = {}
    for sm in sms:
        if not sm.snap:
            continue
        if key == "cap":
            period = brief.cap_list_for(conn, sm.snap.as_of)
            isins = sorted({h["isin"] for h in sm.snap.equity if h["isin"]})
            bucket = {r["isin"]: r["bucket"] for r in conn.execute(
                "SELECT isin, bucket FROM security_cap_bucket WHERE period_end=%s AND isin = ANY(%s)", (period, isins))} if period else {}
        for h in sm.snap.equity:
            if h["market_value_lakh"] is None:
                continue
            if key == "cap":
                k = bucket.get(h["isin"]) or "Not on AMFI list"
            else:
                k = re.sub(r"[\s#*^@$]+$", "", h["industry_or_rating"] or "") or "Not stated in file"
            agg[k] = agg.get(k, 0.0) + h["market_value_lakh"]
    tot = sum(agg.values())
    order = {"Large Cap": 0, "Mid Cap": 1, "Small Cap": 2, "Not on AMFI list": 3}
    items = sorted(agg.items(), key=(lambda x: order.get(x[0], 9)) if key == "cap" else (lambda x: -x[1]))
    return [(k, v, v / tot * 100 if tot else 0.0) for k, v in items]


def combined_changes(prev: list[SchemeMonth], cur: list[SchemeMonth]) -> tuple[list[dict], list[str]]:
    """Per ISIN change in total shares across schemes reconciled in both months."""
    both = {sm.scheme_id for sm in prev if sm.snap} & {sm.scheme_id for sm in cur if sm.snap}
    p = [sm for sm in prev if sm.scheme_id in both]
    c = [sm for sm in cur if sm.scheme_id in both]
    hp, _ = combined_holdings(p)
    hc, _ = combined_holdings(c)
    a = {(x["isin"] or x["name"]): x for x in hp}
    b = {(x["isin"] or x["name"]): x for x in hc}
    out = []
    for k in set(a) | set(b):
        x, y = a.get(k), b.get(k)
        base = y or x
        r = {"isin": base["isin"], "name": base["name"], "industry": base["industry"],
             "qty_prev": x["quantity"] if x else None, "qty_cur": y["quantity"] if y else None,
             "mv_prev_lakh": x["mv_lakh"] if x else 0.0, "mv_cur_lakh": y["mv_lakh"] if y else 0.0,
             "schemes_prev": len(x["schemes"]) if x else 0, "schemes_cur": len(y["schemes"]) if y else 0,
             "basis": "shares"}
        if not x:
            r["action"] = "New to AMC"
        elif not y:
            r["action"] = "Exited by AMC"
        elif r["qty_prev"] is not None and r["qty_cur"] is not None:
            d = r["qty_cur"] - r["qty_prev"]
            r["action"] = "Added" if d > 0 else "Trimmed" if d < 0 else "Unchanged"
            r["qty_change_pct"] = d / r["qty_prev"] * 100 if r["qty_prev"] else None
        else:
            r["basis"] = "value (shares not disclosed)"
            dv = r["mv_cur_lakh"] - r["mv_prev_lakh"]
            r["action"] = "Added" if dv > 0 else "Trimmed" if dv < 0 else "Unchanged"
        out.append(r)
    out = brief.pair_isin_changes(out, "New to AMC", "Exited by AMC", ("mv_prev_lakh", "qty_prev", "schemes_prev"))
    rank = {"New to AMC": 0, "Added": 1, "Trimmed": 2, "Exited by AMC": 3, "ISIN changed": 4, "Unchanged": 5}
    out.sort(key=lambda r: (rank[r["action"]], -abs(r["mv_cur_lakh"] - r["mv_prev_lakh"])))
    left_out = sorted({sm.name for sm in prev + cur if sm.scheme_id not in both})
    return out, left_out


def overlap_matrix(sms: list[SchemeMonth]) -> tuple[list[str], list[list[float | None]]]:
    ws = []
    for sm in sms:
        if not sm.snap:
            continue
        agg = brief.by_isin(sm.snap.equity)
        tot = sum(a["pct_nav"] or 0 for a in agg.values())
        if tot <= 0:
            continue
        ws.append((sm.name, {k: (a["pct_nav"] or 0) / tot * 100 for k, a in agg.items()}))
    names = [n for n, _ in ws]
    m = [[sum(min(wa[k], wb[k]) for k in wa.keys() & wb.keys()) for _, wb in ws] for _, wa in ws]
    return names, m
