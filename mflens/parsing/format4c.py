"""Generic parser for SEBI 'Format 4C' monthly portfolio statements (one scheme per sheet).

Every AMC file seen so far follows: title rows (scheme name, 'as on' date) -> header row
(Name of Instrument | ISIN | Industry/Rating | Quantity | Market value (Rs lakh) | % to NAV | YTM ...)
-> sections (EQUITY & EQUITY RELATED / Listed ..., DEBT ..., MONEY MARKET ..., TREPS, Net Receivables) -> Grand Total.

Rules:
* Values are copied verbatim; a blank cell becomes None (NULL). Nothing is derived here except the
  percent/fraction normalisation of % NAV, which is recorded (pct_unit) and the raw value is kept.
* Every holding keeps its 1-based Excel row number.
* Anything we cannot interpret is returned in `problems`, never silently skipped.
"""
from __future__ import annotations
import io, re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
import pandas as pd
from dateutil import parser as dparser

PARSER_VERSION = "format4c-1.5"
ISIN_RX = re.compile(r"\b(IN[A-Z0-9]{9}\d)\b")
ANY_ISIN_RX = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")

COLS = {
    "name": r"name\s*of\s*(the\s*)?(instrument|issuer|security)|^(instrument|security|company|issuer)(\s*name)?$|^name$|name of the instrument",
    "isin": r"^isin",
    "industry": r"industry|rating|sector",
    "quantity": r"quantity|no\.?\s*of\s*(shares|units)|^units$|^qty",
    "mv": r"mkt\.?\s*val|market\s*(/|and|&)?\s*(fair)?\s*value|market\s*value|fair\s*value|value\s*\(",
    "pct": r"%\s*(to|of)\s*(net\s*assets?|nav|aum|net\s*asset\s*value)|%\s*to\s*nav|%\s*of\s*nav|% to net|^%$|percentage",
}
EXTRA_COLS = r"ytm|ytc|yield|maturity|put|call|coupon|duration|code"

SECTION_TYPES = [
    (r"net\s*(current\s*assets?|receivables?)|receivables?|payables?|net\s*current\s*liabilit", "net_current_assets"),
    (r"treps|tri-?party|reverse\s*repo|cblo|cash\s*(and|&)\s*(cash\s*)?equivalent|cash\s*margin|margin\s*money|^\s*margin\b|^cash", "cash_treps"),
    (r"future|option|derivative|swap|covered\s*call", "derivative"),
    (r"reit|invit|infrastructure\s*investment\s*trust|real\s*estate\s*investment", "reit_invit"),
    (r"mutual\s*fund\s*units?|units\s*of\s*mutual|exchange\s*traded\s*fund|\betf\b|investment\s*funds|fund\s*units|aif|alternative\s*investment", "mf_units"),
    (r"money\s*market|commercial\s*paper|certificate\s*of\s*deposit|treasury\s*bill|t-?bill|\bcp\b|\bcd\b", "money_market"),
    (r"debt|bond|debenture|ncd|government\s*securit|g-?sec|state\s*development|sdl|securiti[sz]ed|pass\s*through|ptc|fixed\s*deposit|term\s*deposit|preference", "debt"),
    (r"gold|silver|commodit", "commodity"),
    (r"equity|shares|listed|awaiting\s*listing|unlisted|foreign\s*securit|overseas|adr|gdr|warrant|rights", "equity"),
]
TOTAL_RX = re.compile(r"^\s*(sub[\s_-]*total|total|grand[\s_]*total|net\s*assets|nil)\b|\btotal\s*$", re.I)
NOTES_RX = re.compile(r"hedging\s*positions?\s*through|other\s*than\s*hedging|^notes?\b|notes?\s*(&|and)\s*symbols|disclosure\s*(in|for|of)\s*derivative|^\s*(\(|\d)?\s*(\d|[a-z])?\)?\s*(total\s*)?npa|^\s*\*+\s|^\s*#|^\s*\^|^\s*~|^\s*@|^\s*\$|^\s*##|industry classification|^\s*scheme\s*name\s*$", re.I)
GRAND_RX = re.compile(r"grand[\s_]*total|^\s*net\s*assets\s*$|total\s*net\s*assets", re.I)


@dataclass
class ParsedHolding:
    source_row: int
    section: str
    instrument_type: str
    instrument_name: str | None
    isin: str | None
    industry_or_rating: str | None
    quantity: float | None
    market_value: float | None
    pct_raw: float | None
    pct_nav: float | None = None          # percent, filled after unit detection
    extra: dict = field(default_factory=dict)


@dataclass
class ParsedSheet:
    sheet_name: str
    title_lines: list[str]
    scheme_title: str | None
    as_of: date | None
    header_row: int | None
    columns: dict
    value_unit: str | None
    pct_unit: str | None
    reported_total_pct: float | None
    reported_net_assets: float | None
    holdings: list[ParsedHolding]
    problems: list[str]

    @property
    def is_portfolio(self) -> bool:
        return self.header_row is not None


# ---------------------------------------------------------------- workbook reading
def read_workbook(path: Path, kind: str) -> dict[str, pd.DataFrame]:
    engine = {"xlsx": "openpyxl", "xls": "xlrd", "xlsb": "pyxlsb"}[kind]
    data = io.BytesIO(Path(path).read_bytes())
    return pd.read_excel(data, sheet_name=None, header=None, dtype=object, engine=engine)


def _s(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return re.sub(r"\s+", " ", str(v)).strip()


def _num(v) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip().replace(",", "")
    if t in ("", "-", "--", "NIL", "Nil", "nil", "N.A.", "NA", "#", "$"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace("%", "").replace("$", "").replace("#", "").replace("^", "").replace("*", "").strip()
    try:
        x = float(t)
    except ValueError:
        return None
    return -x if neg else x


def _find_header(df: pd.DataFrame) -> int | None:
    for i in range(min(len(df), 40)):
        cells = [_s(v).lower() for v in df.iloc[i].tolist()]
        has_isin = any(re.search(COLS["isin"], c) for c in cells)
        has_val = any(re.search(COLS["mv"], c) or re.search(COLS["pct"], c) for c in cells)
        if has_isin and has_val:
            return i
    return None


def _map_columns(hdr: list[str]) -> tuple[dict, dict]:
    cols, extras = {}, {}
    for j, h in enumerate(hdr):
        hl = h.lower()
        if not hl:
            continue
        for key in ["isin", "pct", "mv", "quantity", "industry", "name"]:
            if key not in cols and re.search(COLS[key], hl):
                cols[key] = j
                break
        else:
            if re.search(EXTRA_COLS, hl):
                extras[h] = j
    return cols, extras


def _as_of(lines: list[str]) -> date | None:
    for l in lines:
        m = re.search(r"(as\s*(on|at)|ended|for\s*the\s*month\s*(ended)?)\s*:?\s*(.+)", l, re.I)
        cand = m.group(4) if m else l
        cand = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", cand)
        m2 = re.search(r"(\d{1,2}[\s\-/.]+[A-Za-z]{3,9}[\s\-/.,]+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})", cand)
        if m2:
            try:
                return dparser.parse(m2.group(1), dayfirst=True).date()
            except (ValueError, OverflowError):
                continue
    return None


DERIV_ROW_RX = re.compile(r"\bfutures?\b|\boptions?\b|\bswaps?\b|\b(call|put)\b.*\d|\bfut\b|\bopt\b|\b(ce|pe)\b\s*\d", re.I)


def isin_type(isin: str | None) -> str | None:
    """Security-type fallback from the ISIN itself (NSDL structure: IN + issuer type + issuer + security type + serial + check)."""
    if not isin or not isin.startswith("IN") or len(isin) != 12:
        return None
    if isin[2] == "F":
        return "mf_units"
    if isin[2] in "0123":                    # central/state govt securities & T-bills
        return "debt"
    sec = isin[7:9]
    if sec == "01":
        return "equity"
    if sec in ("14", "16"):                   # commercial paper / certificate of deposit
        return "money_market"
    if sec in ("07", "08", "D0", "D1"):
        return "debt"
    if isin[2] == "E" and sec in ("02", "03", "04", "05", "06"):
        return "equity"                       # partly paid / differential voting etc. (check in QA)
    return None


# "(a) Listed / awaiting listing on Stock Exchanges", "(b) Privately placed / Unlisted": listing-status sub-headings used
# under Equity *and* Debt sections. They say nothing about the asset class, so the parent heading decides.
LISTING_STATUS_RX = re.compile(r"^\s*(\(?[a-z0-9]{1,4}[\).]\s*)?(listed|unlisted|privately\s*placed|awaiting\s*listing)\b", re.I)


def _section_type(path: list[str], name: str) -> str:
    probe = " > ".join(path[-3:]) + " > " + name
    for rx, t in SECTION_TYPES:
        if re.search(rx, name, re.I):
            # name-level hit wins for cash/NCA rows that sit under the debt/money-market section
            if t in ("net_current_assets", "cash_treps"):
                return t
    for headings in ([h for h in path if not LISTING_STATUS_RX.search(h)], path):
        for heading in reversed(headings):
            for rx, t in SECTION_TYPES:
                if re.search(rx, heading, re.I):
                    return t
    for rx, t in SECTION_TYPES:
        if re.search(rx, probe, re.I):
            return t
    return "other"


def parse_sheet(sheet_name: str, df: pd.DataFrame, row_offset: int = 0) -> ParsedSheet:
    df = df.reset_index(drop=True)
    problems: list[str] = []
    hi = _find_header(df)
    title_lines = []
    for i in range(0, hi if hi is not None else min(len(df), 12)):
        parts = [_s(v) for v in df.iloc[i].tolist() if _s(v)]
        if parts:
            title_lines.append(" | ".join(parts))
    if hi is None:
        return ParsedSheet(sheet_name, title_lines, None, _as_of(title_lines), None, {}, None, None, None, None, [], [])

    hdr = [_s(v) for v in df.iloc[hi].tolist()]
    # some files split header over two rows
    if hi + 1 < len(df):
        nxt = [_s(v) for v in df.iloc[hi + 1].tolist()]
        if sum(bool(x) for x in nxt) >= 2 and not any(ISIN_RX.search(x) for x in nxt) and all(_num(x) is None for x in nxt if x):
            hdr = [f"{a} {b}".strip() for a, b in zip(hdr, nxt + [""] * (len(hdr) - len(nxt)))]
    cols, extras = _map_columns(hdr)
    for k in ("isin", "mv", "pct"):
        if k not in cols:
            problems.append(f"missing column: {k}")
    if "name" not in cols:
        # name is usually the column left of ISIN (sometimes after a code/sr-no column)
        if "isin" in cols and cols["isin"] > 0:
            cols["name"] = cols["isin"] - 1
    mv_h = hdr[cols["mv"]] if "mv" in cols else ""
    value_unit = ("Rs lakh" if re.search(r"lakh|lac", mv_h, re.I) else
                  "Rs crore" if re.search(r"crore|cr\.?\b", mv_h, re.I) else
                  "Rs" if re.search(r"rs|₹|inr", mv_h, re.I) else None)
    if value_unit is None:
        problems.append(f"market value unit not stated in header: {mv_h!r}")

    scheme_title = next((l for l in title_lines if not re.search(r"portfolio\s*statement|as\s*on|^sr|back to index|registered office|cin\s*:|^\(an open|monthly portfolio", l, re.I)), None)
    as_of = _as_of(title_lines)

    path: list[str] = []
    holdings: list[ParsedHolding] = []
    grand_pct = grand_mv = None
    last_total = None                       # (mv, pct) of the latest printed Sub Total / Total row
    loose_run: list[ParsedHolding] = []     # consecutive label-only rows (no ISIN) since the last total/heading/security
    name_c, isin_c = cols.get("name"), cols.get("isin")
    for i in range(hi + 1, len(df)):
        row = df.iloc[i].tolist()
        cells = [_s(v) for v in row]
        if not any(cells):
            continue
        name = cells[name_c] if name_c is not None and name_c < len(cells) else ""
        isin_cell = cells[isin_c] if isin_c is not None and isin_c < len(cells) else ""
        m = ISIN_RX.search(isin_cell) or (ISIN_RX.search(name) if not isin_cell else None)
        isin = m.group(1) if m else (isin_cell if ANY_ISIN_RX.match(isin_cell) else None)
        mv = _num(row[cols["mv"]]) if "mv" in cols and cols["mv"] < len(row) else None
        pct = _num(row[cols["pct"]]) if "pct" in cols and cols["pct"] < len(row) else None
        qty = _num(row[cols["quantity"]]) if "quantity" in cols and cols["quantity"] < len(row) else None
        texts = [c for c in cells if c and _num(c) is None]
        first_text = texts[0] if texts else ""

        # totals
        label = name or first_text
        if TOTAL_RX.search(label) and not isin:
            if GRAND_RX.search(label):
                grand_pct, grand_mv = pct, mv
                break                      # everything after the grand total is notes/annexures
            if mv is not None and pct is not None:      # "Sub Total | NIL | NIL" lines don't reset it
                last_total = (mv, pct)
            loose_run = []
            continue
        if not isin and mv is not None and pct is not None:
            # (1) a heading row that repeats the preceding printed total (JioBlackRock prints the equity Sub Total again
            #     on the "Money Market Instruments" heading line): not a holding; keep it as the next section heading.
            if last_total and _same(mv, last_total[0], 0.01) and _same(pct, last_total[1], 0.005 * abs(pct) + 1e-6):
                problems.append(f"row {row_offset + i + 1}: {label!r} repeats the preceding total ({mv}, {pct}); not a holding")
                path = [label[:120]] if re.search(r"equity|debt|money|other|derivative|reit|invit|mutual|treps|cash|gold|silver", label, re.I) else path
                last_total, loose_run = None, []
                continue
            # (2) an unlabelled subtotal: equals, in both value and %, the sum of the label-only rows right above it
            #     (Mahindra: "Net Receivables / (Payables)" printed again as Margin + Net Receivables).
            if len(loose_run) >= 2 and all(h.market_value is not None and h.pct_raw is not None for h in loose_run) \
                    and _same(mv, sum(h.market_value for h in loose_run), 0.01) \
                    and _same(pct, sum(h.pct_raw for h in loose_run), 0.05 * abs(pct) + 1e-6):
                # value must match to the paisa-lakh; the % may be rounded or a balancing figure (Mahindra prints 2.63 for 2.65)
                problems.append(f"row {row_offset + i + 1}: {label!r} equals the sum of rows "
                                f"{loose_run[0].source_row}-{loose_run[-1].source_row}; unlabelled subtotal, not a holding")
                loose_run = []
                continue
        if not isin and NOTES_RX.search(first_text or label):
            break
        # section heading: text only, no numbers in value columns, no ISIN
        if not isin and mv is None and pct is None and qty is None:
            loose_run = []
            heading = " ".join(texts)[:120]
            if heading:
                if re.match(r"^\(?[a-z]{1,4}[\).]\s|^\([ivx]+\)", heading, re.I) and path:
                    path = path[:1] + [heading]
                else:
                    path = [heading] if re.search(r"equity|debt|money|other|derivative|reit|invit|mutual|treps|cash|gold|silver", heading, re.I) else path + [heading]
            continue
        if not isin and not label:
            problems.append(f"row {row_offset + i + 1}: values without a label {cells}")
            continue
        row_text = " ".join(c for c in (label, isin_cell, cells[cols["industry"]] if "industry" in cols and cols["industry"] < len(cells) else "") if c)
        if not isin and DERIV_ROW_RX.search(row_text):
            itype = "derivative"
        else:
            itype = _section_type(path, label)
            it = isin_type(isin)
            if it and (itype in ("other", "equity", "debt", "money_market", "mf_units") and it != itype):
                if itype == "other" or (itype == "equity" and it == "mf_units") or (itype in ("debt", "money_market") and it in ("debt", "money_market", "mf_units")):
                    itype = it
        extra = {h: (_num(row[j]) if _num(row[j]) is not None else _s(row[j]) or None) for h, j in extras.items() if j < len(row)}
        holdings.append(ParsedHolding(
            source_row=row_offset + i + 1, section=" > ".join(path), instrument_type=itype,
            instrument_name=label or None, isin=isin,
            industry_or_rating=(cells[cols["industry"]] or None) if "industry" in cols and cols["industry"] < len(cells) else None,
            quantity=qty, market_value=mv, pct_raw=pct, extra={k: v for k, v in extra.items() if v is not None}))
        loose_run = loose_run + [holdings[-1]] if not isin else []

    holdings = _drop_leading_subtotals(holdings, problems)
    _mark_footnoted_hedges(df, holdings, problems)

    # --- percent vs fraction: decide from the printed grand total, else from the sum of rows
    pct_unit = None
    vals = [h.pct_raw for h in holdings if h.pct_raw is not None]
    grand_in_percent = grand_pct is not None and 90 <= grand_pct <= 110
    if grand_in_percent and vals and abs(sum(vals) * 100 - grand_pct) <= 1.0 and max(abs(v) for v in vals) <= 1.0:
        # rows printed as fractions under a grand total printed as "100.00%" (Zerodha ZE150 May-2026): only the
        # fraction reading makes the rows add up to the printed total
        pct_unit = "fraction"
        problems.append(f"rows are fractions but the grand total is printed in percent ({grand_pct}); rows scaled x100")
    elif grand_in_percent:
        pct_unit = "percent"
    elif grand_pct is not None and 0.9 <= grand_pct <= 1.1:
        pct_unit = "fraction"
    elif vals:
        s = sum(vals)
        pct_unit = "percent" if 50 <= s <= 150 else "fraction" if 0.5 <= s <= 1.5 else None
        if pct_unit is None and max(abs(v) for v in vals) <= 1.0 and 0.5 <= s <= 3:
            pct_unit = "fraction"        # every weight <= 1 can't be a percent-format equity portfolio summing to ~100
    if pct_unit is None and vals:
        problems.append(f"cannot decide % unit (grand_total={grand_pct}, sum={sum(vals):.4f})")
    flipped = []
    for h in holdings:
        if h.pct_raw is not None and pct_unit:
            unit = pct_unit
            # A row whose own value / printed net assets agrees with the other unit, and clearly not with the
            # sheet's, is in the other unit (Groww arbitrage: equity as fractions, futures as percent).
            if grand_mv and h.market_value and h.pct_raw:
                exp = h.market_value / grand_mv * 100.0
                ok_pct = abs(h.pct_raw - exp) <= 0.02 * abs(exp) + 0.005
                ok_frac = abs(h.pct_raw * 100.0 - exp) <= 0.02 * abs(exp) + 0.005
                if unit == "fraction" and ok_pct and not ok_frac:
                    unit = "percent"
                elif unit == "percent" and ok_frac and not ok_pct:
                    unit = "fraction"
                if unit != pct_unit:
                    flipped.append(h.source_row)
            h.pct_nav = h.pct_raw * (100.0 if unit == "fraction" else 1.0)
    if flipped:
        problems.append(f"{len(flipped)} rows are printed in the other % unit from the rest of the sheet ({pct_unit}); "
                        f"each agrees with market value / net assets only that way (rows {flipped[0]}-{flipped[-1]})")
    return ParsedSheet(sheet_name, title_lines, scheme_title, as_of, row_offset + hi + 1, {**cols, **{f"extra:{k}": v for k, v in extras.items()}},
                       value_unit, pct_unit,
                       None if grand_pct is None else grand_pct * (100.0 if pct_unit == "fraction" and not grand_in_percent else 1.0),
                       grand_mv, holdings, problems)


HEDGE_FOOTNOTE_RX = re.compile(r"^\s*\^\s*hedging\s+positions?\s+through\s+futures", re.I)


def _mark_footnoted_hedges(df: pd.DataFrame, holdings: list[ParsedHolding], problems: list[str]) -> None:
    """Tata lists its short futures inside the equity section, the name suffixed '^', and defines '^' in a footnote
    ('^ Hedging positions through futures'). Only when the sheet itself carries that footnote are those rows typed
    `derivative` (the value is unchanged)."""
    if not any(HEDGE_FOOTNOTE_RX.search(_s(v)) for v in df.to_numpy().ravel() if isinstance(v, str)):
        return
    rows = [h for h in holdings if (h.instrument_name or "").rstrip().endswith("^") and h.instrument_type != "derivative"]
    for h in rows:
        h.instrument_type = "derivative"
    if rows:
        problems.append(f"{len(rows)} rows marked '^' typed derivative per the sheet's footnote "
                        f"'^ Hedging positions through futures' (rows {rows[0].source_row}-{rows[-1].source_row})")


def _drop_leading_subtotals(holdings: list[ParsedHolding], problems: list[str]) -> list[ParsedHolding]:
    """Some AMCs (ICICI) print a section's subtotal on its heading row, above the rows it adds up
    ('Debt Instruments 1777548.47 0.962', then 'Government Securities 327453.97 0.177', then the bonds).
    A label-only row (no ISIN) whose market value equals the sum of the rows directly below it, and whose
    % agrees, is that subtotal, not a holding. Worked bottom-up so nested headings compare against leaf rows."""
    keep = [True] * len(holdings)
    dropped: list[str] = []
    for i in range(len(holdings) - 1, -1, -1):
        h = holdings[i]
        if h.isin or not h.market_value or h.pct_raw is None:
            continue
        acc = pct_acc = 0.0
        rows = []
        for j in range(i + 1, len(holdings)):
            if not keep[j]:
                continue
            g = holdings[j]
            if g.market_value is None:
                break
            acc += g.market_value
            pct_acc += g.pct_raw or 0.0
            rows.append(g.source_row)
            if _same(h.market_value, acc, 0.05):
                if _same(h.pct_raw, pct_acc, 0.02 * abs(h.pct_raw) + 1e-6):
                    keep[i] = False
                    dropped.append(f"{h.source_row} {h.instrument_name!r} = rows {rows[0]}-{rows[-1]}")
                break
    if dropped:   # one note per sheet: these headings are routine in such files
        problems.append(f"{len(dropped)} heading rows carry the subtotal of the rows below them; not holdings: "
                        + "; ".join(reversed(dropped)))
    return [h for h, k in zip(holdings, keep) if k]


def _same(a: float, b: float | None, tol: float) -> bool:
    return b is not None and abs(a - b) <= tol


BLOCK_MARK_RX = re.compile(r"scheme\s*code\s*\w*\s*starts", re.I)


def split_blocks(name: str, df: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Some AMCs (e.g. UTI) stack many schemes in one sheet. Split at explicit 'SCHEME CODE xxx STARTS' markers,
    else after a grand-total row that is followed by another header row. Block names keep the source sheet name;
    row numbers stay true to the original sheet (index preserved)."""
    texts = [" ".join(_s(v) for v in df.iloc[i].tolist()) for i in range(len(df))]
    starts = [i for i, t in enumerate(texts) if BLOCK_MARK_RX.search(t)]
    if len(starts) < 2:
        hdr_rows = [i for i in range(len(df)) if re.search(COLS["isin"], " ".join(_s(v).lower() for v in df.iloc[i].tolist()))
                    and re.search(COLS["pct"], " ".join(_s(v).lower() for v in df.iloc[i].tolist()))]
        if len(hdr_rows) < 2:
            return [(name, df)]
        starts = [0]
        for h in hdr_rows[1:]:
            g = max((i for i in range(starts[-1], h) if GRAND_RX.search(texts[i])), default=None)
            if g is not None:
                starts.append(g + 1)
    starts = sorted(set(starts))
    out = []
    for k, st in enumerate(starts):
        en = starts[k + 1] if k + 1 < len(starts) else len(df)
        m = re.search(r"scheme\s*code\s*(\w+?)\s*starts", texts[st], re.I)
        out.append((f"{name}#{m.group(1) if m else k + 1}", df.iloc[st:en]))
    return out


def parse_workbook(path: Path, kind: str) -> list[ParsedSheet]:
    out = []
    for name, df in read_workbook(path, kind).items():
        for bname, bdf in split_blocks(name, df):
            out.append(parse_sheet(bname, bdf, row_offset=bdf.index[0] if len(bdf) else 0))
    return out
