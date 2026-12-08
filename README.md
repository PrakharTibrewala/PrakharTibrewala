# MF Mandate Lens

Buy-side client intelligence for an Indian sell-side research desk. For every equity-oriented Indian mutual fund scheme it
shows holdings, concentration, beta (disclosed / NAV-based / holdings-based), risk, the SEBI and SID mandate, and how much
room the scheme has to add a given stock. It produces a Meeting Brief (Excel/PDF), stock-fit, reverse-pitch, AMC roll-up,
and month-on-month changes.

## Status

| Phase | Scope | Status |
|---|---|---|
| 0 Discovery | Sources, AMC table, scheme universe, SEBI 2026 rules with citations | Done ([report](docs/phase0/PHASE0_REPORT.md)) |
| 1 Holdings pipeline | Adapters for all AMCs, 12 months, security master, reconciliation, QA queue | Done (90% of in-scope scheme-months pass; the rest are in the QA queue), see [`docs/PHASE1_STATUS.md`](docs/PHASE1_STATUS.md) |
| 2 Meeting Brief | Scheme profile, concentration, MoM, AMC roll-up, Excel export | **First cut done**: `mflens brief`, `mflens briefs`, `mflens rollup` (definitions D-29/D-30 await review) |
| 3 Risk | NAV/TRI/prices, three beta views, risk metrics | Not started |
| 4 Mandate and sizing | Rules table, SID extraction and review, constraint and sizing engines | Not started |
| 5 Rollout | Scheduling, PDF, MCP server | Not started |

## Setup

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL 14+, and Chromium for Playwright (for JS-heavy AMC sites).

Install the package and its dev dependencies:

```bash
uv venv --python 3.12
```

```bash
uv pip install -e ".[dev]"
```

```bash
uv run playwright install chromium
```

Create the database. The defaults are user and password `mflens`, database `mflens` on localhost.

```bash
createuser -s mflens && createdb -O mflens mflens
```

```bash
psql -c "ALTER ROLE mflens PASSWORD 'mflens'"
```

Configuration is environment variables only:

| Variable | Default | Meaning |
|---|---|---|
| `MFLENS_DATABASE_URL` | `postgresql://mflens:mflens@localhost:5432/mflens` | Postgres |
| `MFLENS_RAW_DIR` | `~/Desktop/mflens_raw` if a Desktop exists, else `./data/raw_store` | Immutable raw-file archive (write-once, read-only files, SHA-256 named) |
| `MFLENS_CHROMIUM` | Playwright's bundled Chromium | Browser binary path |
| `MFLENS_MIN_DELAY_S` | `1.5` | Minimum seconds between requests to the same host |
| `MFLENS_WEIGHT_TOL_PP` | `1.0` | Reconciliation tolerance for % NAV summing to 100 (percentage points) |

First run:

```bash
uv run mflens init
```

```bash
uv run mflens masters
```

`init` creates or upgrades the schema and syncs the AMC registry and adapter configs. `masters` loads the AMFI scheme master,
NAV liveness, every half-yearly AMFI large/mid/small-cap list, and the NSE equity list.

## Monthly refresh

Run all AMCs for the last 12 month-ends whose 10-day disclosure deadline has passed:

```bash
uv run mflens refresh
```

To run selected AMCs, or to force a re-download (normally files already in the raw store are reused):

```bash
uv run mflens refresh --amc sbi --amc hdfc --months 12
```

```bash
uv run mflens refresh --amc sbi --reload
```

Each AMC is isolated. A broken site is logged to `fetch_log`, and every month that couldn't be fetched becomes a
`month_missing` QA issue. Nothing else stops.

Review and fix:

```bash
uv run mflens qa
```

```bash
uv run mflens qa --check scheme_unmapped
```

```bash
uv run mflens alias sbi "SBI Resurgent India Opportunities Scheme" 123456
```

```bash
uv run mflens remap --amc sbi
```

```bash
uv run mflens coverage
```

- `qa` summarises the open QA queue; `qa --check X` lists the issues for one check.
- `alias` maps a sheet title to an AMFI `scheme_id` by hand, and the mapping is stored as verified.
- `remap` re-matches sheets to schemes and re-reconciles without re-parsing files.
- `coverage` is the acceptance report: every live scheme-month passes or sits in the QA queue.

## Data model essentials

- `scheme_id` is the **lowest AMFI plan code** of the scheme. Every other plan code (Direct, Regular, IDCW) maps to it through `scheme_plan`.
- `raw_file` records every downloaded file (and every ZIP member) with source URL, timestamp and SHA-256.
  `portfolio_snapshot` is one (file, sheet), and `holding` keeps the **Excel row number** of every value.
- `% NAV` is stored in percent. The verbatim number is in `pct_nav_raw`, and the unit detected per sheet is in `portfolio_snapshot.pct_unit`.
- A blank or "*" (meaning "< 0.01%") is stored as NULL, never 0, and nothing is filled or interpolated.
- `v_portfolio` gives one passing snapshot per scheme-month. Failing ones stay visible in `qa_issue`.

## Adding an AMC adapter

1. Add the AMC to `mflens/amc_registry.py` if it is new: AMFI master name, AMFI disclosure-page label, and a short code.
2. Find where its month-end portfolio files are listed (the AMFI portfolio-disclosure page links to each AMC). Then run:

   ```bash
   python discovery/dump_links.py <code>
   ```

   This shows every spreadsheet link the page yields, including links delivered by its JSON APIs.
3. Add an entry to `mflens/adapters/config.py`. Most AMCs need only configuration:
   - `link_page` with `pages`, `browser`, `include` and `exclude` regexes;
   - `clicks` for tabs or year buttons;
   - `iterate_selects` for year/month dropdowns;
   - `capture_xhr` for SPA sites;
   - `per_scheme_files` if the AMC publishes one file per scheme.

   If the site exposes a document API, use `json_list`, or write a small subclass in `mflens/adapters/custom.py`
   (see `hdfc_api`, `axis_api`, `quant_api`).
4. Check what it finds, without downloading:

   ```bash
   uv run mflens discover <code>
   ```

   Then load the data:

   ```bash
   uv run mflens refresh --amc <code>
   ```
5. If the format is new, add a trimmed fixture (1–2 sheets, values untouched) to `tests/fixtures/` and a case in `tests/test_parser.py`.

The parser (`mflens/parsing/format4c.py`) is shared by every AMC. It reads SEBI's Format 4C layout: it finds the header row,
the columns, the sections, the % unit (percent vs fraction) and the value unit (₹ lakh/crore), and stops at the grand total so
that the derivative notes printed below it are never read as holdings.

## Tests

```bash
uv run pytest
```

## Repository layout

```
mflens/                 backend package (CLI: mflens)
  migrations/           SQL schema (forward-only)
  amfi.py secmaster.py  AMFI masters, cap lists, NSE equity list
  parsing/format4c.py   portfolio parser
  adapters/             base + config + custom adapters (one per AMC)
  loader.py matching.py recon.py runner.py qa.py rawstore.py fetch.py
discovery/              evidence and diagnostic scripts (Phase 0 and adapter development)
docs/                   phase reports, discovery outputs
tests/                  pytest + fixtures from 6 AMCs
DATA_SOURCES.md DECISIONS.md
```
