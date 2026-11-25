# DATA_SOURCES.md

Everything here was verified from this repo's cloud environment on **2026-11-25** unless marked otherwise.
Raw evidence files are listed with SHA-256 in [`docs/phase0/raw_manifest.csv`](docs/phase0/raw_manifest.csv).
Raw files are kept in `data/raw/`, which is git-ignored.

Status legend: ✅ verified (downloaded and parsed) · 🟡 partly verified · ⛔ blocked · ❔ not yet probed

---

## 1. AMFI (amfiindia.com / portal.amfiindia.com)

**Moved:** AMFI relaunched `www.amfiindia.com` as a Next.js + Strapi site. Most legacy deep links (`/research-information/...`)
are gone. Pages are rendered client-side, so link discovery needs Playwright. The `portal.amfiindia.com/spages/*` file
endpoints still work.

| Data | Status | URL | Format | Cadence | Notes / quirks |
|---|---|---|---|---|---|
| Scheme master (all plans) | ✅ | `https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0` | CSV, ~16.5k rows | ad hoc | One row per **plan/option code**, not per scheme. The ISIN column concatenates payout and reinvest ISINs with no separator. Category strings come in **two vocabularies** (`Equity Scheme - X` legacy vs `Equity Schemes - X` post-Feb-2026), see `docs/phase0/category_map.csv`. Contains defunct rows (`Z-OLD-*`, Sahara, ING), so liveness must come from NAVAll. |
| Daily NAV (latest) | ✅ | `https://portal.amfiindia.com/spages/NAVAll.txt` | `;`-delimited text with section headers | daily | Header lines interleave AMC/category names. Used here for liveness (8,848 live plan codes as of 2026-11-24). |
| NAV history | ❔ | legacy `DownloadNAVHistoryReport_Po.aspx` | | | To verify in Phase 3. |
| Cap classification (large/mid/small) | ✅ | page `https://www.amfiindia.com/otherdata/categorisation-of-stocks`; latest file `https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx` | XLSX, ~5.4k rows: Sr, Company, ISIN, BSE sym, BSE mcap, NSE sym, NSE mcap, MSEI, avg, category | half-yearly (Jun/Dec data, published within 5 days) | **History back to Jul–Dec 2017**, but filenames and hosts are irregular (`/Themes/Theme1/downloads/...`, `/uploads/..._<hash>.xlsx`, `portal.../spages/...`), so scrape the page instead of templating URLs. The next list (Jul–Dec 2026) is due in early Jan 2027. It also serves as an ISIN↔NSE/BSE symbol seed for the security master. |
| Monthly portfolio disclosure | 🟡 | `https://www.amfiindia.com/online-center/portfolio-disclosure` | **directory of links only** | monthly | **AMFI does not host consolidated portfolio files.** The page is a dropdown (Monthly / Fortnightly / Half-yearly) plus one card per AMC that opens the AMC's own page. All 55 links were captured in `docs/phase0/amfi_portfolio_disclosure_links.json`. |
| Monthly AUM / AAUM by scheme | ❔ | under `/research-information/amfi-data` (JS) | | monthly | Needed to rank AMCs by equity AUM for Phase 1. Not yet located on the new site. |
| Other data (benchmarks, TER, fund performance, sector list for sectoral/thematic funds, widely tracked indices) | ❔ | `https://www.amfiindia.com/otherdata` | | | Listed on the page, not yet downloaded. |

## 2. AMC websites (monthly portfolio), one adapter per AMC

The full table for all 55 AMCs is in [`docs/phase0/amc_disclosure_sources.csv`](docs/phase0/amc_disclosure_sources.csv).
Only hosts on the environment allowlist could be probed. The other ~43 AMCs show `NOT PROBED`.

Common layout (SEBI Format 4C): `Name of Instrument | ISIN | Industry/Rating | Quantity | Market value (₹ lakh) | % to NAV`
followed by sections for Equity (listed / unlisted), Debt, Money market, Derivatives, TREPS, Net receivables, and Total.

| AMC | Status | Format | History seen | Quirks |
|---|---|---|---|---|
| SBI | ✅ | 1 XLSX, ~120 sheets (one per scheme) plus an Index sheet | 2013–15 and 2023-01 → 2026-10 on the page | % NAV given as **percent**. The URL contains an unpredictable `sfvrsn` hash. 2016–22 is not linked on the page and needs checking. |
| Aditya Birla SL | ✅ | ZIP → BIFF `.xls`, ~107 sheets | 2009-03 → 2026-10 | % NAV as a **fraction**. Filename convention changes over the years. |
| DSP | ✅ | ZIP → 2 XLSX ("Equity FOF ISIN", "ISIN DEBT") | 2013 → 2026-10 | % NAV as a fraction. Older years mix PDF and XLSX. |
| PPFAS | ✅ | Consolidated workbook named `.xls` that is **actually XLSX**, plus per-scheme XLSX | 2013-06 → 2026-10 | % NAV as a fraction. Has an internal security-code column. A Cloudflare challenge script is present. |
| Motilal Oswal | ✅ | 1 XLSX, ~93 sheets | 2012-10 → 2026-10 | % NAV as percent. Files named "Copy of …". One `.xlsb` seen. Folder is the month of *publication*, not the portfolio month. |
| Mirae Asset | 🟡 | One XLSX per scheme (`{code}_{mon}{yyyy}.xlsx`) | page lists the current month only | History needs dropdown interaction. |
| Axis | 🟡 | n/a | n/a | Portfolio files are not in the initial DOM. Needs tab interaction. |
| ICICI Prudential | 🟡 | n/a | n/a | SPA. Data comes from `apimf.icicipruamc.com`, which is **not allowlisted**. |
| UTI | 🟡 | n/a | n/a | Files sit on `d3ce1o48hc5oli.cloudfront.net` and `doc.utimf.com`, which are **not allowlisted**. |
| Nippon India | ⛔ | n/a | n/a | **The AMFI link is stale** (404; earlier 503). A new URL is needed. |
| HDFC | ⛔ | n/a | n/a | **Akamai "Access Denied" (403)** for both curl and headless Chromium from this cloud IP. The data API is `cms.hdfcfund.com/.../disclosures/portfolioMonths`. |
| Kotak | ⛔ | n/a | n/a | **Radware/perfdrive bot validation**. The page renders only the forms section. |

Adapter-level normalisations required (do not "fix" values silently):
- % NAV unit (percent vs fraction), detected per file and recorded in the parse log.
- Market value unit (₹ lakh everywhere so far), always read from the header text.
- Workbook format sniffed by magic bytes, not extension (`.xls` that is actually XLSX).
- ZIP containers.
- Scheme identity per sheet: an AMC short code or a scheme name in the header rows. This must be mapped to the AMFI scheme (see DECISIONS D-3).

## 3. Factsheets and SID/KIM

| Data | Status | Source | Notes |
|---|---|---|---|
| Monthly factsheets | 🟡 | AMC sites (e.g. ABSL `.../resources/factsheets/2026/absl-sebi-factsheet_november-2026.pdf`) | PDFs. Phase 2/3. |
| SID / KIM | 🟡 | AMC sites; **SEBI hosts filed SIDs and KIMs** under `https://www.sebi.gov.in/sebi_data/mutualfundfile/...` | Seen in search results. Listing page not yet scraped. |

## 4. NSE and niftyindices

`www.nseindia.com` returns **Akamai 403** to this environment. The **`nsearchives.nseindia.com` file archive works.**

| Data | Status | URL | Notes |
|---|---|---|---|
| CM bhavcopy (UDiFF) | ✅ | `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{YYYYMMDD}_F_0000.csv.zip` | Includes ISIN, close, volume, and traded value (`TtlTrfVal`). Returns 404 on holidays. |
| Security-wise delivery bhavcopy | ✅ | `https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{DDMMYYYY}.csv` | **Quirk:** requesting the 24-Nov-2026 file (a holiday) returned the 23-Nov file. Always validate `DATE1` inside the file against the requested date. |
| Equity list (symbol, ISIN, face value, listing date) | ✅ | `https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv` | Shares outstanding are **not** in this file. Paid-up capital source still open (see D-6). |
| Nifty 500 constituents | ✅ | `https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv` (also on nsearchives) | Constituents only. **No weights.** |
| Index TRI history | ⛔ (for now) | niftyindices `Backpage.aspx/getTotalReturnIndexString` | Returns 302 without a browser session. Retry via Playwright in Phase 3. |

## 5. SEBI (sebi.gov.in)

| Document | Status | Link | Notes |
|---|---|---|---|
| **SEBI (Mutual Funds) Regulations, 2026** (in force from 2026-04-01; replaces the 1996 Regulations) | ✅ | page `/legal/regulations/apr-2026/..._100744.html` → `/sebi_data/attachdocs/apr-2026/1775477332137.pdf` | Investment restrictions now in **Sixth Schedule** (was Seventh). Numerical prudential limits are delegated to SEBI circulars (Sixth Schedule cl. 9). |
| MF Regs (Amendment) 2026, 7-Jul-2026 | 🟡 | Gazette CG-MH-E-07072026-274229 | Intraday borrowing (see the 10-Jul-2026 circular). Not relevant to the constraint engine. |
| MF Regs (Second Amendment) 2026, 8-Oct-2026 | ✅ | `/sebi_data/attachdocs/oct-2026/1791796434954.pdf` | Omits the Fifth Schedule (advertisement code). Effective 180 days from publication. Not relevant to the constraint engine. |
| **Master Circular for MFs, 20-Mar-2026** (748 pp.) | ✅ | page `/legal/master-circulars/mar-2026/..._100491.html` → `/sebi_data/attachdocs/mar-2026/1774024028162.pdf` | Replaces the 27-Jun-2024 Master Circular. Ch. 3 Part IV = categorisation. Ch. 13 = investment limits. Para 6.1 = disclosure. |
| **Categorisation & Rationalisation circular, 26-Feb-2026** | ✅ | `/sebi_data/attachdocs/feb-2026/1772079826878.pdf` | Folded into the Master Circular Para 3.7–3.10. |
| Circulars since the Master Circular | 🟡 | listing `/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=7` | First listing page (24-Aug → 17-Nov-2026) reviewed: no change to equity investment limits. Pagination is an AJAX POST that **SEBI's WAF blocks** ("Unauthorized Activity"), so I stopped rather than work around it. The 20-Mar → 24-Aug-2026 window was checked only via web search (no equity-limit change found). **Needs a manual check.** |

Robots: AMFI `robots.txt` disallows only `/admin/`, `/login/`, and `/search/`. Robots files for the other sites still need checking in each Phase 1 adapter.
