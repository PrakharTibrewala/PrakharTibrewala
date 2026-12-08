"""Write a scheme Meeting Brief workbook (Brief / Changes / Holdings / Trend / Sources)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import brief

H = Font(bold=True, color="FFFFFF")
HFILL = PatternFill("solid", fgColor="1F3864")
SEC = Font(bold=True, size=12, color="1F3864")
TITLE = Font(bold=True, size=14)
NOTE = Font(italic=True, size=9, color="666666")
PCT = '0.00"%"'
PCT_SIGNED = '+0.00"%";-0.00"%";0.00"%"'
NUM = '#,##0'
NUM2 = '#,##0.00'
NOT_LOADED = "not loaded yet"


def _table(ws, r, headers, rows, fmts=None, c0=1):
    for j, h in enumerate(headers):
        cell = ws.cell(r, c0 + j, h)
        cell.font, cell.fill = H, HFILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i, row in enumerate(rows, 1):
        for j, v in enumerate(row):
            cell = ws.cell(r + i, c0 + j, v)
            if fmts and fmts[j] and isinstance(v, (int, float)):
                cell.number_format = fmts[j]
    return r + len(rows) + 2


def _widths(ws, widths):
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w


def write(conn, scheme_id: int, as_of: date | None, out_dir: Path) -> Path:
    sch = brief.scheme_row(conn, scheme_id)
    months = brief.months_available(conn, scheme_id)
    if not months:
        raise ValueError(f"no reconciled portfolio for scheme {scheme_id}")
    as_of = as_of or months[-1]
    cur = brief.load_snapshot(conn, scheme_id, as_of)
    if not cur:
        raise ValueError(f"no reconciled portfolio for scheme {scheme_id} on {as_of}; available: {months}")
    earlier = [m for m in months if m < as_of]
    prev = brief.load_snapshot(conn, scheme_id, earlier[-1]) if earlier else None
    window = brief.month_ends_to(as_of, 12)

    wb = Workbook()
    ws = wb.active
    ws.title = "Brief"
    _widths(ws, [34, 16, 12, 12, 4, 34, 14, 10, 12])

    # --- header
    ws["A1"] = sch["scheme_name"]
    ws["A1"].font = TITLE
    info = [("AMC", sch["amc_name"]), ("Category (AMFI)", sch["category_raw"] or sch["category_canonical"]),
            ("Scope tier", sch["scope_tier"]), ("Launch date", sch["launch_date"]),
            ("Benchmark", sch["benchmark"] or NOT_LOADED), ("Fund manager(s)", NOT_LOADED),
            ("Portfolio as of", cur.as_of),
            ("Net assets (₹ cr)", round(cur.net_assets_lakh / 100, 2) if cur.net_assets_lakh else "not printed in file"),
            ("Compared with", prev.as_of if prev else "no earlier reconciled month"),
            ("Source", f"{cur.file} · sheet {cur.sheet}")]
    for i, (k, v) in enumerate(info, 3):
        ws.cell(i, 1, k).font = Font(bold=True)
        c = ws.cell(i, 2, v)
        if isinstance(v, date):
            c.number_format = "dd-mmm-yyyy"
        elif isinstance(v, float):
            c.number_format = NUM2
    r = 3 + len(info) + 1

    # --- left column: asset mix, concentration, market cap
    ws.cell(r, 1, "Asset mix").font = SEC
    mix = brief.asset_mix(cur)
    rl = _table(ws, r + 1, ["Asset type", "% of NAV", "Rows"], [list(x) for x in mix] +
                [["Total", sum(x[1] for x in mix), sum(x[2] for x in mix)]], [None, PCT, NUM])
    ws.cell(rl - 1, 1, f"Printed total in file: {cur.reported_total_pct:.2f}%" if cur.reported_total_pct is not None else "").font = NOTE

    if (sch["category_raw"] or "").lower().find("hybrid") >= 0 or any(h["instrument_type"] == "derivative" for h in cur.holdings):
        ws.cell(rl - 1, 3, "Equity is gross. Hedges some AMCs print after the grand total are not loaded yet.").font = NOTE
    con = brief.concentration(cur)
    ws.cell(rl, 1, "Concentration (equity)").font = SEC
    rl = _table(ws, rl + 1, ["Measure", "Value"], [
        ["Stocks held", con["stocks"]], ["Equity % of NAV", con["equity_pct"]],
        ["Top 5 % of NAV", con["top5_pct"]], ["Top 10 % of NAV", con["top10_pct"]],
        ["Top 10 share of equity", con["top10_share_of_equity"]],
        ["Largest position", f"{con['largest_name']} ({con['largest_pct']:.2f}%)" if con["largest_name"] else None],
        ["HHI (equity sleeve, 0–10,000)", round(con["hhi"]) if con["hhi"] else None],
        ["Effective number of stocks", round(con["effective_n"], 1) if con["effective_n"] else None]],
        [None, None])
    for rr in range(rl - 8, rl - 4):
        ws.cell(rr, 2).number_format = PCT
    ws.cell(rl - 6, 2).number_format = PCT

    period, caps = brief.cap_mix(conn, cur)
    ws.cell(rl, 1, "Market cap (equity)").font = SEC
    rl = _table(ws, rl + 1, ["Bucket", "% of NAV", "Stocks"], [list(x) for x in caps], [None, PCT, NUM])
    ws.cell(rl - 1, 1, f"AMFI list for period ending {period:%d-%b-%Y} (latest on or before the portfolio date)"
            if period else "No AMFI cap list on or before this date").font = NOTE

    # --- right column: top 10, sectors
    rr = r
    ws.cell(rr, 6, "Top 10 equity holdings").font = SEC
    eq = sorted(brief.by_isin(cur.equity).values(), key=lambda a: -(a["pct_nav"] or 0))[:10]
    pmap = brief.by_isin(prev.equity) if prev else {}
    top = []
    for a in eq:
        k = a["isin"] or f"name:{a['name']}"
        p = pmap.get(k)
        top.append([a["name"], a["industry"], a["pct_nav"],
                    (a["pct_nav"] - p["pct_nav"]) if p else ("New" if prev else None), a["isin"]])
    rr = _table(ws, rr + 1, ["Company", "Industry (as printed)", "% NAV", "Δ vs prev", "ISIN"], top,
                [None, None, PCT, PCT_SIGNED, None], c0=6)
    ws.cell(rr, 6, "Sector mix (industry as printed by the AMC)").font = SEC
    sec = brief.sector_mix(cur)
    rest = sec[12:]
    rows = [list(x) for x in sec[:12]] + ([["Other industries", sum(x[1] for x in rest), sum(x[2] for x in rest)]] if rest else [])
    rr = _table(ws, rr + 1, ["Industry", "% NAV", "Stocks"], rows, [None, PCT, NUM], c0=6)

    # --- changes summary
    ch = brief.changes(prev, cur) if prev else []
    r2 = max(rl, rr)
    ws.cell(r2, 1, f"Month-on-month: {prev.as_of:%b-%Y} → {cur.as_of:%b-%Y}" if prev else "Month-on-month: no earlier month").font = SEC
    if ch:
        cnt = {a: sum(1 for c in ch if c["action"] == a) for a in ("New", "Added", "Trimmed", "Exit", "ISIN changed", "Unchanged")}
        r2 = _table(ws, r2 + 1, list(cnt), [list(cnt.values())], [NUM] * 6)
        buys = sorted([c for c in ch if c["action"] in ("New", "Added")], key=lambda c: -c["pct_change"])[:8]
        sells = sorted([c for c in ch if c["action"] in ("Exit", "Trimmed")], key=lambda c: c["pct_change"])[:8]
        rb = _table(ws, r2, ["Biggest buys", "Action", "Δ % NAV"], [[c["name"], c["action"], c["pct_change"]] for c in buys],
                    [None, None, PCT_SIGNED])
        rs = _table(ws, r2, ["Biggest sells", "Action", "Δ % NAV"], [[c["name"], c["action"], c["pct_change"]] for c in sells],
                    [None, None, PCT_SIGNED], c0=6)
        r2 = max(rb, rs)
        ws.cell(r2 - 1, 1, "Action is decided from the share count; Δ % NAV also moves with price. Full list: Changes sheet.").font = NOTE
    ws.freeze_panes = "A3"

    # --- Changes
    wc = wb.create_sheet("Changes")
    _widths(wc, [36, 26, 14, 10, 16, 16, 12, 10, 10, 10, 18, 12, 12])
    if ch:
        _table(wc, 1, ["Company", "Industry", "ISIN", "Action", f"Shares {prev.as_of:%b-%y}", f"Shares {cur.as_of:%b-%y}",
                       "Shares Δ %", f"% NAV {prev.as_of:%b-%y}", f"% NAV {cur.as_of:%b-%y}", "Δ % NAV", "Decided from",
                       f"Rows {prev.as_of:%b-%y}", f"Rows {cur.as_of:%b-%y}"],
               [[c["name"], c["industry"], c["isin"], c["action"], c["qty_prev"], c["qty_cur"], c.get("qty_change_pct"),
                 c["pct_prev"], c["pct_cur"], c["pct_change"], c["basis"], ",".join(map(str, c["rows_prev"])),
                 ",".join(map(str, c["rows_cur"]))] for c in ch],
               [None, None, None, None, NUM, NUM, '+0.0"%";-0.0"%"', PCT, PCT, PCT_SIGNED, None, None, None])
        wc.freeze_panes = "B2"
    else:
        wc["A1"] = "No earlier reconciled month to compare with."

    # --- Holdings (every row as loaded, with its source row)
    wh = wb.create_sheet("Holdings")
    _widths(wh, [8, 40, 14, 28, 16, 16, 16, 10, 40])
    _table(wh, 1, ["Row", "Instrument", "ISIN", "Industry / rating", "Type", "Quantity", "Market value (₹ lakh)", "% NAV", "Section"],
           [[h["source_row"], h["instrument_name"], h["isin"], h["industry_or_rating"], h["instrument_type"], h["quantity"],
             h["market_value_lakh"], h["pct_nav"], h["section"]] for h in cur.holdings],
           [None, None, None, None, None, NUM, NUM2, PCT, None])
    wh.freeze_panes = "C2"

    # --- Trend (12 months to as_of)
    wt = wb.create_sheet("Trend")
    _widths(wt, [12, 16, 10, 12, 12, 14, 12, 44, 12])
    tr = brief.trend(conn, scheme_id, window)
    _table(wt, 1, ["Month", "Net assets (₹ cr)", "Stocks", "Equity %", "Top 10 %", "Effective N", "Cash-like %", "File", "Sheet"],
           [[t["as_of"], "missing: no reconciled portfolio (see QA)", None, None, None, None, None, None, None] if t["missing"] else
            [t["as_of"], t["net_assets_cr"], t["stocks"], t["equity_pct"], t["top10_pct"],
             round(t["effective_n"], 1) if t["effective_n"] else None, t["cash_pct"], t["file"], t["sheet"]] for t in tr],
           [None, NUM2, NUM, PCT, PCT, None, PCT, None, None])
    for i in range(2, len(tr) + 2):
        wt.cell(i, 1).number_format = "mmm-yyyy"
    wt.cell(len(tr) + 3, 1, "Cash-like = Cash/TREPS + net current assets + money market.").font = NOTE

    # --- Sources
    wsrc = wb.create_sheet("Sources")
    _widths(wsrc, [12, 50, 14, 70, 14, 12])
    srows = []
    for m in [m for m in months if m in window]:
        s = brief.load_snapshot(conn, scheme_id, m)
        srows.append([m, s.file, s.sheet, s.source_url, s.parser_version, s.snapshot_id])
    _table(wsrc, 1, ["Month", "File", "Sheet", "Downloaded from", "Parser", "Snapshot id"], srows)
    for i in range(2, len(srows) + 2):
        wsrc.cell(i, 1).number_format = "mmm-yyyy"
    n = len(srows) + 3
    for line in ["Every figure in this workbook is a sum of the holding rows listed on the Holdings sheet; 'Row' is the row in",
                 "the AMC's own sheet. Only months whose portfolio passed reconciliation are used; others are shown as missing.",
                 "Sector = industry as printed by the AMC. Market cap = AMFI half-yearly list (latest on or before the date).",
                 f"Generated {date.today():%d-%b-%Y} by mflens."]:
        wsrc.cell(n, 1, line).font = NOTE
        n += 1

    out_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch_ if ch_.isalnum() else "_" for ch_ in sch["scheme_name"])[:60].strip("_")
    path = out_dir / f"Brief_{safe}_{cur.as_of:%Y-%m}.xlsx"
    wb.save(path)
    return path

