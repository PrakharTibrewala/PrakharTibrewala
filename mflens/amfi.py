"""AMFI ingestion: scheme master -> amc/scheme/scheme_plan; NAVAll -> liveness + nav_daily; cap lists."""
from __future__ import annotations
import io, logging, re
from datetime import date, timedelta
import pandas as pd
from . import fetch, rawstore, browser
from .amc_registry import AMCS
from .categories import canon

log = logging.getLogger(__name__)
SCHEME_MASTER_URL = "https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0"
NAVALL_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
CAP_PAGE = "https://www.amfiindia.com/otherdata/categorisation-of-stocks"
ISIN_RX = re.compile(r"IN[A-Z0-9]{9}\d")


def upsert_amcs(conn):
    for name, label, code in AMCS:
        conn.execute("""INSERT INTO amc(amfi_name, amfi_mf_label, short_code) VALUES (%s,%s,%s)
                        ON CONFLICT (amfi_name) DO UPDATE SET amfi_mf_label=EXCLUDED.amfi_mf_label,
                                                              short_code=EXCLUDED.short_code""", (name, label, code))


def _d(s):
    try:
        return pd.to_datetime(str(s).strip(), format="%d-%b-%Y").date()
    except (ValueError, TypeError):
        return None


def parse_navall(text: str) -> pd.DataFrame:
    rows = [l.split(";") for l in text.splitlines() if l.count(";") >= 7]
    df = pd.DataFrame([r[:8] for r in rows[1:]], columns=["code", "isin1", "isin2", "name", "plan", "option", "nav", "date"])
    df["code"] = pd.to_numeric(df["code"], errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")   # 'N.A.' -> NaN -> NULL (never filled)
    df["date"] = pd.to_datetime(df["date"].str.strip(), format="%d-%b-%Y", errors="coerce")
    return df.dropna(subset=["code"])


def ingest_masters(conn) -> dict:
    upsert_amcs(conn)
    amc_ids = {r["amfi_name"]: r["amc_id"] for r in conn.execute("SELECT amc_id, amfi_name FROM amc")}

    nav_raw = fetch.download(conn, NAVALL_URL, kind="nav")
    nav = parse_navall(rawstore.path_of(nav_raw).read_text(encoding="utf-8", errors="replace"))
    asof = nav["date"].max()
    live = set(nav.loc[nav["date"] >= asof - pd.Timedelta(days=10), "code"].astype(int))
    for r in nav.dropna(subset=["date"]).itertuples():
        conn.execute("""INSERT INTO nav_daily(plan_code, nav_date, nav, raw_file_id) VALUES (%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING""",
                     (int(r.code), r.date.date(), None if pd.isna(r.nav) else float(r.nav), nav_raw["raw_file_id"]))

    sm_raw = fetch.download(conn, SCHEME_MASTER_URL, kind="scheme_master", original_name="scheme_master.csv")
    m = pd.read_csv(rawstore.path_of(sm_raw), dtype=str)
    m.columns = [c.strip() for c in m.columns]
    m = m.apply(lambda s: s.str.strip())
    m["code"] = m["Code"].astype(int)
    unknown = set(m["AMC"]) - set(amc_ids)
    if unknown:
        raise RuntimeError(f"AMCs missing from amc_registry.py: {sorted(unknown)}")

    n_s = n_p = 0
    for (amc, sname), g in m.groupby(["AMC", "Scheme Name"]):
        sid = int(g["code"].min())
        cat_raw = " || ".join(sorted(set(g["Scheme Category"].dropna())))
        c, tier = canon(g["Scheme Category"].iloc[0])
        conn.execute("""INSERT INTO scheme(scheme_id, amc_id, scheme_name, category_raw, category_canonical, scope_tier,
                                           scheme_type, launch_date, is_live, updated_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                        ON CONFLICT (scheme_id) DO UPDATE SET scheme_name=EXCLUDED.scheme_name,
                          category_raw=EXCLUDED.category_raw, category_canonical=EXCLUDED.category_canonical,
                          scope_tier=EXCLUDED.scope_tier, scheme_type=EXCLUDED.scheme_type, is_live=EXCLUDED.is_live,
                          updated_at=now()""",
                     (sid, amc_ids[amc], sname, cat_raw, c, tier, g["Scheme Type"].iloc[0],
                      _d(g["Launch Date"].iloc[0]), bool(set(g["code"]) & live)))
        n_s += 1
        for r in g.itertuples():
            isins = ISIN_RX.findall(str(r[10]) if len(r) > 10 else "")
            conn.execute("""INSERT INTO scheme_plan(plan_code, scheme_id, plan_nav_name, isin_payout_or_growth, isin_reinvest, is_live)
                            VALUES (%s,%s,%s,%s,%s,%s)
                            ON CONFLICT (plan_code) DO UPDATE SET scheme_id=EXCLUDED.scheme_id, plan_nav_name=EXCLUDED.plan_nav_name,
                              isin_payout_or_growth=EXCLUDED.isin_payout_or_growth, isin_reinvest=EXCLUDED.isin_reinvest,
                              is_live=EXCLUDED.is_live""",
                         (r.code, sid, r[6], isins[0] if isins else None, isins[1] if len(isins) > 1 else None, r.code in live))
            n_p += 1
    return {"schemes": n_s, "plans": n_p, "nav_asof": str(asof.date()), "live_plan_codes": len(live)}


# ---------------------------------------------------------------- cap classification
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def cap_period_from_url(url: str) -> date | None:
    """Period end (Jun 30 / Dec 31) from AMFI's irregular file names."""
    u = re.sub(r"%20|[_\-.]", " ", url.lower())
    yrs = re.findall(r"(20\d\d)", u)
    if not yrs:
        return None
    y = int(yrs[-1])
    # "Jul-Dec", "31Dec", "Dec2025" -> H2 ; "Jan-June", "30Jun", "June2022" -> H1
    tail = u[u.rfind("capitali"):] if "capitali" in u else u
    if re.search(r"jul\s*-?\s*dec|31\s*dec|dec\s*20\d\d|dec\s*\d{4}|ended\s*31dec", tail):
        return date(y, 12, 31)
    if re.search(r"jan\s*-?\s*jun|30\s*jun|jun\w*\s*20\d\d|ended\s*30jun", tail):
        return date(y, 6, 30)
    return None


def list_cap_files() -> list[tuple[date, str]]:
    with browser.page() as pg:
        pg.goto(CAP_PAGE, wait_until="networkidle", timeout=90000)
        # expand every year accordion so all links render
        for el in pg.locator("text=/^20\\d\\d$/").all():
            try:
                el.click(timeout=2000); pg.wait_for_timeout(300)
            except Exception:
                pass
        ls = browser.links(pg, r"\.xlsx(\?|$)")
    out = {}
    for _, href in ls:
        p = cap_period_from_url(href)
        if p:
            out.setdefault(p, href)
    return sorted(out.items())


def ingest_cap_file(conn, period_end: date, url: str) -> int:
    raw = fetch.download(conn, url, kind="cap_list", period_hint=period_end)
    df = pd.read_excel(rawstore.path_of(raw), header=None, dtype=object)
    hdr = next(i for i in range(15) if any(str(v).strip().upper() == "ISIN" for v in df.iloc[i]))
    cols = [str(c).strip() for c in df.iloc[hdr]]
    body = df.iloc[hdr + 1:]
    def col(rx):
        return next((i for i, c in enumerate(cols) if re.search(rx, c, re.I)), None)
    ci_isin, ci_name, ci_rank = col(r"^ISIN$"), col(r"company"), col(r"sr\.?\s*no")
    ci_cat, ci_avg = col(r"categori"), col(r"average of all")
    ci_bse, ci_nse = col(r"^BSE Symbol"), col(r"^NSE Symbol")
    n = 0
    seen: set[str] = set()
    conn.execute("DELETE FROM security_cap_bucket WHERE period_end=%s AND raw_file_id=%s", (period_end, raw["raw_file_id"]))
    for i, r in body.iterrows():
        isin = str(r.iloc[ci_isin]).strip()
        if not ISIN_RX.fullmatch(isin) or ci_cat is None or pd.isna(r.iloc[ci_cat]):
            continue
        dup = isin in seen
        seen.add(isin)
        rank = pd.to_numeric(r.iloc[ci_rank], errors="coerce") if ci_rank is not None else None
        avg = pd.to_numeric(r.iloc[ci_avg], errors="coerce") if ci_avg is not None else None
        ins = conn.execute("""INSERT INTO security_cap_bucket(isin, period_end, rank, bucket, avg_mcap_cr, raw_file_id, source_row)
                        VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (isin, period_end) DO NOTHING RETURNING isin""",
                     (isin, period_end, None if pd.isna(rank) else int(rank), str(r.iloc[ci_cat]).strip(),
                      None if avg is None or pd.isna(avg) else float(avg), raw["raw_file_id"], int(i) + 1)).fetchone()
        if dup:   # duplicate ISIN inside AMFI's list: keep first, never drop silently
            from .qa import raise_issue
            raise_issue(conn, "cap_list_duplicate_isin", "warning", raw_file_id=raw["raw_file_id"],
                        details={"isin": isin, "period_end": str(period_end), "row": int(i) + 1,
                                 "bucket": str(r.iloc[ci_cat]).strip(), "kept": "first occurrence"},
                        dedupe=f"capdup:{period_end}:{isin}:{int(i) + 1}")
        sym = lambda c: (None if c is None or pd.isna(r.iloc[c]) or str(r.iloc[c]).strip() in ("-", "") else str(r.iloc[c]).strip())
        conn.execute("""INSERT INTO security_master(isin, company_name, nse_symbol, bse_symbol, source)
                        VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT (isin) DO UPDATE SET
                          company_name=COALESCE(security_master.company_name, EXCLUDED.company_name),
                          nse_symbol=COALESCE(security_master.nse_symbol, EXCLUDED.nse_symbol),
                          bse_symbol=COALESCE(security_master.bse_symbol, EXCLUDED.bse_symbol)""",
                     (isin, None if ci_name is None else str(r.iloc[ci_name]).strip(), sym(ci_nse), sym(ci_bse),
                      f"amfi_cap_list_{period_end}"))
        n += 1
    return n
