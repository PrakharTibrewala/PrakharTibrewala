# MF Mandate Lens

Buy-side client intelligence for an Indian sell-side research desk. For every equity-oriented Indian mutual fund scheme it
shows holdings, concentration, beta (disclosed / NAV-based / holdings-based), risk, the SEBI and SID mandate, and how much
room the scheme has to add a given stock. It produces a Meeting Brief (Excel/PDF), stock-fit, reverse-pitch, AMC roll-up,
and month-on-month changes.

## Status

| Phase | Scope | Status |
|---|---|---|
| 0 Discovery | Verify sources, AMC table, scheme universe, SEBI rules with citations | **Done, awaiting review** ([report](docs/phase0/PHASE0_REPORT.md)) |
| 1 Holdings pipeline | Top-10 AMC adapters, 12 months, security master, reconciliation, QA queue | Not started. Blocked on decisions D-3, D-6 to D-10 in [DECISIONS.md](DECISIONS.md) |
| 2 Meeting Brief | Scheme profile, concentration, MoM, AMC roll-up, Excel export | Not started |
| 3 Risk | NAV/TRI/prices, three beta views, risk metrics | Not started |
| 4 Mandate and sizing | Rules table, SID extraction and review, constraint and sizing engines | Not started |
| 5 Rollout | Remaining AMCs, scheduling, PDF, MCP server | Not started |

## Repository layout (so far)

```
DATA_SOURCES.md          every source: URL, format, cadence, quirks, verification status
DECISIONS.md             choices made and open decisions
discovery/               Phase 0 evidence scripts (not app code)
  build_scheme_universe.py   AMFI master + NAVAll → docs/phase0/equity_schemes.csv
  browser/*.js               Playwright probes for JS-rendered sites (AMFI, AMC pages)
docs/phase0/             Phase 0 outputs (CSV/JSON) and report
data/raw/                downloaded source files (git-ignored; see docs/phase0/raw_manifest.csv)
```

## Reproducing Phase 0

```bash
mkdir -p data/raw/amfi
```

```bash
curl -A "Mozilla/5.0" -o data/raw/amfi/scheme_master.csv "https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0"
```

```bash
curl -A "Mozilla/5.0" -o data/raw/amfi/NAVAll.txt "https://portal.amfiindia.com/spages/NAVAll.txt"
```

```bash
python3 discovery/build_scheme_universe.py
```

```bash
node discovery/browser/amfi_portfolio_links.js
```

## Setup, monthly refresh, and adding an AMC adapter

These sections arrive with Phase 1, when the `mflens/` package, the DB schema, and the adapter registry exist.
