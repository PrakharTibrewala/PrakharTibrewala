"""mflens command line.

  mflens init                       create/upgrade DB schema, sync AMC registry + adapter config
  mflens masters                    AMFI scheme master + NAV liveness + cap lists + NSE equity list
  mflens refresh [--amc sbi] [--months 12]   monthly portfolio refresh (all AMCs by default)
  mflens discover --amc sbi         show what the adapter finds (no downloads)
  mflens recon                      re-run reconciliation on everything
  mflens reparse [--amc sbi]        re-parse stored files with the current parser (no network)
  mflens qa [--check X]             summarise the open QA queue
  mflens coverage                   acceptance report: scheme-months loaded vs in QA
  mflens brief 122639 [--as-of 2026-10-31] [--out DIR]   Meeting Brief workbook for one scheme (Phase 2)
  mflens briefs sbi [--tiers A,B]   a Meeting Brief for every in-scope scheme of one AMC
  mflens rollup sbi [--tiers A,B]   AMC roll-up workbook: combined holdings, MoM, overlap
"""
from __future__ import annotations
import json, logging
from datetime import date
import typer
from . import db, amfi, secmaster, recon, runner, loader
from .adapters import load_configs, sync_registry, REGISTRY

app = typer.Typer(add_completion=False, no_args_is_help=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@app.command()
def init():
    print("migrations:", db.migrate())
    with db.tx() as c:
        amfi.upsert_amcs(c)
        sync_registry(c)
    print("registry synced")


@app.command()
def masters(cap_lists: bool = True):
    with db.tx() as c:
        print(amfi.ingest_masters(c))
        print("nse equity list:", secmaster.ingest_nse_equity_list(c))
    if cap_lists:
        for p, u in amfi.list_cap_files():
            with db.tx() as c:
                print("cap list", p, amfi.ingest_cap_file(c, p, u))


@app.command()
def discover(amc: str):
    cfg = load_configs()[amc]
    with db.connect() as c:
        a = c.execute("SELECT * FROM amc WHERE short_code=%s", (amc,)).fetchone()
    ad = REGISTRY[cfg["adapter"]](a, cfg)
    sel = ad.select(ad.discover())
    for m in sorted(sel):
        for r in sel[m]:
            print(m, r.priority, r.label[:50], r.url)


@app.command()
def refresh(amc: list[str] = typer.Option(None), months: int = 12, reload: bool = False):
    codes = amc or list(load_configs())
    ms = runner.last_n_month_ends(months)
    print("months:", ms[0], "->", ms[-1])
    with db.tx() as c:
        sync_registry(c)
    for code in codes:
        try:
            res = runner.run_amc(code, ms, reload=reload)
        except Exception as e:       # one broken AMC never stops the others
            res = {"amc": code, "status": f"crashed: {e!r}"[:300]}
        print(json.dumps(res, default=str))


@app.command()
def reparse(amc: list[str] = typer.Option(None)):
    """Re-parse already-stored portfolio files with the current parser (no network), then reconcile.
    Use after a parser change. Each file keeps the month its fetch was logged under."""
    from .parsing import format4c
    with db.connect() as c:
        where = "AND a.short_code = ANY(%s)" if amc else ""
        files = c.execute(f"""SELECT DISTINCT ON (f.raw_file_id) f.raw_file_id, f.month_end, a.short_code
                              FROM fetch_log f JOIN amc a USING (amc_id)
                              WHERE f.raw_file_id IS NOT NULL AND f.outcome IN ('downloaded','cached') {where}
                              ORDER BY f.raw_file_id, f.run_at DESC""", ([amc] if amc else [])).fetchall()
    print(f"re-parsing {len(files)} files with {format4c.PARSER_VERSION}")
    done = failed = 0
    for f in files:
        with db.connect() as c:
            try:
                raw = c.execute("SELECT * FROM raw_file WHERE raw_file_id=%s", (f["raw_file_id"],)).fetchone()
                # parser notes are re-raised by the load if they still apply
                c.execute("""DELETE FROM qa_issue WHERE check_name='parse_problem' AND status='open' AND raw_file_id IN
                             (SELECT raw_file_id FROM raw_file WHERE raw_file_id=%s OR parent_raw_file_id=%s)""",
                          (f["raw_file_id"], f["raw_file_id"]))
                loader.load_portfolio_file(c, raw, expected_month_end=f["month_end"])
                c.commit(); done += 1
            except Exception as e:
                c.rollback(); failed += 1
                logging.error("reparse failed %s raw_file %s: %r", f["short_code"], f["raw_file_id"], e)
    with db.tx() as c:        # same tail as `remap`: closes scheme_unmapped issues the new parse resolved, then reconciles
        ids = [r["amc_id"] for r in c.execute("SELECT amc_id FROM amc WHERE short_code = ANY(%s)", (amc,))] if amc else [None]
        for i in ids:
            print(loader.remap(c, i), loader.continuity_pass(c, i), recon.reconcile(c, amc_id=i))
    print({"reparsed": done, "failed": failed})


@app.command()
def remap(amc: str = None):
    """Re-match sheets to AMFI schemes (after matcher changes or a manual alias), then reconcile."""
    with db.tx() as c:
        a = c.execute("SELECT amc_id FROM amc WHERE short_code=%s", (amc,)).fetchone() if amc else None
        print(loader.remap(c, a["amc_id"] if a else None))
        print(loader.continuity_pass(c, a["amc_id"] if a else None))
        print(recon.reconcile(c, amc_id=a["amc_id"] if a else None))


@app.command()
def alias(amc: str, title: str, scheme_id: int):
    """Manually map an AMC's sheet title to an AMFI scheme_id (human-verified)."""
    from .matching import norm
    with db.tx() as c:
        a = c.execute("SELECT amc_id FROM amc WHERE short_code=%s", (amc,)).fetchone()
        c.execute("""INSERT INTO scheme_alias(amc_id, alias_norm, scheme_id, method, score, verified) VALUES (%s,%s,%s,'manual',1,TRUE)
                     ON CONFLICT (amc_id, alias_norm) DO UPDATE SET scheme_id=EXCLUDED.scheme_id, method='manual', verified=TRUE""",
                  (a["amc_id"], norm(title), scheme_id))
    print("saved; run `mflens remap --amc", amc + "`")


@app.command("recon")
def recon_cmd():
    with db.tx() as c:
        print(recon.reconcile(c))


@app.command()
def qa(check: str = None, limit: int = 20):
    with db.connect() as c:
        for r in c.execute("""SELECT check_name, severity, COUNT(*) n FROM qa_issue WHERE status='open'
                              GROUP BY 1,2 ORDER BY 3 DESC""").fetchall():
            print(f"{r['check_name']:<26}{r['severity']:<9}{r['n']}")
        if check:
            for r in c.execute("""SELECT q.qa_id, a.short_code, q.scheme_id, q.as_of_date, q.details FROM qa_issue q
                                  LEFT JOIN amc a USING (amc_id) WHERE check_name=%s AND status='open' ORDER BY qa_id LIMIT %s""",
                               (check, limit)):
                print(r["qa_id"], r["short_code"], r["scheme_id"], r["as_of_date"], json.dumps(r["details"], default=str)[:300])


@app.command()
def coverage(months: int = 12, tiers: str = "A,B"):
    ms = runner.last_n_month_ends(months)
    t = tiers.split(",")
    with db.connect() as c:
        rows = c.execute("""
          WITH grid AS (SELECT s.scheme_id, s.amc_id, m::date AS me FROM scheme s, unnest(%s::date[]) m
                        WHERE s.is_live AND s.scheme_type='Open Ended' AND s.scope_tier = ANY(%s)
                          AND (s.launch_date IS NULL OR s.launch_date <= m))
          SELECT a.short_code,
                 COUNT(*) total,
                 COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=g.scheme_id AND p.as_of_date=g.me AND p.recon_status='pass')) pass,
                 COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=g.scheme_id AND p.as_of_date=g.me AND p.recon_status='fail')
                                   AND NOT EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=g.scheme_id AND p.as_of_date=g.me AND p.recon_status='pass')) fail_in_qa,  -- a passing duplicate file covers the month
                 COUNT(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM portfolio_snapshot p WHERE p.scheme_id=g.scheme_id AND p.as_of_date=g.me)
                                   AND (EXISTS (SELECT 1 FROM qa_issue q WHERE q.amc_id=g.amc_id AND q.as_of_date=g.me AND q.status='open'
                                                AND q.check_name IN ('month_missing','fetch_or_load_error'))
                                        OR EXISTS (SELECT 1 FROM qa_issue q WHERE q.scheme_id=g.scheme_id AND q.as_of_date=g.me AND q.status='open'
                                                AND q.check_name='scheme_month_absent'))) missing_in_qa
          FROM grid g JOIN amc a USING (amc_id) GROUP BY 1 ORDER BY 2 DESC""", (ms, t)).fetchall()
    tot = {k: sum(r[k] for r in rows) for k in ("total", "pass", "fail_in_qa", "missing_in_qa")}
    for r in rows:
        unexplained = r["total"] - r["pass"] - r["fail_in_qa"] - r["missing_in_qa"]
        print(f"{r['short_code']:<12} total {r['total']:>4}  pass {r['pass']:>4}  fail(QA) {r['fail_in_qa']:>4}  missing(QA) {r['missing_in_qa']:>4}  UNEXPLAINED {unexplained:>4}")
    print("ALL", tot, "unexplained", tot["total"] - tot["pass"] - tot["fail_in_qa"] - tot["missing_in_qa"])


@app.command()
def brief(scheme: str, as_of: str = None, out: str = None):
    """Meeting Brief workbook for one scheme: SCHEME is an AMFI scheme_id or part of its name."""
    from pathlib import Path
    from . import brief_xlsx
    with db.connect() as c:
        if scheme.isdigit():
            sid = int(scheme)
        else:
            hits = c.execute("""SELECT scheme_id, scheme_name FROM scheme WHERE is_live AND scheme_name ILIKE %s
                                AND EXISTS (SELECT 1 FROM v_portfolio v WHERE v.scheme_id=scheme.scheme_id)
                                ORDER BY scheme_name""", (f"%{scheme}%",)).fetchall()
            if len(hits) != 1:
                for h in hits[:20]:
                    print(h["scheme_id"], h["scheme_name"])
                raise typer.Exit(f"{len(hits)} schemes match {scheme!r}; pass a scheme_id")
            sid = hits[0]["scheme_id"]
        path = brief_xlsx.write(c, sid, date.fromisoformat(as_of) if as_of else None, _out_dir(out))
    print(path)


def _out_dir(out):
    from pathlib import Path
    return Path(out).expanduser() if out else Path.home() / "Desktop" / "mflens_briefs"


@app.command()
def briefs(amc: str, as_of: str = None, tiers: str = "A,B", out: str = None):
    """A Meeting Brief for every live in-scope scheme of one AMC (schemes with no reconciled month are skipped and listed)."""
    from . import brief_xlsx, rollup
    with db.connect() as c:
        _, rows = rollup.schemes(c, amc, tiers.split(","))
        done, skipped = 0, []
        for r in rows:
            try:
                print(brief_xlsx.write(c, r["scheme_id"], date.fromisoformat(as_of) if as_of else None, _out_dir(out)))
                done += 1
            except ValueError as e:
                skipped.append(f"{r['scheme_name']}: {e}")
    print(f"{done} briefs written; {len(skipped)} skipped")
    for s_ in skipped:
        print("  skipped", s_)


@app.command()
def rollup(amc: str, as_of: str = None, tiers: str = "A,B", out: str = None):
    """AMC roll-up workbook for one month (default: the latest month with a reconciled portfolio)."""
    from . import rollup_xlsx
    with db.connect() as c:
        print(rollup_xlsx.write(c, amc, date.fromisoformat(as_of) if as_of else None, _out_dir(out), tiers.split(",")))


if __name__ == "__main__":
    app()
