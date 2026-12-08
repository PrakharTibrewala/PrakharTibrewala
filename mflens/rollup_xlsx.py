"""Write an AMC roll-up workbook (Summary / Holdings / Changes / Overlap / Schemes)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font

from . import brief, rollup
from .brief_xlsx import NOTE, NUM, NUM2, PCT, PCT_SIGNED, SEC, TITLE, _table, _widths
from .dates import month_end


def _cr(lakh):
    return None if lakh is None else lakh / 100


def write(conn, amc: str, as_of: date | None, out_dir: Path, tiers: list[str]) -> Path:
    a, rows = rollup.schemes(conn, amc, tiers)
    if not rows:
        raise ValueError(f"{amc}: no live open-ended schemes in tiers {tiers}")
    as_of = as_of or rollup.latest_month(conn, rows)
    if not as_of:
        raise ValueError(f"{amc}: no reconciled portfolios")
    prev_me = month_end(as_of.year - (as_of.month == 1), 12 if as_of.month == 1 else as_of.month - 1)
    cur = rollup.load_month(conn, rows, as_of)
    prev = rollup.load_month(conn, rows, prev_me)
    hold, tot = rollup.combined_holdings(cur)
    ch, left_out = rollup.combined_changes(prev, cur)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    _widths(ws, [44, 14, 14, 12, 10, 4, 34, 14, 12, 12])
    ws["A1"] = f"{a['amfi_name']} · roll-up"
    ws["A1"].font = TITLE
    info = [("Portfolio month", as_of), ("Scope tiers", "+".join(tiers)),
            ("Schemes included", f"{tot['schemes_in']} of {len(rows)} (missing schemes are listed on the Schemes sheet and left out of all totals)"),
            ("Combined net assets (₹ cr)", _cr(tot["net_assets_lakh"])), ("Combined equity (₹ cr)", _cr(tot["equity_lakh"])),
            ("Equity % of combined net assets", tot["equity_lakh"] / tot["net_assets_lakh"] * 100 if tot["net_assets_lakh"] else None),
            ("Distinct stocks held", len(hold))]
    for i, (k, v) in enumerate(info, 3):
        ws.cell(i, 1, k).font = Font(bold=True)
        c = ws.cell(i, 2, v)
        c.number_format = "dd-mmm-yyyy" if isinstance(v, date) else PCT if "%" in k else NUM2
    r = 3 + len(info)
    if tot["rows_without_value"]:
        ws.cell(r, 1, f"{tot['rows_without_value']} equity lines have no market value in the file and are left out of the sums.").font = NOTE
    r += 1

    # top combined holdings (right) and mixes (left)
    ws.cell(r, 7, "Largest combined equity holdings").font = SEC
    rr = _table(ws, r + 1, ["Company", "₹ cr", "% of net assets", "Schemes"],
                [[h["name"], _cr(h["mv_lakh"]), h["pct_of_nav"], len(h["schemes"])] for h in hold[:15]],
                [None, NUM2, PCT, NUM], c0=7)
    ws.cell(r, 1, "Market cap (combined equity, by value)").font = SEC
    rl = _table(ws, r + 1, ["Bucket", "₹ cr", "% of equity"],
                [[k, _cr(v), p] for k, v, p in rollup.mix_by_value(conn, cur, "cap")], [None, NUM2, PCT])
    ws.cell(rl, 1, "Sector (industry as printed, by value)").font = SEC
    sec = rollup.mix_by_value(conn, cur, "sector")
    rest = sec[12:]
    rl = _table(ws, rl + 1, ["Industry", "₹ cr", "% of equity"],
                [[k, _cr(v), p] for k, v, p in sec[:12]] +
                ([["Other industries", _cr(sum(x[1] for x in rest)), sum(x[2] for x in rest)]] if rest else []),
                [None, NUM2, PCT])

    # changes summary
    r2 = max(rl, rr)
    ws.cell(r2, 1, f"Month-on-month across schemes: {prev_me:%b-%Y} → {as_of:%b-%Y}").font = SEC
    cnt = {k: sum(1 for c in ch if c["action"] == k) for k in ("New to AMC", "Added", "Trimmed", "Exited by AMC", "ISIN changed", "Unchanged")}
    r2 = _table(ws, r2 + 1, list(cnt), [list(cnt.values())], [NUM] * 6)
    dv = lambda c: _cr(c["mv_cur_lakh"] - c["mv_prev_lakh"])
    buys = sorted([c for c in ch if c["action"] in ("New to AMC", "Added")], key=lambda c: -(c["mv_cur_lakh"] - c["mv_prev_lakh"]))[:10]
    sells = sorted([c for c in ch if c["action"] in ("Exited by AMC", "Trimmed")], key=lambda c: c["mv_cur_lakh"] - c["mv_prev_lakh"])[:10]
    rb = _table(ws, r2, ["Biggest buys", "Action", "Δ ₹ cr"], [[c["name"], c["action"], dv(c)] for c in buys], [None, None, NUM2])
    rs = _table(ws, r2, ["Biggest sells", "Action", "Δ ₹ cr"], [[c["name"], c["action"], dv(c)] for c in sells], [None, None, NUM2], c0=7)
    r2 = max(rb, rs)
    notes = ["Buy/sell is decided from total shares across schemes; Δ ₹ cr also moves with price.",
             "Only schemes reconciled in both months are compared" + (f"; left out: {', '.join(left_out)}." if left_out else ".")]
    for n in notes:
        ws.cell(r2 - 1, 1, n).font = NOTE
        r2 += 1
    ws.freeze_panes = "A3"

    # Schemes sheet
    wsc = wb.create_sheet("Schemes")
    _widths(wsc, [48, 6, 36, 14, 10, 10, 10, 44, 12])
    srows = []
    for sm in cur:
        if not sm.snap:
            srows.append([sm.name, sm.tier, sm.category, "missing: no reconciled portfolio (see QA)", None, None, None, None, None])
            continue
        c = brief.concentration(sm.snap)
        srows.append([sm.name, sm.tier, sm.category, _cr(sm.snap.net_assets_lakh), c["equity_pct"], c["stocks"], c["top10_pct"],
                      sm.snap.file, sm.snap.sheet])
    _table(wsc, 1, ["Scheme", "Tier", "Category", "Net assets (₹ cr)", "Equity %", "Stocks", "Top 10 %", "File", "Sheet"],
           srows, [None, None, None, NUM2, PCT, NUM, PCT, None, None])
    wsc.freeze_panes = "B2"

    # Holdings sheet
    wh = wb.create_sheet("Holdings")
    _widths(wh, [40, 14, 28, 14, 16, 12, 12, 8, 44])
    _table(wh, 1, ["Company", "ISIN", "Industry", "₹ cr", "Shares", "% of net assets", "% of equity", "Schemes", "Largest holder"],
           [[h["name"], h["isin"], h["industry"], _cr(h["mv_lakh"]), h["quantity"], h["pct_of_nav"], h["pct_of_equity"],
             len(h["schemes"]), h["top_scheme"]] for h in hold],
           [None, None, None, NUM2, NUM, PCT, PCT, NUM, None])
    wh.freeze_panes = "B2"

    # Changes sheet
    wc = wb.create_sheet("Changes")
    _widths(wc, [40, 14, 26, 14, 16, 16, 10, 12, 12, 12, 9, 9, 22])
    _table(wc, 1, ["Company", "ISIN", "Industry", "Action", f"Shares {prev_me:%b-%y}", f"Shares {as_of:%b-%y}", "Shares Δ %",
                   f"₹ cr {prev_me:%b-%y}", f"₹ cr {as_of:%b-%y}", "Δ ₹ cr", f"Schemes {prev_me:%b-%y}",
                   f"Schemes {as_of:%b-%y}", "Decided from"],
           [[c["name"], c["isin"], c["industry"], c["action"], c["qty_prev"], c["qty_cur"], c.get("qty_change_pct"),
             _cr(c["mv_prev_lakh"]), _cr(c["mv_cur_lakh"]), dv(c), c["schemes_prev"], c["schemes_cur"], c["basis"]] for c in ch],
           [None, None, None, None, NUM, NUM, '+0.0"%";-0.0"%"', NUM2, NUM2, NUM2, NUM, NUM, None])
    wc.freeze_panes = "B2"

    # Overlap sheet
    wo = wb.create_sheet("Overlap")
    names, m = rollup.overlap_matrix(cur)
    wo.column_dimensions["A"].width = 44
    wo["A1"] = "Portfolio overlap (% of equity sleeve held in common: sum of the smaller weight in each shared stock)"
    wo["A1"].font = SEC
    for j, n in enumerate(names, 2):
        c = wo.cell(2, j, n)
        c.alignment = Alignment(text_rotation=90, vertical="bottom")
        c.font = Font(bold=True, size=9)
        wo.column_dimensions[c.column_letter].width = 5
    for i, n in enumerate(names):
        wo.cell(3 + i, 1, n).font = Font(bold=True, size=9)
        for j in range(len(names)):
            c = wo.cell(3 + i, 2 + j, round(m[i][j]))
            c.number_format = "0"
            c.font = Font(size=9)
    if names:
        last = wo.cell(2 + len(names), 1 + len(names)).coordinate
        wo.conditional_formatting.add(f"B3:{last}", ColorScaleRule(start_type="num", start_value=0, start_color="FFFFFF",
                                                                   end_type="num", end_value=100, end_color="1F3864"))
    wo.freeze_panes = "B3"

    note = wb.create_sheet("Notes")
    for i, line in enumerate([
            "Every combined figure is a sum of holding rows from the schemes' own reconciled portfolio files (Schemes sheet",
            "lists the file and sheet per scheme; `mflens brief <scheme>` gives each scheme's rows with source row numbers).",
            "Schemes without a reconciled portfolio for the month are listed as missing and left out of all totals.",
            "Sector = industry as printed by the AMC. Market cap = AMFI half-yearly list (latest on or before the date).",
            "Equity is gross; hedges some AMCs print after the grand total are not loaded yet.",
            f"Generated {date.today():%d-%b-%Y} by mflens."], 1):
        note.cell(i, 1, line).font = NOTE

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"Rollup_{a['short_code']}_{as_of:%Y-%m}.xlsx"
    wb.save(path)
    return path
