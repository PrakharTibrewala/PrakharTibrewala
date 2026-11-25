"""Per-AMC adapter configuration (one entry per AMC short code; see amc_registry.py).

adapter   : key in REGISTRY ('link_page' = generic link collector)
pages     : disclosure page(s) to scan
browser   : render with Chromium (JS sites) instead of plain HTTP
include   : regex a link's text+path must match;  exclude: regex that rejects it (defaults in base.py)
prefer    : regex giving priority when several files claim one month (e.g. consolidated vs per-scheme)
month_from: 'filename' | 'label' | 'url' | 'both' — where the month-end is read from
per_scheme_files: AMC publishes one file per scheme -> keep all files of a month
enabled/note: disabled adapters record why (e.g. bot wall) and every month goes to QA as missing
"""
ADAPTER_CONFIG: dict[str, dict] = {
    "sbi": {"adapter": "link_page", "pages": ["https://www.sbimf.com/portfolios"], "browser": True,
            "include": r"all-schemes-monthly-portfolio|all schemes monthly portfolio", "month_from": "filename"},
    "absl": {"adapter": "link_page", "pages": ["https://mutualfund.adityabirlacapital.com/forms-and-downloads/portfolio"],
             "browser": True, "include": r"monthly-portfolio/|monthlydisclosure", "file_rx": r"\.zip(\?|$)",
             "month_from": "filename"},
    "dsp": {"adapter": "link_page", "pages": ["https://www.dspim.com/mandatory-disclosures/portfolio-disclosures"],
            "browser": True, "include": r"monthend-portfolio|month-end-portfolio|portfolio-as-on", "month_from": "filename"},
    "ppfas": {"adapter": "link_page", "pages": ["https://amc.ppfas.com/downloads/portfolio-disclosure/"], "browser": True,
              "include": r"monthly[_-]portfolio", "prefer": r"/PPFAS_Monthly_Portfolio_Report", "max_files_per_month": 1,
              "month_from": "filename"},
    "motilal": {"adapter": "link_page", "pages": ["https://www.motilaloswalmf.com/downloads/scheme-portfolio-details"],
                "browser": True, "include": r"month-end-portfolio/.*(scheme.?portfolio|monthly)", "month_from": "filename",
                "max_files_per_month": 1},
}
