"""Month-end detection from file names / link text (AMCs use every format imaginable)."""
from __future__ import annotations
import calendar, re
from datetime import date
from urllib.parse import unquote

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_name) if m})
MONTHS.update({"sept": 9, "june": 6, "july": 7})
MON_RX = "|".join(sorted(MONTHS, key=len, reverse=True))


def month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def find_month(*texts: str) -> date | None:
    """Return the month-end date a file refers to, or None if ambiguous/absent."""
    for raw in texts:
        if not raw:
            continue
        t = unquote(raw).lower()
        t = re.sub(r"[_\-.%+/]", " ", t)
        t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
        # 31 october 2026 / october 31 2026 / oct 2026 / oct26 / october-2026
        m = re.search(rf"\b(\d{{1,2}})\s*({MON_RX})\s*,?\s*(20\d\d)\b", t) or \
            re.search(rf"\b({MON_RX})\s*(\d{{1,2}})\s*,?\s*(20\d\d)\b", t)
        if m:
            g = m.groups()
            mon = MONTHS[g[1]] if g[1] in MONTHS else MONTHS[g[0]]
            return month_end(int(g[2]), mon)
        m = re.search(rf"(?<![a-z])({MON_RX})\s*[',]?\s*(20\d\d|\d\d)(?!\d)", t)   # oct 2026 / oct'26 / october, 2026
        if m:
            y = int(m.group(2)); y = y + 2000 if y < 100 else y
            return month_end(y, MONTHS[m.group(1)])
        m = re.search(r"(?<!\d)(\d{2})(\d{2})(20\d\d)(?!\d)", t)            # 31102026
        if m and 1 <= int(m.group(2)) <= 12 and 28 <= int(m.group(1)) <= 31:
            return month_end(int(m.group(3)), int(m.group(2)))
        m = re.search(r"(?<!\d)(20\d\d)\s?(\d{2})\s?(\d{2})(?!\d)", t)       # 2026-10-31 / 20261031
        if m and 1 <= int(m.group(2)) <= 12 and 28 <= int(m.group(3)) <= 31:
            return month_end(int(m.group(1)), int(m.group(2)))
        m = re.search(r"(?<!\d)(\d{1,2})\s(\d{1,2})\s(20\d\d|\d\d)(?!\d)", t)     # 31 10 2026 / 31 03 26
        if m and 1 <= int(m.group(2)) <= 12 and 28 <= int(m.group(1)) <= 31:
            y = int(m.group(3)); y = y + 2000 if y < 100 else y
            return month_end(y, int(m.group(2)))
    return None
