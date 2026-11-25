"""Phase 0 discovery: build the scheme-level universe of equity-oriented open-ended schemes
from the AMFI scheme master + AMFI NAVAll (liveness). Not app code; reproducible evidence only.

Inputs : data/raw/amfi/scheme_master.csv  (https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0)
         data/raw/amfi/NAVAll.txt         (https://portal.amfiindia.com/spages/NAVAll.txt)
Outputs: docs/phase0/equity_schemes.csv, docs/phase0/category_map.csv, stdout summary
"""
import re, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/amfi"
OUT = ROOT / "docs/phase0"

# ---- category normalisation: AMFI master carries both legacy ("Equity Scheme - X") and
# post-Feb-2026 ("Equity Schemes - X") strings for the same SEBI category.
CANON = [
    # (regex on raw AMFI category, canonical SEBI category, scope tier)
    (r"Equity Schemes? - Multi Cap", "Equity: Multi Cap", "A_active_equity"),
    (r"Equity Schemes? - Large Cap", "Equity: Large Cap", "A_active_equity"),
    (r"Equity Schemes? - Large & Mid Cap", "Equity: Large & Mid Cap", "A_active_equity"),
    (r"Equity Schemes? - Mid Cap", "Equity: Mid Cap", "A_active_equity"),
    (r"Equity Schemes? - Small Cap", "Equity: Small Cap", "A_active_equity"),
    (r"Equity Schemes? - Flexi Cap", "Equity: Flexi Cap", "A_active_equity"),
    (r"Equity Schemes? - Dividend Yield", "Equity: Dividend Yield", "A_active_equity"),
    (r"Equity Schemes? - Value", "Equity: Value", "A_active_equity"),
    (r"Equity Schemes? - Contra", "Equity: Contra", "A_active_equity"),
    (r"Equity Schemes? - Focused", "Equity: Focused", "A_active_equity"),
    (r"Equity Schemes - Sectoral Fund", "Equity: Sectoral", "A_active_equity"),
    (r"Equity Schemes - Thematic Fund", "Equity: Thematic", "A_active_equity"),
    (r"Equity Scheme - Sectoral/ Thematic", "Equity: Sectoral/Thematic (legacy label)", "A_active_equity"),
    (r"Equity Schemes? - ELSS", "Equity: ELSS", "A_active_equity"),
    (r"Hybrid Schemes? - Aggressive Hybrid", "Hybrid: Aggressive", "B_hybrid_equity"),
    (r"Hybrid Schemes? - Balanced Hybrid", "Hybrid: Balanced", "B_hybrid_equity"),
    (r"Hybrid Schemes? - (Dynamic Asset Allocation|Balanced Advantage)", "Hybrid: BAF/DAA", "B_hybrid_equity"),
    (r"Hybrid Schemes? - Multi Asset", "Hybrid: Multi Asset", "B_hybrid_equity"),
    (r"Hybrid Schemes? - Equity Savings", "Hybrid: Equity Savings", "B_hybrid_equity"),
    (r"Hybrid Schemes? - Arbitrage", "Hybrid: Arbitrage", "C_hedged_or_low_equity"),
    (r"Hybrid Schemes? - Conservative", "Hybrid: Conservative", "C_hedged_or_low_equity"),
    (r"Life Cycle Funds", "Life Cycle", "B_hybrid_equity"),
    (r"Solution Oriented|Children|Retirement", "Solution Oriented (discontinued Feb-2026)", "B_hybrid_equity"),
    (r"Index Funds - Equity|Exchange Traded Funds \(ETFs\) - Equity ETF", "Passive: Equity Index/ETF", "P_passive_equity"),
    (r"Other Scheme - Index Funds|Other Scheme - Other\s+ETFs|Exchange Traded Funds \(ETFs\) - Other ETF",
     "Passive: Index/ETF (legacy label, asset class unknown)", "P_passive_mixed"),
]

def canon(cat: str):
    for rx, c, tier in CANON:
        if re.search(rx, cat):
            return c, tier
    return None, "X_out_of_scope"

def main():
    m = pd.read_csv(RAW / "scheme_master.csv", dtype=str)
    m.columns = [c.strip() for c in m.columns]
    m = m[m["Scheme Type"].str.strip() == "Open Ended"].copy()
    m["Code"] = m["Code"].str.strip()

    # liveness from NAVAll: codes with a NAV row
    nav_rows = [l.split(";") for l in (RAW / "NAVAll.txt").read_text(encoding="utf-8", errors="replace").splitlines() if l.count(";") >= 7]
    nav = pd.DataFrame(nav_rows[1:], columns=[c.strip() for c in nav_rows[0]][:len(nav_rows[1])])
    nav["Date"] = pd.to_datetime(nav["Date"].str.strip(), format="%d-%b-%Y", errors="coerce")
    asof = nav["Date"].max()
    live_codes = set(nav.loc[nav["Date"] >= asof - pd.Timedelta(days=10), "Scheme Code"].str.strip())

    m[["category_canonical", "scope_tier"]] = m["Scheme Category"].apply(lambda c: pd.Series(canon(c)))
    m["is_live_plan"] = m["Code"].isin(live_codes)

    g = (m.groupby(["AMC", "Scheme Name"], as_index=False)
           .agg(category_raw=("Scheme Category", lambda s: " || ".join(sorted(set(s)))),
                category_canonical=("category_canonical", "first"),
                scope_tier=("scope_tier", "first"),
                n_plan_codes=("Code", "nunique"),
                plan_codes=("Code", lambda s: " ".join(sorted(set(s), key=int))),
                min_plan_code=("Code", lambda s: min(s, key=int)),
                launch_date=("Launch Date", "first"),
                n_live_plans=("is_live_plan", "sum")))
    g["is_live"] = g["n_live_plans"] > 0
    g["amfi_master_category_conflict"] = g["category_raw"].str.contains(r"\|\|")

    cmap = (m.groupby("Scheme Category").agg(category_canonical=("category_canonical", "first"),
            scope_tier=("scope_tier", "first"), n_plan_codes=("Code", "nunique")).reset_index())
    OUT.mkdir(parents=True, exist_ok=True)
    cmap.sort_values(["scope_tier", "category_canonical"]).to_csv(OUT / "category_map.csv", index=False)

    scope = g[g["scope_tier"] != "X_out_of_scope"].sort_values(["scope_tier", "category_canonical", "AMC", "Scheme Name"])
    scope.to_csv(OUT / "equity_schemes.csv", index=False)

    live = scope[scope["is_live"]]
    print(f"NAVAll as-of: {asof.date()}  live plan codes: {len(live_codes)}")
    print(f"In-scope schemes (all): {len(scope)}  live: {len(live)}  dead/merged: {len(scope)-len(live)}")
    print(f"Schemes with conflicting category strings across plans: {int(scope['amfi_master_category_conflict'].sum())}")
    piv = live.pivot_table(index="category_canonical", columns="scope_tier", values="Scheme Name", aggfunc="count", fill_value=0)
    print(piv.to_string())
    print("\nLive in-scope schemes per AMC (top 15):")
    print(live.groupby("AMC").size().sort_values(ascending=False).head(15).to_string())

if __name__ == "__main__":
    sys.exit(main())
