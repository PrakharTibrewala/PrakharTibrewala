-- MF Mandate Lens: initial schema (Postgres; kept portable — no Postgres-only types except JSONB,
-- which maps to JSON/TEXT elsewhere).
-- Integrity conventions:
--   * Disclosed values and derived values live in separate tables/columns.
--   * NULL means "not disclosed". Nothing is ever filled, interpolated or allocated.
--   * Every parsed number traces to raw_file + sheet + excel row (holding.source_*).

CREATE TABLE IF NOT EXISTS schema_migration (
    version     TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- reference
CREATE TABLE IF NOT EXISTS amc (
    amc_id          SERIAL PRIMARY KEY,
    amfi_name       TEXT NOT NULL UNIQUE,      -- name as in AMFI scheme master ("SBI Funds Management Limited")
    amfi_mf_label   TEXT UNIQUE,               -- name on AMFI portfolio-disclosure page ("SBI Mutual Fund")
    short_code      TEXT UNIQUE,               -- our adapter key ("sbi")
    website         TEXT
);

CREATE TABLE IF NOT EXISTS scheme (
    scheme_id           INTEGER PRIMARY KEY,   -- = lowest AMFI plan code of the scheme (stable, human-recognisable)
    amc_id              INTEGER NOT NULL REFERENCES amc(amc_id),
    scheme_name         TEXT NOT NULL,         -- as in AMFI master
    category_raw        TEXT,                  -- AMFI string, verbatim
    category_canonical  TEXT,                  -- see docs/phase0/category_map.csv
    scope_tier          TEXT,                  -- A/B/C/P/X (DECISIONS D-4)
    scheme_type         TEXT,                  -- Open Ended / Close Ended / Interval
    launch_date         DATE,
    benchmark           TEXT,                  -- from SID/factsheet later; NULL until disclosed
    is_live             BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (amc_id, scheme_name)
);

CREATE TABLE IF NOT EXISTS scheme_plan (
    plan_code       INTEGER PRIMARY KEY,       -- AMFI scheme code (per plan/option)
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    plan_nav_name   TEXT,
    isin_payout_or_growth TEXT,
    isin_reinvest   TEXT,
    is_live         BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_scheme_plan_scheme ON scheme_plan(scheme_id);

-- Names an AMC uses for a scheme inside its own files (sheet titles / header rows), mapped once,
-- reviewed by a human when not an exact match.
CREATE TABLE IF NOT EXISTS scheme_alias (
    amc_id      INTEGER NOT NULL REFERENCES amc(amc_id),
    alias_norm  TEXT NOT NULL,                 -- normalised alias text
    scheme_id   INTEGER REFERENCES scheme(scheme_id),  -- NULL = known non-equity/unmapped placeholder
    method      TEXT NOT NULL,                 -- exact | normalised | fuzzy | manual
    score       NUMERIC,
    verified    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (amc_id, alias_norm)
);

CREATE TABLE IF NOT EXISTS fund_manager (
    fund_manager_id SERIAL PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS scheme_manager (
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    fund_manager_id INTEGER NOT NULL REFERENCES fund_manager(fund_manager_id),
    managing_since  DATE,
    managing_until  DATE,
    source_raw_file_id BIGINT,
    source_ref      TEXT,
    PRIMARY KEY (scheme_id, fund_manager_id, managing_since)
);

-- ---------------------------------------------------------------- provenance
CREATE TABLE IF NOT EXISTS raw_file (
    raw_file_id     BIGSERIAL PRIMARY KEY,
    sha256          TEXT NOT NULL,
    source_url      TEXT,                      -- NULL for archive members (see parent)
    parent_raw_file_id BIGINT REFERENCES raw_file(raw_file_id),
    member_name     TEXT,                      -- path inside parent archive
    original_name   TEXT,
    stored_path     TEXT NOT NULL,             -- relative to MFLENS_RAW_DIR
    bytes           BIGINT NOT NULL,
    content_type    TEXT,
    kind            TEXT NOT NULL,             -- portfolio | scheme_master | nav | cap_list | bhavcopy | regulation | ...
    amc_id          INTEGER REFERENCES amc(amc_id),
    period_hint     DATE,                      -- e.g. month-end the file claims to cover
    downloaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (sha256, source_url, member_name)
);
CREATE INDEX IF NOT EXISTS ix_raw_file_sha ON raw_file(sha256);

-- ---------------------------------------------------------------- adapters & runs
CREATE TABLE IF NOT EXISTS amc_adapter (
    amc_id          INTEGER PRIMARY KEY REFERENCES amc(amc_id),
    adapter_key     TEXT NOT NULL,             -- python adapter class key
    discovery_url   TEXT,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    config          JSONB NOT NULL DEFAULT '{}'::jsonb,
    status_note     TEXT,                      -- e.g. "blocked: Akamai 403 from datacenter IP"
    last_run_at     TIMESTAMPTZ,
    last_status     TEXT
);

CREATE TABLE IF NOT EXISTS fetch_log (
    fetch_id        BIGSERIAL PRIMARY KEY,
    run_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    amc_id          INTEGER REFERENCES amc(amc_id),
    url             TEXT,
    month_end       DATE,
    outcome         TEXT NOT NULL,             -- downloaded | cached | not_found | blocked | error
    http_status     INTEGER,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    message         TEXT
);

-- ---------------------------------------------------------------- holdings (DISCLOSED)
CREATE TABLE IF NOT EXISTS portfolio_snapshot (
    snapshot_id     BIGSERIAL PRIMARY KEY,
    scheme_id       INTEGER REFERENCES scheme(scheme_id),   -- NULL until the sheet is mapped (then QA)
    as_of_date      DATE NOT NULL,
    raw_file_id     BIGINT NOT NULL REFERENCES raw_file(raw_file_id),
    sheet_name      TEXT NOT NULL,
    scheme_title_in_file TEXT,                 -- verbatim, for mapping audit
    pct_unit        TEXT,                      -- percent | fraction (as detected in the file)
    value_unit      TEXT,                      -- e.g. 'Rs lakh' as read from header
    reported_total_pct  NUMERIC,               -- grand total % as printed in file (NULL if absent)
    reported_net_assets_lakh NUMERIC,          -- grand total MV as printed (NULL if absent)
    n_holdings      INTEGER,
    parser_version  TEXT NOT NULL,
    parsed_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    recon_status    TEXT,                      -- pass | fail | pending
    UNIQUE (raw_file_id, sheet_name)
);
CREATE INDEX IF NOT EXISTS ix_snapshot_scheme_date ON portfolio_snapshot(scheme_id, as_of_date);

CREATE TABLE IF NOT EXISTS holding (
    holding_id      BIGSERIAL PRIMARY KEY,
    snapshot_id     BIGINT NOT NULL REFERENCES portfolio_snapshot(snapshot_id) ON DELETE CASCADE,
    source_row      INTEGER NOT NULL,          -- 1-based excel row in sheet
    section         TEXT,                      -- verbatim section heading path ("EQUITY & EQUITY RELATED > Listed")
    instrument_type TEXT NOT NULL,             -- equity | debt | money_market | derivative | reit_invit | mf_units | cash_treps | net_current_assets | other
    instrument_name TEXT,
    isin            TEXT,
    industry_or_rating TEXT,                   -- as disclosed
    quantity        NUMERIC,                   -- NULL if not disclosed
    market_value_lakh NUMERIC,                 -- NULL if not disclosed
    pct_nav         NUMERIC,                   -- always in PERCENT (converted from fraction if pct_unit=fraction; raw kept below)
    pct_nav_raw     NUMERIC,                   -- verbatim number from file
    extra           JSONB                      -- YTM, YTC, maturity etc. verbatim
);
CREATE INDEX IF NOT EXISTS ix_holding_snapshot ON holding(snapshot_id);
CREATE INDEX IF NOT EXISTS ix_holding_isin ON holding(isin);

-- ---------------------------------------------------------------- securities
CREATE TABLE IF NOT EXISTS security_master (
    isin            TEXT PRIMARY KEY,
    company_name    TEXT,
    nse_symbol      TEXT,
    bse_symbol      TEXT,
    nse_series      TEXT,
    face_value      NUMERIC,
    listing_date    DATE,
    sector          TEXT,                      -- our mapping (NULL until mapped)
    source          TEXT,                      -- which file populated it
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS security_cap_bucket (
    isin            TEXT NOT NULL,
    period_end      DATE NOT NULL,             -- 6-month window end (Jun 30 / Dec 31)
    rank            INTEGER,
    bucket          TEXT NOT NULL,             -- Large Cap | Mid Cap | Small Cap (verbatim AMFI)
    avg_mcap_cr     NUMERIC,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    source_row      INTEGER,
    PRIMARY KEY (isin, period_end)
);

-- ---------------------------------------------------------------- metrics
CREATE TABLE IF NOT EXISTS scheme_aum_disclosed (       -- e.g. AMFI monthly AUM
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    as_of_date      DATE NOT NULL,
    source          TEXT NOT NULL,
    aum_cr          NUMERIC,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    PRIMARY KEY (scheme_id, as_of_date, source)
);

CREATE TABLE IF NOT EXISTS scheme_metrics_disclosed (
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    as_of_date      DATE NOT NULL,
    metric          TEXT NOT NULL,             -- beta, sharpe, std_dev, turnover, expense_ratio, ...
    value           NUMERIC,
    value_text      TEXT,                      -- verbatim
    methodology     TEXT,                      -- as stated
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    source_ref      TEXT,                      -- page/cell
    PRIMARY KEY (scheme_id, as_of_date, metric)
);

CREATE TABLE IF NOT EXISTS scheme_metrics_computed (    -- DERIVED — always labelled as such in UI
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    as_of_date      DATE NOT NULL,
    metric          TEXT NOT NULL,
    params          JSONB NOT NULL DEFAULT '{}'::jsonb,
    value           NUMERIC,
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scheme_id, as_of_date, metric, params)
);

CREATE TABLE IF NOT EXISTS nav_daily (
    plan_code       INTEGER NOT NULL,
    nav_date        DATE NOT NULL,
    nav             NUMERIC,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    PRIMARY KEY (plan_code, nav_date)
);

CREATE TABLE IF NOT EXISTS price_daily (
    isin            TEXT NOT NULL,
    trade_date      DATE NOT NULL,
    exchange        TEXT NOT NULL DEFAULT 'NSE',
    close           NUMERIC,
    volume          NUMERIC,
    traded_value    NUMERIC,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    PRIMARY KEY (isin, trade_date, exchange)
);

CREATE TABLE IF NOT EXISTS benchmark_tri_daily (
    index_name      TEXT NOT NULL,
    trade_date      DATE NOT NULL,
    tri             NUMERIC,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    PRIMARY KEY (index_name, trade_date)
);

-- ---------------------------------------------------------------- rules
CREATE TABLE IF NOT EXISTS regulatory_rule (
    rule_id         TEXT NOT NULL,
    version         INTEGER NOT NULL DEFAULT 1,
    applies_to      TEXT,
    constraint_text TEXT,
    operator        TEXT,
    value           TEXT,
    unit            TEXT,
    base            TEXT,
    notes           TEXT,
    source_doc      TEXT,
    source_ref      TEXT,
    pdf_page        TEXT,
    effective_from  TEXT,
    effective_to    DATE,
    review_status   TEXT NOT NULL DEFAULT 'PROVISIONAL',
    PRIMARY KEY (rule_id, version)
);

CREATE TABLE IF NOT EXISTS mandate_rule (                -- scheme-level, from SID
    mandate_rule_id BIGSERIAL PRIMARY KEY,
    scheme_id       INTEGER NOT NULL REFERENCES scheme(scheme_id),
    rule_type       TEXT NOT NULL,
    operator        TEXT,
    value           NUMERIC,
    unit            TEXT,
    text_verbatim   TEXT,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    page            INTEGER,
    extracted_by    TEXT,                      -- llm | human
    human_verified  BOOLEAN NOT NULL DEFAULT FALSE
);

-- ---------------------------------------------------------------- QA
CREATE TABLE IF NOT EXISTS qa_issue (
    qa_id           BIGSERIAL PRIMARY KEY,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    check_name      TEXT NOT NULL,
    severity        TEXT NOT NULL,             -- error | warning
    amc_id          INTEGER REFERENCES amc(amc_id),
    scheme_id       INTEGER REFERENCES scheme(scheme_id),
    as_of_date      DATE,
    raw_file_id     BIGINT REFERENCES raw_file(raw_file_id),
    snapshot_id     BIGINT REFERENCES portfolio_snapshot(snapshot_id) ON DELETE SET NULL,
    details         JSONB,
    status          TEXT NOT NULL DEFAULT 'open',   -- open | resolved | accepted
    resolution_note TEXT,
    dedupe_key      TEXT UNIQUE                -- so re-runs don't duplicate the same issue
);
CREATE INDEX IF NOT EXISTS ix_qa_open ON qa_issue(status, check_name);
