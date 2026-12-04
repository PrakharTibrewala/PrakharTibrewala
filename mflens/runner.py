"""Monthly refresh: discover -> download -> parse/load -> reconcile, per AMC, isolated failures."""
from __future__ import annotations
import logging, time, traceback
from datetime import date
from . import db, fetch, loader, recon
from .adapters import REGISTRY, load_configs
from .dates import month_end
from .qa import raise_issue

log = logging.getLogger(__name__)


def last_n_month_ends(n: int, today: date | None = None) -> list[date]:
    """The n most recent month-ends whose disclosure deadline (10 calendar days) has passed."""
    today = today or date.today()
    y, m = today.year, today.month
    out = []
    while len(out) < n:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        me = month_end(y, m)
        if (today - me).days >= 10:
            out.append(me)
    return sorted(out)


def run_amc(short_code: str, months: list[date], *, reload: bool = False) -> dict:
    cfgs = load_configs()
    cfg = cfgs[short_code]
    if cfg.get("robots_exception"):
        fetch.allow_robots_exception(cfg["robots_exception"]["prefix"], cfg["robots_exception"]["decision"])
    with db.connect() as conn:
        amc = conn.execute("SELECT * FROM amc WHERE short_code=%s", (short_code,)).fetchone()
        res = {"amc": short_code, "months_found": 0, "months_missing": [], "files": 0, "status": "ok"}
        if not cfg.get("enabled", True):
            res["status"] = "disabled: " + cfg.get("note", "")
            _note(conn, amc, res["status"])
            for me in months:
                raise_issue(conn, "month_missing", "error", amc_id=amc["amc_id"], as_of_date=me,
                            details={"reason": res["status"]}, dedupe=f"miss:{short_code}:{me}")
            recon.coverage_gaps(conn, amc["amc_id"], months)
            conn.commit()
            return res
        adapter = REGISTRY[cfg["adapter"]](amc, cfg)
        adapter.window = months
        adapter.skip_months = set()
        if cfg.get("skip_loaded_months") and not reload:
            # slow UI-driven adapters (e.g. Bandhan: one browser interaction per scheme per month) skip months that
            # already have files loaded; --reload re-discovers everything
            adapter.skip_months = {r["month_end"] for r in conn.execute(
                "SELECT DISTINCT month_end FROM fetch_log WHERE amc_id=%s AND outcome IN ('downloaded','cached') AND month_end = ANY(%s)",
                (amc["amc_id"], months)).fetchall()}
        try:
            selected = adapter.select(adapter.discover())
        except fetch.Blocked as e:
            res["status"] = f"blocked: {e}"
            selected = {}
        except Exception as e:
            res["status"] = f"discover_error: {e!r}"[:300]
            log.error("discover failed for %s\n%s", short_code, traceback.format_exc())
            selected = {}
        for me in months:
            if me in adapter.skip_months:
                continue
            refs = selected.get(me, [])
            if not refs:
                res["months_missing"].append(str(me))
                raise_issue(conn, "month_missing", "error", amc_id=amc["amc_id"], as_of_date=me,
                            details={"reason": res["status"] if res["status"] != "ok" else "no file found on disclosure page",
                                     "pages": cfg.get("pages")}, dedupe=f"miss:{short_code}:{me}")
                conn.commit()
                continue
            got = False
            for ref in refs:
                try:
                    prior = conn.execute("SELECT * FROM raw_file WHERE source_url=%s ORDER BY raw_file_id DESC LIMIT 1", (ref.url,)).fetchone()
                    if (not prior or reload) and cfg.get("file_delay_s"):   # politeness for sites that throttle bulk downloads
                        time.sleep(cfg["file_delay_s"])
                    raw = prior if (prior and not reload) else adapter.download(conn, ref)
                    outcome = "cached" if prior and not reload else "downloaded"
                    st = loader.load_portfolio_file(conn, raw, expected_month_end=me)
                    conn.execute("INSERT INTO fetch_log(amc_id, url, month_end, outcome, raw_file_id, message) VALUES (%s,%s,%s,%s,%s,%s)",
                                 (amc["amc_id"], ref.url, me, outcome, raw["raw_file_id"], str(st)))
                    res["files"] += 1
                    got = got or st["snapshots"] > 0
                    conn.commit()
                except fetch.Blocked as e:
                    conn.rollback()
                    conn.execute("INSERT INTO fetch_log(amc_id, url, month_end, outcome, message) VALUES (%s,%s,%s,'blocked',%s)",
                                 (amc["amc_id"], ref.url, me, str(e))); conn.commit()
                except Exception as e:
                    conn.rollback()
                    log.error("file failed %s %s\n%s", short_code, ref.url, traceback.format_exc())
                    conn.execute("INSERT INTO fetch_log(amc_id, url, month_end, outcome, message) VALUES (%s,%s,%s,'error',%s)",
                                 (amc["amc_id"], ref.url, me, repr(e)[:500]))
                    raise_issue(conn, "fetch_or_load_error", "error", amc_id=amc["amc_id"], as_of_date=me,
                                details={"url": ref.url, "error": repr(e)[:500]}, dedupe=f"err:{short_code}:{me}:{ref.url[-80:]}")
                    conn.commit()
            if got:
                res["months_found"] += 1
                conn.execute("UPDATE qa_issue SET status='resolved', resolution_note='file found on later run' "
                             "WHERE dedupe_key=%s AND status='open'", (f"miss:{short_code}:{me}",))
            else:
                res["months_missing"].append(str(me))
                raise_issue(conn, "month_missing", "error", amc_id=amc["amc_id"], as_of_date=me,
                            details={"reason": "file(s) found but no portfolio sheet loaded", "urls": [r.url for r in refs]},
                            dedupe=f"miss:{short_code}:{me}")
            conn.commit()
        loader.continuity_pass(conn, amc["amc_id"])
        recon.reconcile(conn, amc_id=amc["amc_id"])
        res["scheme_months_absent"] = recon.coverage_gaps(conn, amc["amc_id"], months)
        _note(conn, amc, res["status"])
        conn.commit()
        return res


def _note(conn, amc, status):
    conn.execute("UPDATE amc_adapter SET last_run_at=now(), last_status=%s WHERE amc_id=%s", (status, amc["amc_id"]))
