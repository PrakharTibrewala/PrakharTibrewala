"""Phase 2 Meeting Brief: scheme profile, concentration, month-on-month changes (data layer, no formatting).

Rules (same as Phase 1):
* Only reconciled snapshots (`v_portfolio`, recon_status='pass') are used. A month without one is reported as
  missing, never filled from a neighbouring month.
* Every figure is a sum of holding rows that each keep raw file + sheet + source row.
* Sector = the industry the AMC prints on the row (`industry_or_rating`); security_master has no sector yet.
* Market-cap bucket = AMFI's half-yearly list with the latest period_end on or before the portfolio date (D-29);
  an equity ISIN that is not on that list is "Not on AMFI list" (e.g. foreign shares), never guessed.
* Equity = rows typed `equity` (derivatives, REITs/InvITs, MF units are shown separately in the asset mix).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

ASSET_ORDER = ["equity", "derivative", "debt", "money_market", "reit_invit", "mf_units", "commodity",
               "cash_treps", "net_current_assets", "other"]
ASSET_LABEL = {"equity": "Equity", "derivative": "Derivatives (net)", "debt": "Debt", "money_market": "Money market",
               "reit_invit": "REITs / InvITs", "mf_units": "Mutual fund units", "commodity": "Commodities",
               "cash_treps": "Cash / TREPS", "net_current_assets": "Net current assets", "other": "Other"}


@dataclass
class Snapshot:
    snapshot_id: int
    as_of: date
    net_assets_lakh: float | None
    reported_total_pct: float | None
    sheet: str
    file: str
    source_url: str | None
    parser_version: str
    holdings: list[dict] = field(default_factory=list)

    @property
    def equity(self) -> list[dict]:
        return [h for h in self.holdings if h["instrument_type"] == "equity"]


def scheme_row(conn, scheme_id: int) -> dict:
    r = conn.execute("""SELECT s.*, a.amfi_name AS amc_name, a.short_code FROM scheme s JOIN amc a USING (amc_id)
                        WHERE s.scheme_id=%s""", (scheme_id,)).fetchone()
    if not r:
        raise ValueError(f"scheme_id {scheme_id} not found")
    return dict(r)


def month_ends_to(as_of: date, n: int) -> list[date]:
    """The n month-ends ending at as_of (inclusive), oldest first."""
    from .dates import month_end
    y, m, out = as_of.year, as_of.month, []
    while len(out) < n:
        out.append(month_end(y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return sorted(out)


def months_available(conn, scheme_id: int) -> list[date]:
    return [r["as_of_date"] for r in conn.execute(
        "SELECT as_of_date FROM v_portfolio WHERE scheme_id=%s ORDER BY as_of_date", (scheme_id,))]


def load_snapshot(conn, scheme_id: int, as_of: date) -> Snapshot | None:
    p = conn.execute("""SELECT v.*, rf.original_name, rf.source_url, rf.parent_raw_file_id,
                               (SELECT source_url FROM raw_file WHERE raw_file_id = rf.parent_raw_file_id) AS parent_url,
                               (SELECT original_name FROM raw_file WHERE raw_file_id = rf.parent_raw_file_id) AS parent_name
                        FROM v_portfolio v JOIN raw_file rf USING (raw_file_id)
                        WHERE v.scheme_id=%s AND v.as_of_date=%s""", (scheme_id, as_of)).fetchone()
    if not p:
        return None
    file = p["original_name"] if not p["parent_name"] else f"{p['parent_name']} > {p['original_name']}"
    hs = conn.execute("""SELECT h.source_row, h.section, h.instrument_type, h.instrument_name, h.isin, h.industry_or_rating,
                                h.quantity, h.market_value_lakh, h.pct_nav
                         FROM holding h WHERE h.snapshot_id=%s ORDER BY h.source_row""", (p["snapshot_id"],)).fetchall()
    return Snapshot(p["snapshot_id"], p["as_of_date"], _f(p["reported_net_assets_lakh"]), _f(p["reported_total_pct"]),
                    p["sheet_name"], file, p["source_url"] or p["parent_url"], p["parser_version"],
                    [{k: (_f(v) if k in ("quantity", "market_value_lakh", "pct_nav") else v) for k, v in dict(h).items()}
                     for h in hs])


def _f(v):
    return None if v is None else float(v)


def asset_mix(s: Snapshot) -> list[tuple[str, float, int]]:
    """(label, % of NAV, rows) in a fixed order; only types present."""
    out = []
    for t in ASSET_ORDER:
        rows = [h for h in s.holdings if h["instrument_type"] == t]
        if rows:
            out.append((ASSET_LABEL[t], sum(h["pct_nav"] or 0 for h in rows), len(rows)))
    return out


def by_isin(rows: list[dict]) -> dict[str, dict]:
    """Equity rows aggregated per ISIN (a company can appear twice, e.g. fully and partly paid lines kept apart by
    ISIN; same-ISIN lines are summed). Rows without an ISIN are keyed by name."""
    out: dict[str, dict] = {}
    for h in rows:
        k = h["isin"] or f"name:{h['instrument_name']}"
        a = out.setdefault(k, {"isin": h["isin"], "name": h["instrument_name"], "industry": h["industry_or_rating"],
                               "quantity": 0.0, "market_value_lakh": 0.0, "pct_nav": 0.0, "rows": []})
        for f in ("quantity", "market_value_lakh", "pct_nav"):
            if h[f] is None:
                a[f] = None if f == "quantity" else a[f]
            elif a[f] is not None:
                a[f] += h[f]
        a["rows"].append(h["source_row"])
    return out


def concentration(s: Snapshot) -> dict:
    eq = sorted(by_isin(s.equity).values(), key=lambda a: -(a["pct_nav"] or 0))
    w = [a["pct_nav"] or 0 for a in eq]
    tot = sum(w)
    return {"stocks": len(eq), "equity_pct": tot,
            "top5_pct": sum(w[:5]), "top10_pct": sum(w[:10]),
            "top10_share_of_equity": (sum(w[:10]) / tot * 100) if tot else None,
            # HHI on weights normalised to the equity sleeve (10,000 = one stock); effective N = 10,000 / HHI
            "hhi": sum((x / tot * 100) ** 2 for x in w) if tot else None,
            "effective_n": (10000 / sum((x / tot * 100) ** 2 for x in w)) if tot else None,
            "largest_name": eq[0]["name"] if eq else None, "largest_pct": w[0] if w else None}


def sector_mix(s: Snapshot) -> list[tuple[str, float, int]]:
    agg: dict[str, list] = {}
    for h in s.equity:
        # footnote markers the AMC appends ("Movies & Entertainment ##") are not part of the industry name
        k = re.sub(r"[\s#*^@$]+$", "", h["industry_or_rating"] or "") or "Not stated in file"
        a = agg.setdefault(k, [0.0, 0])
        a[0] += h["pct_nav"] or 0
        a[1] += 1
    return sorted(((k, v[0], v[1]) for k, v in agg.items()), key=lambda x: -x[1])


def cap_list_for(conn, as_of: date) -> date | None:
    r = conn.execute("SELECT MAX(period_end) d FROM security_cap_bucket WHERE period_end <= %s", (as_of,)).fetchone()
    return r["d"]


def cap_mix(conn, s: Snapshot) -> tuple[date | None, list[tuple[str, float, int]]]:
    period = cap_list_for(conn, s.as_of)
    isins = sorted({h["isin"] for h in s.equity if h["isin"]})
    bucket = {}
    if period and isins:
        bucket = {r["isin"]: r["bucket"] for r in conn.execute(
            "SELECT isin, bucket FROM security_cap_bucket WHERE period_end=%s AND isin = ANY(%s)", (period, isins))}
    agg: dict[str, list] = {}
    for h in s.equity:
        k = bucket.get(h["isin"]) or "Not on AMFI list"
        a = agg.setdefault(k, [0.0, 0])
        a[0] += h["pct_nav"] or 0
        a[1] += 1
    order = ["Large Cap", "Mid Cap", "Small Cap", "Not on AMFI list"]
    return period, [(k, agg[k][0], agg[k][1]) for k in order if k in agg]


def changes(prev: Snapshot, cur: Snapshot) -> list[dict]:
    """Equity changes between two months, per ISIN. Direction comes from the share count (weights also move with
    price); where a quantity is missing on either side the action is decided from the weight and says so."""
    a, b = by_isin(prev.equity), by_isin(cur.equity)
    out = []
    for k in sorted(set(a) | set(b)):
        p, c = a.get(k), b.get(k)
        base = c or p
        row = {"isin": base["isin"], "name": base["name"], "industry": base["industry"],
               "qty_prev": p["quantity"] if p else None, "qty_cur": c["quantity"] if c else None,
               "pct_prev": p["pct_nav"] if p else 0.0, "pct_cur": c["pct_nav"] if c else 0.0,
               "rows_prev": p["rows"] if p else [], "rows_cur": c["rows"] if c else [], "basis": "quantity"}
        row["pct_change"] = row["pct_cur"] - row["pct_prev"]
        if not p:
            row["action"] = "New"
        elif not c:
            row["action"] = "Exit"
        elif row["qty_prev"] is not None and row["qty_cur"] is not None:
            d = row["qty_cur"] - row["qty_prev"]
            row["action"] = "Added" if d > 0 else "Trimmed" if d < 0 else "Unchanged"
            row["qty_change_pct"] = (d / row["qty_prev"] * 100) if row["qty_prev"] else None
        else:
            row["basis"] = "weight (quantity not disclosed)"
            row["action"] = "Added" if row["pct_change"] > 0 else "Trimmed" if row["pct_change"] < 0 else "Unchanged"
        out.append(row)
    out = pair_isin_changes(out, "New", "Exit", ("pct_prev", "rows_prev", "qty_prev"))
    rank = {"New": 0, "Added": 1, "Trimmed": 2, "Exit": 3, "ISIN changed": 4, "Unchanged": 5}
    out.sort(key=lambda r: (rank[r["action"]], -abs(r["pct_change"])))
    return out


def pair_isin_changes(rows: list[dict], new: str, exit_: str, carry: tuple[str, ...]) -> list[dict]:
    """An exit and a new entry with the same Indian issuer + equity series (first 9 ISIN characters, 'INExxxx01') are
    one holding whose ISIN changed (face-value split, etc.), not a sale and a purchase. They become one row,
    action 'ISIN changed', compared by value only (share counts are not comparable across a split). Only a unique
    one-to-one pair is merged."""
    exits = [r for r in rows if r["action"] == exit_ and (r["isin"] or "")[:2] == "IN" and (r["isin"] or "")[7:9] == "01"]
    news = [r for r in rows if r["action"] == new and (r["isin"] or "")[:2] == "IN" and (r["isin"] or "")[7:9] == "01"]
    drop = set()
    for e in exits:
        m = [n for n in news if n["isin"][:9] == e["isin"][:9]]
        if len(m) == 1 and sum(1 for x in exits if x["isin"][:9] == e["isin"][:9]) == 1:
            n = m[0]
            for k in carry:
                n[k] = e[k]
            n["action"] = "ISIN changed"
            n["basis"] = f"value; ISIN {e['isin']} → {n['isin']} (shares not comparable)"
            n.pop("qty_change_pct", None)
            if "pct_cur" in n:
                n["pct_change"] = n["pct_cur"] - n["pct_prev"]
            drop.add(id(e))
    return [r for r in rows if id(r) not in drop]


def trend(conn, scheme_id: int, months: list[date]) -> list[dict]:
    out = []
    for m in months:
        s = load_snapshot(conn, scheme_id, m)
        if not s:
            out.append({"as_of": m, "missing": True})
            continue
        c = concentration(s)
        mix = {lbl: pct for lbl, pct, _ in asset_mix(s)}
        out.append({"as_of": m, "missing": False, "net_assets_cr": s.net_assets_lakh / 100 if s.net_assets_lakh else None,
                    "stocks": c["stocks"], "equity_pct": c["equity_pct"], "top10_pct": c["top10_pct"],
                    "effective_n": c["effective_n"], "cash_pct": mix.get("Cash / TREPS", 0.0) + mix.get("Net current assets", 0.0)
                    + mix.get("Money market", 0.0), "file": s.file, "sheet": s.sheet})
    return out
