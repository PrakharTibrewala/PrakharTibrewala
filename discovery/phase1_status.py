"""Generate docs/PHASE1_STATUS.md from the database (per-AMC coverage, QA, adapter notes)."""
from datetime import date
from mflens import db
from mflens.adapters import load_configs
from mflens.runner import last_n_month_ends

W = last_n_month_ends(12)
cfgs = load_configs()
with db.connect() as c:
    rows = c.execute("""
      WITH s AS (SELECT a.short_code, a.amfi_mf_label, a.amc_id FROM amc a WHERE a.amfi_mf_label IS NOT NULL),
      snap AS (SELECT rf.amc_id, ps.as_of_date, ps.recon_status, ps.scheme_id FROM portfolio_snapshot ps JOIN raw_file rf USING (raw_file_id)
               WHERE ps.as_of_date = ANY(%s)),
      live AS (SELECT amc_id, COUNT(*) n FROM scheme WHERE is_live AND scheme_type='Open Ended' AND scope_tier IN ('A','B') GROUP BY 1)
      SELECT s.short_code, s.amfi_mf_label, COALESCE(live.n,0) live_ab,
             COUNT(DISTINCT snap.as_of_date) months,
             COUNT(snap.*) snapshots,
             COUNT(snap.*) FILTER (WHERE recon_status='pass') pass,
             COUNT(snap.*) FILTER (WHERE recon_status='fail') fail,
             COUNT(DISTINCT (snap.scheme_id, snap.as_of_date)) FILTER (WHERE recon_status='pass') scheme_months_pass,
             (SELECT COUNT(*) FROM qa_issue q WHERE q.amc_id=s.amc_id AND q.status='open') qa_open
      FROM s LEFT JOIN snap ON snap.amc_id=s.amc_id LEFT JOIN live ON live.amc_id=s.amc_id
      GROUP BY s.short_code, s.amfi_mf_label, live.n, s.amc_id ORDER BY live_ab DESC""", (W,)).fetchall()
    tot = c.execute("""SELECT check_name, severity, COUNT(*) n FROM qa_issue WHERE status='open' GROUP BY 1,2 ORDER BY 3 DESC""").fetchall()
    h = c.execute("SELECT COUNT(*) n, COUNT(DISTINCT isin) i FROM holding").fetchone()

out = [f"# Phase 1 status (generated {date.today()})", "",
       f"Window: {W[0]} → {W[-1]} (12 month-ends). Holdings rows: {h['n']:,}; distinct ISINs: {h['i']:,}.", "",
       "| AMC | live A+B schemes | months loaded /12 | snapshots | pass | fail (QA) | scheme-months passing | open QA | adapter / note |",
       "|---|---|---|---|---|---|---|---|---|"]
for r in rows:
    cfg = cfgs.get(r["short_code"], {})
    note = cfg.get("note") or cfg.get("adapter", "")
    if not cfg.get("enabled", True):
        note = "DISABLED: " + note
    out.append(f"| {r['amfi_mf_label']} | {r['live_ab']} | {r['months']} | {r['snapshots']} | {r['pass']} | {r['fail']} | "
               f"{r['scheme_months_pass']} | {r['qa_open']} | {note} |")
out += ["", "## Open QA queue", "", "| check | severity | open |", "|---|---|---|"]
out += [f"| {t['check_name']} | {t['severity']} | {t['n']} |" for t in tot]
open("docs/PHASE1_STATUS.md", "w").write("\n".join(out) + "\n")
print("\n".join(out[:8]))
