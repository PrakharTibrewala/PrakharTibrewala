"""Reconciliation checks per scheme-month snapshot. Failures go to qa_issue; nothing is dropped or altered.

Checks
  weights_sum        sum of % NAV ~ 100 within tolerance. AMCs differ on whether derivative legs are inside the
                     printed total (DSP: excluded; Motilal: included), so both sums are computed and the closer one
                     is reported together with the convention it implies.
  printed_total      the file's own grand-total % ~ 100 (if printed).
  isin_checksum      ISO 6166 check digit for every ISIN.
  duplicate_isin     same ISIN on >1 non-derivative row in one snapshot (can be legitimate, e.g. locked-in shares).
  duplicate_snapshot same scheme+month loaded from >1 file/sheet.
  aum_vs_amfi        net assets in file vs AMFI-disclosed AUM (when scheme_aum_disclosed has the month).
"""
from __future__ import annotations
import os
from .qa import raise_issue

TOL_PP = float(os.environ.get("MFLENS_WEIGHT_TOL_PP", "1.0"))        # percentage points
AUM_TOL_PCT = float(os.environ.get("MFLENS_AUM_TOL_PCT", "2.0"))


def isin_valid(isin: str) -> bool:
    if not isin or len(isin) != 12 or not isin[:2].isalpha() or not isin[-1].isdigit():
        return False
    digits = "".join(str(int(c, 36)) for c in isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return (10 - total % 10) % 10 == int(isin[-1])


def reconcile(conn, *, amc_id: int | None = None, snapshot_ids: list[int] | None = None) -> dict:
    where, args = ["TRUE"], []
    if amc_id is not None:
        where.append("rf.amc_id=%s"); args.append(amc_id)
    if snapshot_ids:
        where.append("ps.snapshot_id = ANY(%s)"); args.append(snapshot_ids)
    snaps = conn.execute(f"""
        SELECT ps.*, rf.amc_id,
               SUM(h.pct_nav) AS sum_all,
               SUM(h.pct_nav) FILTER (WHERE h.instrument_type <> 'derivative') AS sum_ex_deriv,
               COUNT(h.*) FILTER (WHERE h.pct_nav IS NULL AND h.pct_nav_raw IS NULL) AS n_pct_null
        FROM portfolio_snapshot ps JOIN raw_file rf USING (raw_file_id)
        LEFT JOIN holding h USING (snapshot_id)
        WHERE {' AND '.join(where)} GROUP BY ps.snapshot_id, rf.amc_id""", args).fetchall()
    out = {"checked": 0, "pass": 0, "fail": 0}
    for s in snaps:
        sid, snap = s["scheme_id"], s["snapshot_id"]
        base = dict(amc_id=s["amc_id"], scheme_id=sid, as_of_date=s["as_of_date"], raw_file_id=s["raw_file_id"], snapshot_id=snap)
        errors = 0
        # clear previous results for this snapshot so a re-run reflects current data
        conn.execute("DELETE FROM qa_issue WHERE snapshot_id=%s AND check_name IN "
                     "('weights_sum','printed_total','isin_checksum','duplicate_isin','aum_vs_amfi') AND status='open'", (snap,))
        sums = [x for x in (s["sum_ex_deriv"], s["sum_all"]) if x is not None]
        if not sums:
            raise_issue(conn, "weights_sum", "error", **base, details={"reason": "no % NAV values"}, dedupe=f"w:{snap}")
            errors += 1
        else:
            best = min(sums, key=lambda x: abs(float(x) - 100))
            conv = "derivatives excluded" if best == s["sum_ex_deriv"] else "derivatives included"
            if abs(float(best) - 100) > TOL_PP:
                raise_issue(conn, "weights_sum", "error", **base, dedupe=f"w:{snap}",
                            details={"sum_ex_derivatives": s["sum_ex_deriv"], "sum_all": s["sum_all"], "tolerance_pp": TOL_PP,
                                     "closest_convention": conv, "rows_with_pct_not_disclosed": s["n_pct_null"],
                                     "sheet": s["sheet_name"]})
                errors += 1
        if s["reported_total_pct"] is not None and abs(float(s["reported_total_pct"]) - 100) > TOL_PP:
            raise_issue(conn, "printed_total", "warning", **base, dedupe=f"pt:{snap}",
                        details={"printed_total_pct": s["reported_total_pct"], "sheet": s["sheet_name"]})
        for r in conn.execute("SELECT source_row, isin FROM holding WHERE snapshot_id=%s AND isin IS NOT NULL", (snap,)):
            if not isin_valid(r["isin"]):
                raise_issue(conn, "isin_checksum", "warning", **base, dedupe=f"ic:{snap}:{r['source_row']}",
                            details={"isin": r["isin"], "row": r["source_row"], "sheet": s["sheet_name"]})
        for r in conn.execute("""SELECT isin, array_agg(source_row ORDER BY source_row) rows FROM holding
                                 WHERE snapshot_id=%s AND isin IS NOT NULL AND instrument_type<>'derivative'
                                 GROUP BY isin HAVING COUNT(*)>1""", (snap,)):
            raise_issue(conn, "duplicate_isin", "warning", **base, dedupe=f"di:{snap}:{r['isin']}",
                        details={"isin": r["isin"], "rows": r["rows"], "sheet": s["sheet_name"]})
        if sid is not None and s["reported_net_assets_lakh"] is not None:
            a = conn.execute("SELECT aum_cr, source FROM scheme_aum_disclosed WHERE scheme_id=%s AND as_of_date=%s",
                             (sid, s["as_of_date"])).fetchone()
            if a and a["aum_cr"]:
                file_cr = float(s["reported_net_assets_lakh"]) / 100.0
                diff = abs(file_cr - float(a["aum_cr"])) / float(a["aum_cr"]) * 100
                if diff > AUM_TOL_PCT:
                    raise_issue(conn, "aum_vs_amfi", "warning", **base, dedupe=f"aum:{snap}",
                                details={"file_net_assets_cr": round(file_cr, 2), "amfi_aum_cr": a["aum_cr"],
                                         "diff_pct": round(diff, 2), "amfi_source": a["source"]})
        if sid is None:
            errors += 1     # unmapped sheet already has a scheme_unmapped issue
        status = "fail" if errors else "pass"
        conn.execute("UPDATE portfolio_snapshot SET recon_status=%s WHERE snapshot_id=%s", (status, snap))
        out["checked"] += 1
        out[status] += 1
    # duplicate scheme-month snapshots
    for r in conn.execute("""SELECT scheme_id, as_of_date, array_agg(snapshot_id ORDER BY snapshot_id) ids
                             FROM portfolio_snapshot WHERE scheme_id IS NOT NULL GROUP BY 1,2 HAVING COUNT(*)>1""").fetchall():
        raise_issue(conn, "duplicate_snapshot", "warning", scheme_id=r["scheme_id"], as_of_date=r["as_of_date"],
                    details={"snapshot_ids": r["ids"], "note": "v_portfolio uses the most recently loaded passing snapshot"},
                    dedupe=f"ds:{r['scheme_id']}:{r['as_of_date']}")
    return out


def coverage_gaps(conn, amc_id: int, months) -> int:
    """Every live in-scope (A/B) scheme x month with no snapshot gets a QA reason. Nothing is silently absent."""
    rows = conn.execute("""
        SELECT s.scheme_id, s.scheme_name, m::date AS me,
               EXISTS (SELECT 1 FROM portfolio_snapshot p JOIN raw_file r USING (raw_file_id)
                       WHERE r.amc_id=s.amc_id AND p.as_of_date=m::date) AS amc_has_month
        FROM scheme s, unnest(%s::date[]) m
        WHERE s.amc_id=%s AND s.is_live AND s.scheme_type='Open Ended' AND s.scope_tier IN ('A','B')
          AND (s.launch_date IS NULL OR s.launch_date <= m::date)
          AND NOT EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=s.scheme_id AND p.as_of_date=m::date)""",
        (list(months), amc_id)).fetchall()
    for r in rows:
        reason = ("AMC files for this month were loaded but no sheet was mapped to this scheme "
                  "(not disclosed in file, or an unmapped sheet in scheme_unmapped)") if r["amc_has_month"] else \
                 "no portfolio file for this AMC-month (see month_missing)"
        raise_issue(conn, "scheme_month_absent", "error", amc_id=amc_id, scheme_id=r["scheme_id"], as_of_date=r["me"],
                    details={"scheme": r["scheme_name"], "reason": reason}, dedupe=f"sma:{r['scheme_id']}:{r['me']}")
    # resolve gaps that have since been filled
    conn.execute("""UPDATE qa_issue q SET status='resolved', resolution_note='snapshot loaded'
                    WHERE q.check_name='scheme_month_absent' AND q.status='open' AND q.amc_id=%s
                      AND EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=q.scheme_id AND p.as_of_date=q.as_of_date)""", (amc_id,))
    return len(rows)
