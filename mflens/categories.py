"""AMFI category string -> canonical SEBI category + scope tier (DECISIONS D-4/D-5)."""
import re

CANON = [
    (r"Equity Schemes? - Multi Cap", "Equity: Multi Cap", "A"),
    (r"Equity Schemes? - Large Cap", "Equity: Large Cap", "A"),
    (r"Equity Schemes? - Large & Mid Cap", "Equity: Large & Mid Cap", "A"),
    (r"Equity Schemes? - Mid Cap", "Equity: Mid Cap", "A"),
    (r"Equity Schemes? - Small Cap", "Equity: Small Cap", "A"),
    (r"Equity Schemes? - Flexi Cap", "Equity: Flexi Cap", "A"),
    (r"Equity Schemes? - Dividend Yield", "Equity: Dividend Yield", "A"),
    (r"Equity Schemes? - Value", "Equity: Value", "A"),
    (r"Equity Schemes? - Contra", "Equity: Contra", "A"),
    (r"Equity Schemes? - Focused", "Equity: Focused", "A"),
    (r"Equity Schemes - Sectoral Fund", "Equity: Sectoral", "A"),
    (r"Equity Schemes - Thematic Fund", "Equity: Thematic", "A"),
    (r"Equity Scheme - Sectoral/ Thematic", "Equity: Sectoral/Thematic (legacy label)", "A"),
    (r"Equity Schemes? - ELSS", "Equity: ELSS", "A"),
    (r"Hybrid Schemes? - Aggressive Hybrid", "Hybrid: Aggressive", "B"),
    (r"Hybrid Schemes? - Balanced Hybrid", "Hybrid: Balanced", "B"),
    (r"Hybrid Schemes? - (Dynamic Asset Allocation|Balanced Advantage)", "Hybrid: BAF/DAA", "B"),
    (r"Hybrid Schemes? - Multi Asset", "Hybrid: Multi Asset", "B"),
    (r"Hybrid Schemes? - Equity Savings", "Hybrid: Equity Savings", "B"),
    (r"Hybrid Schemes? - Arbitrage", "Hybrid: Arbitrage", "C"),
    (r"Hybrid Schemes? - Conservative", "Hybrid: Conservative", "C"),
    (r"Life Cycle Funds", "Life Cycle", "B"),
    (r"Solution Oriented|Children|Retirement", "Solution Oriented (discontinued Feb-2026)", "B"),
    (r"Index Funds - Equity|Exchange Traded Funds \(ETFs\) - Equity ETF", "Passive: Equity Index/ETF", "P"),
    (r"Other Scheme - Index Funds|Other Scheme - Other\s+ETFs|Exchange Traded Funds \(ETFs\) - Other ETF",
     "Passive: Index/ETF (legacy label)", "P"),
]


def canon(cat: str | None) -> tuple[str | None, str]:
    for rx, c, tier in CANON:
        if cat and re.search(rx, cat):
            return c, tier
    return None, "X"
