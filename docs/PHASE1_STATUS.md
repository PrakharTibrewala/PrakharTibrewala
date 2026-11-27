# Phase 1 status (generated 2026-11-27)

Window: 2025-11-30 → 2026-10-31 (12 month-ends). Holdings rows: 860,232; distinct ISINs: 10,812.

| AMC | live A+B schemes | months loaded /12 | snapshots | pass | fail (QA) | scheme-months passing | open QA | adapter / note |
|---|---|---|---|---|---|---|---|---|
| ICICI Prudential Mutual Fund | 49 | 0 | 0 | 0 | 0 | 0 | 556 | DISABLED: BLOCKED: apimf.icicipruamc.com resets connections from this cloud IP (page loads, data API does not). Needs Indian IP (D-8). |
| SBI Mutual Fund | 36 | 12 | 1485 | 1335 | 150 | 1307 | 183 | link_page |
| Aditya Birla Sun Life Mutual Fund | 34 | 12 | 1286 | 1224 | 62 | 1212 | 213 | link_page |
| Kotak Mahindra Mutual Fund | 31 | 0 | 0 | 0 | 0 | 0 | 379 | DISABLED: BLOCKED: Radware/perfdrive bot validation; downloads page never renders. Needs Indian IP / headed browser (D-8). |
| HDFC Mutual Fund | 30 | 12 | 1307 | 1205 | 102 | 1178 | 176 | per-scheme files via cms.hdfcfund.com API |
| Tata Mutual Fund | 27 | 10 | 645 | 584 | 61 | 580 | 3343 | link_page |
| Nippon India Mutual Fund | 26 | 12 | 1305 | 1146 | 159 | 1146 | 171 | link_page |
| UTI Mutual Fund | 26 | 12 | 1017 | 892 | 125 | 892 | 2351 | consolidated ZIP via /api/get-consolidate-portfolio-disclosure |
| Baroda BNP Paribas Mutual Fund | 26 | 0 | 0 | 0 | 0 | 0 | 301 | link_page |
| quant Mutual Fund | 25 | 12 | 355 | 351 | 4 | 351 | 387 | quant_api |
| Axis Mutual Fund | 25 | 12 | 1046 | 947 | 99 | 937 | 111 | consolidated monthly portfolio via /cms API (bearer token) |
| Invesco Mutual Fund | 22 | 10 | 172 | 162 | 10 | 162 | 158 | link_page |
| Motilal Oswal Mutual Fund | 22 | 12 | 1258 | 1231 | 27 | 998 | 63 | link_page |
| LIC Mutual Fund | 22 | 0 | 0 | 0 | 0 | 0 | 261 | link_page |
| Bandhan Mutual Fund | 22 | 0 | 0 | 0 | 0 | 0 | 255 | link_page |
| Sundaram Mutual Fund | 20 | 0 | 0 | 0 | 0 | 0 | 240 | link_page |
| Franklin Templeton Mutual Fund | 20 | 12 | 451 | 383 | 68 | 383 | 186 | link_page |
| Union Mutual Fund | 19 | 0 | 0 | 0 | 0 | 0 | 239 | DISABLED: BLOCKED: www.unionmf.com resets connections from this cloud IP. Needs Indian IP (D-8). |
| WhiteOak Capital Mutual Fund | 19 | 12 | 235 | 228 | 7 | 228 | 17 | whiteoak_api |
| DSP Mutual Fund | 19 | 12 | 1050 | 956 | 94 | 932 | 217 | link_page |
| Mahindra Manulife Mutual Fund | 18 | 0 | 0 | 0 | 0 | 0 | 214 | link_page |
| HSBC Mutual Fund | 18 | 1 | 1 | 0 | 1 | 0 | 328 | link_page |
| Edelweiss Mutual Fund | 17 | 0 | 0 | 0 | 0 | 0 | 202 | link_page |
| Mirae Asset Mutual Fund | 17 | 12 | 1119 | 1069 | 50 | 895 | 62 | json_list |
| Canara Robeco Mutual Fund | 16 | 0 | 0 | 0 | 0 | 0 | 189 | link_page |
| Bank of India Mutual Fund | 15 | 12 | 574 | 480 | 94 | 240 | 105 | link_page |
| ITI Mutual Fund | 15 | 0 | 0 | 0 | 0 | 0 | 168 | link_page |
| PGIM India Mutual Fund | 13 | 12 | 288 | 259 | 29 | 259 | 518 | pgim_api |
| Bajaj Finserv Mutual Fund | 12 | 0 | 0 | 0 | 0 | 0 | 144 | link_page |
| Samco Mutual Fund | 12 | 12 | 34 | 12 | 22 | 8 | 148 | link_page |
| JM Financial Mutual Fund | 10 | 0 | 0 | 0 | 0 | 0 | 113 | link_page |
| The Wealth Company Mutual Fund | 8 | 0 | 0 | 0 | 0 | 0 | 67 | link_page |
| Groww Mutual Fund | 8 | 7 | 487 | 461 | 26 | 328 | 689 | link_page |
| Quantum Mutual Fund | 7 | 12 | 158 | 139 | 19 | 127 | 33 | link_page |
| Taurus Mutual Fund | 7 | 0 | 0 | 0 | 0 | 0 | 84 | link_page |
| Shriram Mutual Fund | 6 | 0 | 0 | 0 | 0 | 0 | 84 | link_page |
| Helios Mutual Fund | 6 | 11 | 85 | 85 | 0 | 85 | 7 | link_page |
| NJ Mutual Fund | 5 | 12 | 36 | 35 | 1 | 35 | 53 | link_page |
| Trust Mutual Fund | 5 | 3 | 40 | 28 | 12 | 24 | 64 | link_page |
| 360 ONE Mutual Fund | 5 | 0 | 0 | 0 | 0 | 0 | 60 | link_page |
| Navi Mutual Fund | 4 | 0 | 0 | 0 | 0 | 0 | 60 | DISABLED: BLOCKED: navi.com returns 403 to this cloud IP. Needs Indian IP (D-8). |
| PPFAS Mutual Fund | 4 | 12 | 81 | 81 | 0 | 81 | 2 | link_page |
| Jio BlackRock Mutual Fund | 4 | 0 | 0 | 0 | 0 | 0 | 32 | link_page |
| Zerodha CASE Mutual Fund | 3 | 0 | 0 | 0 | 0 | 0 | 25 | link_page |
| Abakkus Mutual Fund | 3 | 1 | 8 | 8 | 0 | 4 | 32 | link_page |
| Capitalmind Mutual Fund | 2 | 2 | 20 | 20 | 0 | 2 | 49 | link_page |
| Unifi Mutual Fund | 2 | 0 | 0 | 0 | 0 | 0 | 36 | link_page |
| Old Bridge Mutual Fund | 2 | 10 | 28 | 28 | 0 | 27 | 12 | link_page |
| AlphaGrep Mutual Fund | 2 | 0 | 0 | 0 | 0 | 0 | 8 | link_page |
| Carnelian Mutual Fund | 1 | 0 | 0 | 0 | 0 | 0 | 18 | link_page |
| Choice Mutual Fund | 1 | 0 | 0 | 0 | 0 | 0 | 40 | link_page |
| ASK MUTUAL FUND | 0 | 0 | 0 | 0 | 0 | 0 | 0 | link_page |
| Angel One Mutual Fund | 0 | 12 | 24 | 15 | 9 | 14 | 10 | link_page |
| IL&FS Mutual Fund (IDF) | 0 | 0 | 0 | 0 | 0 | 0 | 12 | DISABLED: OUT OF SCOPE: IL&FS Infrastructure Debt Fund (no equity schemes); site is plain HTTP only. |
| Monarch Mutual Fund | 0 | 2 | 2 | 2 | 0 | 2 | 10 | link_page |

## Open QA queue

| check | severity | open |
|---|---|---|
| scheme_month_absent | error | 4363 |
| parse_problem | warning | 3949 |
| duplicate_isin | warning | 1946 |
| scheme_unmapped | error | 1628 |
| isin_checksum | warning | 1024 |
| duplicate_snapshot | warning | 903 |
| month_missing | error | 180 |
| as_of_mismatch | warning | 173 |
| weights_sum | error | 135 |
| unsupported_format | error | 51 |
| fetch_or_load_error | error | 34 |
| cap_list_duplicate_isin | warning | 4 |
| printed_total | warning | 2 |
