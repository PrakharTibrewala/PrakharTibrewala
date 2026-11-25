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

## OPEN, needing your decision before Phase 1

**D-6 · OPEN · Database.** The choice is DuckDB (single file, zero ops, fast analytics, fine for one analyst) or
Postgres (multi-user, needed if the MCP server and your XBRL platform will share the security master over a network).
*Recommendation:* **Postgres**, because you plan to share the security master with the in-house XBRL platform. Keep the SQL
portable so DuckDB stays possible for local analytics.

**D-7 · OPEN · Where the raw-file archive lives.** Options: a local disk on your machine or server, S3/GCS, or an
in-house NAS. The cloud container this session runs in is ephemeral.

**D-8 · OPEN · Blocked AMCs: HDFC (Akamai), Kotak (Radware), and NSE's main site (Akamai).** These block datacenter IPs,
including real browsers. Options, cheapest first:
 (a) run the fetcher from an Indian office or home IP (e.g. on your machine; this session can attach to it);
 (b) a "manual drop" folder where someone downloads the month's file and the adapter parses it with full provenance;
 (c) a paid feed (ACE MF, Value Research, Morningstar), which is **not** chosen without your approval.
*Recommendation:* (a), with (b) as a fallback. Both keep the official AMC file as the source of truth.

**D-9 · OPEN · Network allowlist.** This environment currently allows 20 hosts (AMFI, SEBI, NSE, niftyindices, BSE, and
12 AMCs). The other ~43 AMC sites and their CDNs (e.g. `apimf.icicipruamc.com`, `d3ce1o48hc5oli.cloudfront.net`,
`doc.utimf.com`) need to be added. One approval covers them all.

**D-10 · OPEN · Ranking AMCs by equity AUM for "top 10".** The AMFI AUM pages moved in the site relaunch and were not yet
located. Proposal: the first step of Phase 1 pulls AMFI scheme-wise AUM and ranks by Tier A + B AUM. The likely list is
SBI, ICICI Pru, HDFC, Nippon, Kotak, Axis, ABSL, UTI, Mirae, DSP/Motilal/PPFAS, but this is **unverified**.

**D-11 · OPEN · Unlisted equity rule conflict.** MF Regs 2026 Sixth Schedule cl. 1 allows only listed or to-be-listed
equity, while Master Circular Para 10.8 still carries unlisted-equity valuation and due-diligence text. I will treat
unlisted equity as "not permitted (provisional)" unless you or compliance say otherwise.
