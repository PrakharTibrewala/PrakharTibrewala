# DECISIONS.md

Format: **ID · status · decision · why**. "OPEN" means waiting on the Head of Research.

## Made in Phase 0

**D-1 · DONE · Raw files stay outside git.**
`data/raw/` is git-ignored. Every downloaded file is recorded with its URL, UTC timestamp, size, and SHA-256
(`docs/phase0/raw_manifest.csv`). From Phase 1 this moves into the `raw_file` table. *Why:* the files are large (40 MB in Phase 0
alone; a year of portfolios for 55 AMCs will be several GB), and git is a poor fit for immutable binary storage. Where the
durable store lives is open item D-7.

**D-2 · DONE · Rules come from the 2026 texts only.**
Constraint rules are taken from the SEBI (MF) Regulations 2026 and the Master Circular dated 20-Mar-2026, with paragraph
and PDF page cited (`docs/phase0/regulatory_rules_draft.csv`). Every row is marked `PROVISIONAL` until you review it.
Nothing was taken from memory of the 1996 regime.

**D-3 · PROPOSED · Scheme identity.**
An AMFI "scheme code" identifies a **plan/option** (Direct-Growth, Regular-IDCW, …). One portfolio covers all plans of a
scheme. Proposal:
- an internal `scheme_id`;
- a `scheme_plan` table mapping every AMFI plan code (and plan ISINs) to that `scheme_id`;
- a `canonical_amfi_code` per scheme equal to the lowest live plan code, for display and external keys.

The AMFI master groups plans only by the (AMC, Scheme Name) text, so scheme renames (common after the Feb-2026
re-categorisation) need a `scheme_name_history` table. *Needs your OK because it shapes the schema.*

**D-4 · PROPOSED · Scope tiers for "equity-oriented"** (see `docs/phase0/equity_schemes.csv`). Live counts as of 24-Nov-2026:

| Tier | Contents | Live schemes | Proposal |
|---|---|---|---|
| A | Active equity, all 13 SEBI equity categories | **586** | In scope from Phase 1 |
| B | Aggressive / Balanced / BAF / Multi-asset / Equity Savings hybrids, Life Cycle, legacy Solution-oriented | 182 | In scope. The equity sleeve matters for stock pitches. |
| C | Arbitrage, Conservative hybrid | 58 | Holdings ingested; excluded from stock-fit by default (hedged or low equity) |
| P | Index funds and ETFs | 684 | Holdings ingested for AMC-aggregate limits (they count toward the 10% paid-up cap); excluded from pitch ranking |

**D-5 · DONE · Category normalisation.**
The AMFI master uses two category vocabularies. They are mapped to one canonical SEBI category
(`docs/phase0/category_map.csv`). 174 live schemes still carry the legacy "Sectoral/Thematic" label. Splitting them into the
new **Sectoral** and **Thematic** categories (which matters for the 50% overlap rule and the single-issuer exemption) will use
the SID or the AMFI sector/theme list, never guessing.

## Phase 1 decisions (your instructions of 25-Nov-2026: "add all AMCs, Postgres, any easy scheme id, save files on Desktop")

**D-6 · DONE · Postgres** (16 in the dev container). Schema in `mflens/migrations/*.sql`, kept portable apart from JSONB.

**D-3 · DONE · `scheme_id` = the scheme's lowest AMFI plan code.** It's easy to recognise and needs no extra
sequence. `scheme_plan` maps every plan code. Renamed schemes keep their id, because AMFI keeps the codes.

**D-7 · DONE (interim) · Raw archive on your Desktop.** `MFLENS_RAW_DIR` defaults to `~/Desktop/mflens_raw` when a Desktop
folder exists. Files are content-addressed and made read-only. In the cloud container (no Desktop) they go to
`data/raw_store/`. The cloud session could not attach your computer (no Remote Control folder is shared), so the Desktop copy
happens when you run it locally or share a folder.

**D-9 · DONE · Network allowlist widened** to every AMC disclosure site plus the file/API hosts found while building adapters
(about 90 hosts in all, including the generic `s3.ap-south-1.amazonaws.com` that 360 ONE uses).

**D-12 · DONE · One generic Format-4C parser, many thin adapters.** Every AMC file seen so far follows SEBI Format 4C, so
parsing is shared. AMC differences are confined to *finding* files (adapters/config.py) plus a few API adapters.

**D-13 · DONE · Units are detected, never assumed.** % NAV percent-vs-fraction is decided per sheet from the printed grand
total (or the row sum) and recorded. The ₹ unit is read from the header. If either can't be decided, the value is stored
NULL and a QA issue is raised.

**D-14 · DONE · Derivative convention.** AMCs differ on whether futures and option legs are inside the printed 100% (DSP
excludes them, Motilal includes them). Reconciliation computes both sums and records which convention the sheet follows.
Nothing is adjusted.

**D-15 · DONE · Scheme mapping is conservative.**
- Sheet titles are matched to AMFI names within the AMC.
- Fuzzy matches require ≥0.90 similarity, identical numbers (Series 60 ≠ 61, 2027 ≠ 2029) and identical discriminator words
  (Nifty 50 ≠ Nifty Next 50, ETF ≠ FoF).
- Renamed schemes are linked by the AMC's sheet code **plus** ≥60% portfolio overlap with a mapped month, recorded as
  `sheet_code+overlap` with the overlap as the score.
- Anything else goes to QA (`scheme_unmapped`) for a one-time manual alias.

**D-16 · DONE · AMC-level blocks are recorded, not worked around.** ICICI Prudential (its API host resets the connection),
Kotak (Radware bot check), Union (connection reset) and Navi (403) refuse this cloud IP. Their adapters are disabled with the
reason, and every month is in QA as `month_missing`. The fix is to run from an Indian office or home IP (D-8).
*Update 2026-12-04 (run from your Mac on an Indian home IP):* ICICI, Union, Navi, Zerodha and HDFC all work from here and
their adapters are re-enabled. Kotak still does not — see D-17.

## Phase 1 completion (2026-12-04, local Mac on an Indian IP)

**D-17 · DONE · CAPTCHA/WAF-gated AMCs use a manual drop, never a bypass.** Kotak (Radware + hCaptcha, even from an Indian IP)
and Edelweiss (Akamai "Access Denied" to scripts, headless Chromium, and its `api.edelweissmf.com` API) are on the
`manual_drop` adapter: someone downloads the AMC's official monthly file by hand into
`<raw_dir>/manual_drop/<short_code>/`, unrenamed. The month is read from the file name only (a file without one is skipped,
never guessed); the source is recorded as `manual://<code>/<file>` and an optional `<file>.url` sidecar records where it came
from. Until files are dropped, those months stay in QA as `month_missing`. We do not solve CAPTCHAs, spoof headed browsers,
or otherwise evade bot checks.

**D-18 · DONE · Reading a page's own data, read-only.** Several AMC sites fetch encrypted or framework-private payloads and
decode them in the browser (ITI, Bandhan: encrypted API; Jio BlackRock: Next.js server action). Adapters drive the page's own
controls and read what the page itself decodes — a read-only `JSON.parse` hook (`hook_json`) or the server-action response —
rather than reverse-engineering keys or replaying crypto. Exception, recorded: Jio BlackRock's month picker omits Jan–Mar of
each fiscal year (a site bug), so for those months the adapter sends the same server action the picker sends, with the action
id and headers taken from the page's own request at run time. Each record's month still comes from its own title.

**D-19 · DONE · Politeness for rate-limited sites.** Canara Robeco's CloudFront returns 403 after rapid page loads, so its
adapter waits 8 s between pages (`page_delay_s`). Bandhan exposes one (scheme, month) record per request (≈80 schemes ×
12 months), so its adapter has `skip_loaded_months`: on a normal refresh it only re-walks months that have no loaded file yet;
`--reload` re-walks everything.

**D-20 · DONE · Month comes from the AMC's own label, with the most specific source preferred.** Where file names are
inconsistent or misleading (Abakkus `Portfolio_Aug31_Monthly.xls` would parse as Aug-2031; 360 ONE and Wealth Co. titles have
no year), adapters take the month from the record's dated title or the dated file name, whichever the AMC made unambiguous,
and say which in the config `note`. Mid-month entries listed under "Monthly" (Abakkus "January 15, 2026") are excluded.

**D-21 · DONE · Source gaps are gaps.** Months an AMC never published on its site stay missing and in QA; nothing is
back-filled from factsheets or third parties. Known: Choice (Nov-2025 → Jan-2026 not on the site; its API's earliest
report is Feb-2026), ASK (launched 12-Aug-2026; no August monthly listed), Abakkus (first monthly Dec-2025), and AMCs that
launched inside the window (AlphaGrep Jul-2026, Monarch Sep-2026, Carnelian Oct-2026).

**D-22 · DONE · Mahindra Manulife: US-person declaration gate.** The downloads content does not render until the visitor
clicks "I am not a US person / resident of Canada", a legal self-declaration. On 2026-12-04 you approved making that
declaration for automated access, so the adapter clicks it and then reads the (encrypted) `preLogin/downloads` list through
the read-only `JSON.parse` hook (D-18). If that approval is withdrawn, switch the adapter to `manual_drop`.

**D-23 · DONE · Canara Robeco: recorded robots.txt exception.** Every Canara monthly file is under
`canararobeco.com/wp-content/uploads/`, which its robots.txt disallows. On 2026-12-04 you chose "fetch anyway" over a
manual drop. The fetcher still honours robots.txt everywhere; Canara's config carries a `robots_exception` for exactly that
URL prefix, citing this decision, and every exempted request is logged. Pages are still checked, the 8 s page delay
(D-19) stays, and files are 3 s apart. Withdrawing the approval = delete the `robots_exception` entry.

**D-24 · DONE · Parser rules added from the Phase 1 QA queue (format4c-1.2).** Each one is deterministic, leaves a
`parse_problem` warning naming the rows involved, and is covered by a unit test:
- Listing-status sub-headings ("(a) Listed / awaiting listing…", "(b) Privately placed / Unlisted") don't decide asset
  class; the parent heading does. Before this, Mahindra's debt holdings under "Debt Instruments > (a) Listed…" were typed
  `equity`.
- A label-only row whose value **and** % repeat the preceding printed Sub Total is not a holding. JioBlackRock prints the
  equity Sub Total again on the "Money Market Instruments" heading line, which pushed its Arbitrage and BAF sheets to ~175%.
- A label-only row whose market value equals the sum of the label-only rows directly above it (to ₹0.01 lakh, with the % within
  5%) is an unlabelled subtotal. Mahindra prints "Net Receivables / (Payables)" twice: the second time as Margin + Net
  Receivables, with a balancing %.
- Margin rows ("Margin placed with CCIL…") are cash, not debt.
- Rows printed as fractions under a grand total printed "100.00%" are fractions; only that reading makes the rows add to
  the printed total (Zerodha ZE150).
Scheme matching: titles of the form "Monthly portfolio statement of <scheme> for <month> <year>" yield `<scheme>`;
"Large Midcap" = "LargeMidcap"; AMFI's run-together brand "MahindraManulife" is stripped like "Mahindra Manulife".
`mflens reparse [--amc X]` re-parses stored files with the current parser (no network), then remaps and reconciles.
Genuine source errors stay in QA: e.g. Zerodha ZEN50 Oct-2026 prints Net Receivable in percent while every other row is a
fraction, and its own grand total reads 103.55%.

**D-25 · DONE · Subtotals printed on heading rows (format4c-1.3), and Bandhan page recovery.** ICICI prints each section's
subtotal on its heading line, *above* the rows it adds up ("Debt Instruments 1777548.47 0.962" → "Government Securities
327453.97 0.177" → the bonds), so 1,575 of 1,598 ICICI sheets summed to 190–380%. Rule: a label-only row whose market value
equals the sum of the rows directly below it (to ₹0.05 lakh) and whose % agrees within 2% is that subtotal, not a holding.
It is applied bottom-up, so nested headings compare against leaf rows, and leaves one `parse_problem` note per sheet that
lists every row dropped and the rows it matched. Where ICICI's own subtotal disagrees with its rows (e.g. Flexicap
Sep-2026 equity heading 435.02 lakh short), nothing is dropped and the sheet stays in QA. ICICI after the change:
1,562 of 1,598 sheets pass. All stored files were re-parsed (`mflens reparse`).
Bandhan's adapter walks ~80 schemes × 12 months in one page. Overnight, with the Mac asleep, every scheme click timed out
and nothing was saved. The adapter now reloads the page and re-selects year/month after a failed click (keeping the
records already read), and gives a month up after 6 failures, which leaves that month in QA as `month_missing`. Each record takes ~25 s (the page
waits on Bandhan's API before the dropdown responds), so 80 schemes × 12 months is ~6.5 h. With `scope_tiers: [A, B]` the
adapter requests only page titles that the scheme matcher places on a live Tier A/B AMFI scheme; titles it cannot place are
still requested, and every skipped title is logged. Out-of-scope Bandhan schemes (FMPs, index/debt funds) are therefore
not loaded; `scope_tiers` can be removed to fetch all of them.
Scheme matching: a title written on one line as "<AMC> Mutual Fund <scheme> (An open ended …) Portfolio Statement as of …"
(HSBC from mid-2026) yields `<scheme>`; a name printed twice in a merged cell is taken once. HSBC: 408 → 476 of 527 pass.

**D-26 · DONE · Closing Phase 1 gaps (2026-12-05; parser format4c-1.5).** Each change is deterministic, leaves a
`parse_problem` note where it alters a row, and has a unit test.
- *Hedge footnote:* rows whose name ends in `^` are typed `derivative` only when the same sheet carries the footnote
  "^ Hedging positions through futures" (Tata). Values are unchanged. Tata Arbitrage summed to ~33% before (longs +
  shorts both counted as equity).
- *Mixed % units in one sheet:* a row whose market value ÷ printed net assets agrees with the other unit, and clearly not
  with the sheet's, is read in that unit (Groww Arbitrage: equity as fractions, futures as percent; sheets summed to
  −7,594%).
- *Matcher:* curly apostrophes are ignored ("Children’s"), and "ADVT", "ALLOC", "MULTIASSET" expand (Wealth Co.).
- *Adapters:* Samco takes every scheme file from the working host; Invesco reads the page's list API for equity and
  hybrid, current and previous year (`invesco_api`); Groww takes the month from the dated file name.
- *Coverage:* 7,653 → 7,878 (→ 7,928 with Tata Nov/Dec-2025, D-27) of 8,855 in-scope scheme-months pass (Samco 22 → 120, Invesco 172 → 213, Groww 61 → 94,
  Axis 287 → 299, LIC 236 → 248, Wealth Co. 29 → 44).
- *Left in QA, on purpose:* Tata Multi Asset (its equity rows add to 67.0% against a printed equity total of 75.8%);
  Invesco Dec-2025 (bot-check page, then a stalled download); renamed debt funds (`docs/alias_proposals.csv`).
- *Known fetcher gap:* the HTTP timeout is per read, so a server that trickles bytes can hold a download for hours (seen
  once on Invesco). A total-time cap per download is a small follow-up.

**D-27 · DONE · Tata: US-person declaration gate.** Tata's portfolio page overlays a declaration ("…I/We am/are not a U.S.
person … / resident of Canada") whose only button is "Continue"; until it is dismissed the year tabs cannot be clicked, so
only the current year's files were reached and Nov/Dec-2025 were missing. On 2026-12-06 you approved clicking it, as for
Mahindra (D-22). The adapter clicks "Continue" before the year tabs. Withdrawing the approval = remove that click from
Tata's config.

**D-28 · DONE · Manual scheme aliases (human-verified).** Applied with `mflens alias` after your approval; they live in the
`scheme_alias` table (method `manual`, verified) and are listed here so the repo records them:
| AMC | Title in file | AMFI scheme_id | AMFI name | Approved |
|---|---|---|---|---|
| lic | LIC MF UNIT LINKED INSURANCE SCHEME | 100325 | LIC MF Unit Linked Insurance Scheme (ULIS) | 2026-12-06 |
Proposals for the remaining unmapped titles are in `docs/alias_proposals.csv` (`approve` column).

## Phase 2 decisions

**D-29 · PROPOSED · Meeting Brief definitions (first cut, 2026-12-08, for your review).**
- *Months used:* only reconciled snapshots (`v_portfolio`). A month without one shows as missing; nothing is carried over.
- *Equity:* rows typed `equity`, gross. Derivatives, REITs/InvITs and MF units are separate lines in the asset mix. Where an
  AMC prints its hedges in a table after the grand total (ICICI), they are not loaded yet, so net equity is not shown;
  the brief says so for hybrid schemes.
- *Sector:* the industry the AMC prints on each row (trailing footnote marks such as "##" removed for grouping). One
  industry list across AMCs needs a security-master sector, which is not loaded.
- *Market cap:* AMFI's half-yearly list with the latest period end on or before the portfolio date (e.g. Oct-2026 uses the
  30-Jun-2026 list). Equity not on the list is "Not on AMFI list" (mostly foreign shares).
- *Concentration:* top 5 / top 10 as % of NAV; HHI on weights normalised to the equity sleeve (0–10,000); effective
  number of stocks = 10,000 / HHI. Same-ISIN lines are summed.
- *Month-on-month:* per ISIN. New / Exit by presence; Added / Trimmed / Unchanged from the share count, because weights
  also move with price. If a quantity is missing on either side the weight decides, and the row says so.
- *Not loaded yet, shown as such:* benchmark, fund managers, AMC-disclosed AUM. Net assets come from the portfolio file's
  own total.
- *Output:* `mflens brief <scheme_id | name>` writes `~/Desktop/mflens_briefs/Brief_<scheme>_<YYYY-MM>.xlsx` with sheets
  Brief, Changes, Holdings (every row with its source row), Trend (12 months) and Sources (file, sheet, URL, parser).
- *ISIN changes:* an exit and a new entry with the same Indian issuer and equity series (first 9 ISIN characters,
  `INExxxx01`) are one holding whose ISIN changed (face-value split etc.; e.g. JSW Dulux INE133A01011 → INE133A01029,
  3.4M → 36.7M shares). They show as one row, "ISIN changed", compared by value only. Only a unique one-to-one pair is merged.

**D-30 · PROPOSED · AMC roll-up definitions (2026-12-08, for your review).**
- *Schemes:* the AMC's live open-ended schemes in the scope tiers (default A+B, `--tiers`). A scheme with no reconciled
  portfolio for the month is listed as missing on the Schemes sheet and left out of every total.
- *Combined holdings:* rupee market values summed across schemes (₹ cr); weights are shares of the included schemes'
  combined net assets, and of combined equity. Lines without a market value are counted and reported, not estimated.
- *Sector / market-cap mix:* by rupee value, same sources as D-29.
- *Month-on-month:* only schemes reconciled in both months are compared (the others are named), so a scheme entering or
  leaving the data never reads as buying or selling. Buy/sell from total shares across schemes; same ISIN-change rule.
- *Overlap:* for each pair of schemes, the sum over shared stocks of the smaller weight, weights normalised to each
  scheme's equity sleeve (0–100).
- *Output:* `mflens rollup <amc>` → `Rollup_<amc>_<YYYY-MM>.xlsx` (Summary, Schemes, Holdings, Changes, Overlap, Notes);
  `mflens briefs <amc>` writes a scheme brief for every in-scope scheme.

## OPEN


**D-6 · OPEN · Database.** The choice is DuckDB (single file, zero ops, fast analytics, fine for one analyst) or
Postgres (multi-user, needed if the MCP server and your XBRL platform will share the security master over a network).
*Recommendation:* **Postgres**, because you plan to share the security master with the in-house XBRL platform. Keep the SQL
portable so DuckDB stays possible for local analytics.

**D-7 · OPEN · Where the raw-file archive lives.** Options: a local disk on your machine or server, S3/GCS, or an
in-house NAS. The cloud container this session runs in is ephemeral.

**D-8 · DONE (a)+(b) · Blocked AMCs: HDFC (Akamai), Kotak (Radware), and NSE's main site (Akamai).** These block datacenter IPs,
including real browsers. Options, cheapest first:
 (a) run the fetcher from an Indian office or home IP (e.g. on your machine; this session can attach to it);
 (b) a "manual drop" folder where someone downloads the month's file and the adapter parses it with full provenance;
 (c) a paid feed (ACE MF, Value Research, Morningstar), which is **not** chosen without your approval.
*Recommendation:* (a), with (b) as a fallback. Both keep the official AMC file as the source of truth.
*Status 2026-12-04:* (a) adopted — the pipeline now runs on your Mac (Indian IP); HDFC, ICICI, Union, Navi work. (b) built
for the sites that still gate on bot checks (Kotak, Edelweiss; D-17).

**D-9 · OPEN · Network allowlist.** This environment currently allows 20 hosts (AMFI, SEBI, NSE, niftyindices, BSE, and
12 AMCs). The other ~43 AMC sites and their CDNs (e.g. `apimf.icicipruamc.com`, `d3ce1o48hc5oli.cloudfront.net`,
`doc.utimf.com`) need to be added. One approval covers them all.

**D-10 · OPEN · Ranking AMCs by equity AUM for "top 10".** The AMFI AUM pages moved in the site relaunch and were not yet
located. Proposal: the first step of Phase 1 pulls AMFI scheme-wise AUM and ranks by Tier A + B AUM. The likely list is
SBI, ICICI Pru, HDFC, Nippon, Kotak, Axis, ABSL, UTI, Mirae, DSP/Motilal/PPFAS, but this is **unverified**.

**D-11 · OPEN · Unlisted equity rule conflict.** MF Regs 2026 Sixth Schedule cl. 1 allows only listed or to-be-listed
equity, while Master Circular Para 10.8 still carries unlisted-equity valuation and due-diligence text. I will treat
unlisted equity as "not permitted (provisional)" unless you or compliance say otherwise.
