# Phase 0: Discovery report (2026-11-25)

## 1. Things that have moved or changed (please read first)

1. **New regulations.** The **SEBI (Mutual Funds) Regulations, 2026** replaced the 1996 Regulations from **1-Apr-2026**.
   Investment restrictions moved to the **Sixth Schedule**, and numerical prudential limits are now set by circular
   (Sixth Schedule cl. 9). Amended 7-Jul-2026 (intraday borrowing) and 8-Oct-2026 (advertisement schedule omitted).
   Neither amendment touches equity limits.
2. **New Master Circular** dated **20-Mar-2026** (748 pages). It replaces the 27-Jun-2024 one, so every paragraph
   reference changed.
3. **Category rationalisation**, circular of **26-Feb-2026**:
   - Sectoral and Thematic are split into separate categories.
   - Sectoral and thematic funds face a **≤50% portfolio-overlap cap** against other equity schemes (large cap
     excluded). The overlap is computed quarterly from daily values. Existing funds get a 3-year glide path, then a
     forced merger.
   - New **Life Cycle Funds** category (target-date, glide path, 5–30 years).
   - **Solution-oriented category discontinued.** Existing schemes are to be merged.
   - Residual portion of equity funds may now hold gold and silver instruments and InvITs.
   - Monthly category-wise overlap disclosure by AMCs (a **new data source**).
   - Existing schemes had to comply by **26-Aug-2026**.
4. **REITs are now equity-related instruments** (circular of 28-Nov-2025). They enter equity indices only from 1-Jul-2026.
   InvITs stay hybrid.
5. **AMFI website relaunched.** Legacy URLs are dead, and pages are JavaScript-rendered. **AMFI does not host
   consolidated monthly portfolios.** Its "Portfolio Disclosure" page only links to the 55 AMC sites, so every holding
   must come from an AMC adapter.
6. **Blocked from this cloud environment:** HDFC MF (Akamai), Kotak MF (Radware bot check), and `www.nseindia.com`
   (Akamai). The `nsearchives.nseindia.com` file archive works. Nippon's link on AMFI is stale (404).

## 2. Deliverables

| File | What it is |
|---|---|
| [`amc_disclosure_sources.csv`](amc_disclosure_sources.csv) | All **55 AMCs**: monthly, fortnightly, and half-yearly disclosure URL, probe status, format, history depth, URL pattern |
| [`equity_schemes.csv`](equity_schemes.csv) | **1,565** open-ended in-scope schemes (**1,510 live**) at scheme level, with all plan codes and canonical category |
| [`category_map.csv`](category_map.csv) | AMFI raw category string → canonical SEBI category → scope tier |
| [`regulatory_rules_draft.csv`](regulatory_rules_draft.csv) | **45 rules** with document, paragraph, PDF page, and effective date. All marked PROVISIONAL. |
| [`raw_manifest.csv`](raw_manifest.csv) | 21 raw files with source URL and SHA-256 |
| [`../../DATA_SOURCES.md`](../../DATA_SOURCES.md), [`../../DECISIONS.md`](../../DECISIONS.md) | Source catalogue and decision log |

## 3. Equity-oriented universe (live as of 24-Nov-2026, scheme level)

| Category | Live schemes | | Category | Live schemes |
|---|---|---|---|---|
| Flexi Cap | 46 | | Aggressive Hybrid | 30 |
| Large & Mid Cap | 37 | | BAF / DAA | 38 |
| Small Cap | 37 | | Multi Asset | 37 |
| Large Cap | 35 | | Equity Savings | 25 |
| Mid Cap | 34 | | Balanced Hybrid | 5 |
| Multi Cap | 33 | | Life Cycle | 7 |
| ELSS | 39 | | Solution-oriented (being merged) | 40 |
| Focused | 28 | | Arbitrage / Conservative | 40 / 18 |
| Value / Contra / Div Yield | 24 / 6 / 12 | | Passive equity (index/ETF) | 684 |
| Thematic (new label) | 61 | | | |
| Sectoral (new label) | 20 | | | |
| Sectoral/Thematic (legacy label, to split) | 174 | | | |
| **Active equity total** | **586** | | | |

## 4. Rules the constraint engine needs (summary; citations in the CSV)

- **Single issuer:** equity of any one company ≤ **10% of scheme NAV**. Does not apply to index funds, ETFs, or
  sector/thematic schemes. A SID may be stricter. (MC 20-Mar-2026, Para 13.1 item 1, p.197)
- **AMC aggregate:** all schemes of a mutual fund together ≤ **10% of a company's paid-up capital carrying voting
  rights**. (Para 13.1 item 5, p.199)
- **Sponsor group:** listed securities of sponsor group companies ≤ 25% of NAV. Unlisted or privately placed: 0%.
  (Para 13.1 item 6, p.200)
- **Category minimums:**

  | Category | Minimum |
  |---|---|
  | Large Cap | ≥80% large cap (so ≤20% "outside-mandate" bucket) |
  | Mid Cap | ≥65% mid |
  | Small Cap | ≥65% small |
  | Large & Mid | ≥35% large and ≥35% mid |
  | Multi Cap | ≥25% each of large, mid, and small (≥75% equity) |
  | Flexi Cap | ≥65% equity |
  | Value, Contra, Dividend Yield, Focused, ELSS | ≥80% equity |
  | Sectoral / Thematic | ≥80% in the named sector or theme |

  Focused funds hold **at most 30 stocks**. (Para 3.8.1, pp.28–31)
- **Cap buckets:** AMFI list, ranks 1–100 / 101–250 / 251+ by 6-month average full market cap. Published half-yearly,
  with a 1-month rebalancing window and monthly lists for new listings. (Para 3.9, pp.40–41)
- **Passive-breach rebalancing:** 30 business days, plus up to 60 more. (Para 3.11)
- **Exposure:** gross exposure ≤100% of NAV; option premium ≤20%; covered calls only on Nifty 50 / Sensex stocks.
  (Para 13.18, 13.15)

## 5. Decisions I need from you before Phase 1

See [`DECISIONS.md`](../../DECISIONS.md):
- **D-3** scheme identity model
- **D-4** scope tiers
- **D-6** Postgres vs DuckDB
- **D-7** raw archive location
- **D-8** how to get HDFC, Kotak, and NSE data
- **D-9** widen the network allowlist to the remaining AMCs
- **D-10** confirm the top-10 ranking method
- **D-11** unlisted-equity conflict
- Also: a manual check of SEBI circulars from 20-Mar to 24-Aug-2026, because SEBI's site blocked automated paging.
