"""raw portfolio file -> parsed sheets -> portfolio_snapshot + holding (with provenance) + QA issues."""
from __future__ import annotations
import hashlib, json, logging, re
from . import rawstore
from .matching import SchemeMatcher
from .parsing import format4c
from .qa import raise_issue
from .dates import month_end

log = logging.getLogger(__name__)


def _brands(conn, amc_id):
    r = conn.execute("SELECT amfi_name, amfi_mf_label FROM amc WHERE amc_id=%s", (amc_id,)).fetchone()
    label = (r["amfi_mf_label"] or "").replace("Mutual Fund", "").strip()
    extra = {"absl": ["Aditya Birla Sun Life", "ABSL", "BSL", "Birla Sun Life"], "nippon": ["Nippon India", "Reliance"],
             "icici": ["ICICI Prudential", "ICICI Pru"], "sbi": ["SBI", "Magnum"], "hdfc": ["HDFC"],
             "motilal": ["Motilal Oswal", "MO"], "ppfas": ["Parag Parikh", "PPFAS"], "lic": ["LIC MF", "LIC"]}
    code = conn.execute("SELECT short_code FROM amc WHERE amc_id=%s", (amc_id,)).fetchone()["short_code"]
    return [label, label.split()[0] if label else "", r["amfi_name"].split()[0]] + extra.get(code, [])


def load_portfolio_file(conn, raw: dict, *, expected_month_end=None) -> dict:
    """Parse one raw portfolio file (zip/xls/xlsx/xlsb). Returns counts. Idempotent per (raw_file, sheet)."""
    kind = rawstore.sniff(rawstore.path_of(raw))
    stats = {"sheets": 0, "snapshots": 0, "unmatched": 0, "skipped_non_portfolio": 0, "files": 1}
    if kind == "zip":
        for member in rawstore.explode_zip(conn, raw):
            s = load_portfolio_file(conn, member, expected_month_end=expected_month_end)
            for k in stats:
                stats[k] += s.get(k, 0)
        return stats
    if kind not in ("xlsx", "xls", "xlsb"):
        raise_issue(conn, "unsupported_format", "error", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                    as_of_date=expected_month_end, details={"sniffed": kind, "name": raw["original_name"]},
                    dedupe=f"fmt:{raw['raw_file_id']}")
        return stats
    try:
        sheets = format4c.parse_workbook(rawstore.path_of(raw), kind)
    except Exception as e:  # corrupt/odd workbook: never silently drop
        raise_issue(conn, "parse_error", "error", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                    as_of_date=expected_month_end, details={"error": repr(e)[:500]}, dedupe=f"parse:{raw['raw_file_id']}")
        return stats
    matcher = SchemeMatcher(conn, raw["amc_id"], _brands(conn, raw["amc_id"]))
    # a re-parse may change sheet/block names (e.g. stacked-scheme splitting): drop snapshots that no longer exist
    conn.execute("DELETE FROM portfolio_snapshot WHERE raw_file_id=%s AND NOT (sheet_name = ANY(%s))",
                 (raw["raw_file_id"], [sh.sheet_name for sh in sheets if sh.is_portfolio]))
    for sh in sheets:
        stats["sheets"] += 1
        if not sh.is_portfolio:
            stats["skipped_non_portfolio"] += 1
            continue
        # period key = calendar month-end of the month covered; printed date kept verbatim
        as_of = month_end(sh.as_of.year, sh.as_of.month) if sh.as_of else expected_month_end
        if sh.as_of and expected_month_end and as_of != expected_month_end:
            raise_issue(conn, "as_of_mismatch", "warning", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                        as_of_date=expected_month_end,
                        details={"sheet": sh.sheet_name, "date_in_sheet": sh.as_of, "expected": expected_month_end},
                        dedupe=f"asof:{raw['raw_file_id']}:{sh.sheet_name}")
        if as_of is None:
            raise_issue(conn, "as_of_missing", "error", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                        details={"sheet": sh.sheet_name, "title": sh.title_lines[:4]}, dedupe=f"noasof:{raw['raw_file_id']}:{sh.sheet_name}")
            continue
        cands = _title_candidates(sh)
        sid, method, sc, alias = matcher.match(*cands)
        if sid is not None and not method.startswith("alias"):
            matcher.remember(alias, sid, method, sc)
        snap = conn.execute(
            """INSERT INTO portfolio_snapshot(scheme_id, as_of_date, raw_file_id, sheet_name, scheme_title_in_file, pct_unit,
                    value_unit, reported_total_pct, reported_net_assets_lakh, n_holdings, parser_version, recon_status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending')
               ON CONFLICT (raw_file_id, sheet_name) DO UPDATE SET scheme_id=EXCLUDED.scheme_id, as_of_date=EXCLUDED.as_of_date,
                    scheme_title_in_file=EXCLUDED.scheme_title_in_file, pct_unit=EXCLUDED.pct_unit, value_unit=EXCLUDED.value_unit,
                    reported_total_pct=EXCLUDED.reported_total_pct, reported_net_assets_lakh=EXCLUDED.reported_net_assets_lakh,
                    n_holdings=EXCLUDED.n_holdings, parser_version=EXCLUDED.parser_version, parsed_at=now(), recon_status='pending'
               RETURNING snapshot_id""",
            (sid, as_of, raw["raw_file_id"], sh.sheet_name, sh.scheme_title or " | ".join(sh.title_lines[:2]), sh.pct_unit,
             sh.value_unit, sh.reported_total_pct, _lakh(sh.reported_net_assets, sh.value_unit), len(sh.holdings),
             format4c.PARSER_VERSION)).fetchone()["snapshot_id"]
        conn.execute("UPDATE portfolio_snapshot SET title_candidates=%s, match_method=%s, match_score=%s, printed_as_of=%s WHERE snapshot_id=%s",
                     (cands, method, sc, sh.as_of, snap))
        conn.execute("DELETE FROM holding WHERE snapshot_id=%s", (snap,))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO holding(snapshot_id, source_row, section, instrument_type, instrument_name, isin, industry_or_rating,
                                       quantity, market_value_lakh, pct_nav, pct_nav_raw, extra)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [(snap, h.source_row, h.section, h.instrument_type, h.instrument_name, h.isin, h.industry_or_rating,
                  h.quantity, _lakh(h.market_value, sh.value_unit), h.pct_nav, h.pct_raw,
                  json.dumps(h.extra, default=str) if h.extra else None) for h in sh.holdings])
        stats["snapshots"] += 1
        if sid is None:
            stats["unmatched"] += 1
            raise_issue(conn, "scheme_unmapped", "error", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                        snapshot_id=snap, as_of_date=as_of,
                        details={"sheet": sh.sheet_name, "title": sh.scheme_title, "title_lines": sh.title_lines[:4],
                                 "best_score": round(sc, 3)},
                        dedupe=f"unmapped:{raw['raw_file_id']}:{sh.sheet_name}")
        for p in sh.problems:
            raise_issue(conn, "parse_problem", "warning", amc_id=raw["amc_id"], raw_file_id=raw["raw_file_id"],
                        snapshot_id=snap, scheme_id=sid, as_of_date=as_of, details={"sheet": sh.sheet_name, "problem": p},
                        dedupe=f"pp:{raw['raw_file_id']}:{sh.sheet_name}:{hashlib.md5(p.encode()).hexdigest()[:10]}")
    return stats


BOILER = re.compile(r"portfolio\s*statement|as\s*(on|at)\b|back\s*to\s*index|registered\s*office|\bcin\b|asset\s*management\s*(company|co)|investment\s*manager|^scheme\s*name\s*:?$|^\(?an?\s+open|^\d+$|^mutual\s*fund$|monthly\s*portfolio|trustee|sponsor|^\(?(an?\s+)?(open|close)[\s-]*ended|scheme\s*code\s*\w*\s*starts|provisional\s*and\s*unaudited", re.I)


# 'HSBC Mutual Fund HSBC Gilt Fund (An open ended debt scheme ...) Portfolio Statement as of October 31, 2026':
# the scheme name is the text before the SEBI descriptor, after the fund-house name.
BEFORE_DESCRIPTOR_RX = re.compile(r"^(?:.*?\bmutual\s*fund\s+)?(.{6,}?)\s*\(\s*an?\s+open[\s-]*ended", re.I)

STATEMENT_OF_RX = re.compile(r"portfolio\s*statement\s*of\s+(?:the\s+)?(.{6,}?)\s+"
                             r"(?:(?:for|as\s*(?:on|at))\s+(?:the\s+)?(?:month\s+(?:of|ended)\s+)?)?(?:\d{1,2}\s*[-/ ]?\s*)?"
                             r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s,'-]*\d", re.I)


def _title_candidates(sh) -> list[str]:
    out = []
    for line in [sh.scheme_title or ""] + sh.title_lines[:12]:
        for part in line.split(" | "):
            part = re.sub(r"^[A-Z0-9]{2,6}\s*[-–]\s*(?=[A-Za-z])", "", part.strip(" :"))   # 'IB33-GROWW NIFTY 200 ETF'
            part = part.strip(" :")
            # 'MONTHLY PORTFOLIO STATEMENT OF ZERODHA NIFTY 100 ETF FOR DECEMBER 2025' -> the scheme name inside the boilerplate
            m = STATEMENT_OF_RX.search(part)
            if m and m.group(1).strip() not in out:
                out.append(m.group(1).strip())
            m = BEFORE_DESCRIPTOR_RX.search(part)
            if m:
                name = m.group(1).strip(" :-")
                w = name.split()
                if len(w) % 2 == 0 and w[: len(w) // 2] == w[len(w) // 2:]:   # name printed twice in one merged cell
                    name = " ".join(w[: len(w) // 2])
                if name not in out:
                    out.append(name)
            if len(part) >= 6 and not BOILER.search(part) and part not in out and re.search(r"[A-Za-z]{3}", part):
                out.append(part)
    out.append(sh.sheet_name)
    return out


def _lakh(v, unit):
    if v is None:
        return None
    return {"Rs lakh": v, "Rs crore": v * 100.0, "Rs": v / 1e5}.get(unit, None) if unit else None


def remap(conn, amc_id: int | None = None, *, forget_fuzzy: bool = True) -> dict:
    """Re-run scheme matching for stored snapshots (no re-parse). Manual/verified aliases always win."""
    if forget_fuzzy:
        conn.execute("DELETE FROM scheme_alias WHERE NOT verified AND method <> 'manual'" + (" AND amc_id=%s" if amc_id else ""),
                     (amc_id,) if amc_id else ())
    q = """SELECT ps.snapshot_id, ps.title_candidates, ps.as_of_date, rf.amc_id, rf.raw_file_id, ps.sheet_name
           FROM portfolio_snapshot ps JOIN raw_file rf USING (raw_file_id) WHERE ps.title_candidates IS NOT NULL"""
    rows = conn.execute(q + (" AND rf.amc_id=%s" if amc_id else ""), (amc_id,) if amc_id else ()).fetchall()
    matchers, out = {}, {"remapped": 0, "unmatched": 0}
    for r in rows:
        m = matchers.get(r["amc_id"]) or matchers.setdefault(r["amc_id"], SchemeMatcher(conn, r["amc_id"], _brands(conn, r["amc_id"])))
        sid, method, sc, alias = m.match(*r["title_candidates"])
        if sid is not None and not method.startswith("alias"):
            m.remember(alias, sid, method, sc)
        conn.execute("UPDATE portfolio_snapshot SET scheme_id=%s, match_method=%s, match_score=%s, recon_status='pending' WHERE snapshot_id=%s",
                     (sid, method, sc, r["snapshot_id"]))
        dk = f"unmapped:{r['raw_file_id']}:{r['sheet_name']}"
        if sid is None:
            out["unmatched"] += 1
            raise_issue(conn, "scheme_unmapped", "error", amc_id=r["amc_id"], raw_file_id=r["raw_file_id"], snapshot_id=r["snapshot_id"],
                        as_of_date=r["as_of_date"], details={"sheet": r["sheet_name"], "candidates": r["title_candidates"][:5],
                                                             "best_score": round(sc, 3)}, dedupe=dk)
        else:
            conn.execute("UPDATE qa_issue SET status='resolved', resolution_note='mapped on remap' WHERE dedupe_key=%s AND status='open'", (dk,))
        out["remapped"] += 1
    return out


CONTINUITY_MIN_OVERLAP = 0.60


def continuity_pass(conn, amc_id: int | None = None) -> dict:
    """Map still-unmatched sheets via (same AMC, same sheet code) + portfolio overlap with a mapped snapshot.

    Handles renamed schemes (AMFI master only carries current names). Evidence = weight overlap by ISIN
    between the two months (sum of min weights, equity/debt/MM rows), must be >= CONTINUITY_MIN_OVERLAP.
    Stored as match_method 'sheet_code+overlap' (unverified) with the overlap as score.
    """
    q = """SELECT u.snapshot_id, u.sheet_name, u.as_of_date, rf.amc_id, rf.raw_file_id
           FROM portfolio_snapshot u JOIN raw_file rf USING (raw_file_id) WHERE u.scheme_id IS NULL"""
    rows = conn.execute(q + (" AND rf.amc_id=%s" if amc_id else ""), (amc_id,) if amc_id else ()).fetchall()
    out = {"tried": len(rows), "mapped": 0}
    for u in rows:
        peers = conn.execute("""SELECT p.snapshot_id, p.scheme_id, p.as_of_date FROM portfolio_snapshot p JOIN raw_file r USING (raw_file_id)
                                WHERE r.amc_id=%s AND p.sheet_name=%s AND p.scheme_id IS NOT NULL
                                  AND p.match_method NOT LIKE 'sheet_code%%'
                                ORDER BY abs(p.as_of_date - %s) LIMIT 3""", (u["amc_id"], u["sheet_name"], u["as_of_date"])).fetchall()
        for pr in peers:
            ov = conn.execute("""SELECT COALESCE(SUM(LEAST(a.w, b.w)),0)/100.0 AS ov FROM
                   (SELECT isin, SUM(pct_nav) w FROM holding WHERE snapshot_id=%s AND isin IS NOT NULL AND instrument_type<>'derivative' GROUP BY isin) a
                   JOIN (SELECT isin, SUM(pct_nav) w FROM holding WHERE snapshot_id=%s AND isin IS NOT NULL AND instrument_type<>'derivative' GROUP BY isin) b
                   USING (isin)""", (u["snapshot_id"], pr["snapshot_id"])).fetchone()["ov"]
            if ov is not None and float(ov) >= CONTINUITY_MIN_OVERLAP:
                conn.execute("""UPDATE portfolio_snapshot SET scheme_id=%s, match_method='sheet_code+overlap', match_score=%s,
                                recon_status='pending' WHERE snapshot_id=%s""", (pr["scheme_id"], float(ov), u["snapshot_id"]))
                conn.execute("UPDATE qa_issue SET status='resolved', resolution_note=%s WHERE dedupe_key=%s AND status='open'",
                             (f"mapped by sheet code + {float(ov):.0%} overlap with snapshot {pr['snapshot_id']} ({pr['as_of_date']})",
                              f"unmapped:{u['raw_file_id']}:{u['sheet_name']}"))
                out["mapped"] += 1
                break
    return out
