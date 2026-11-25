"""Headless Chromium helper for JS-rendered pages (AMFI, many AMC sites)."""
from __future__ import annotations
from contextlib import contextmanager
from playwright.sync_api import sync_playwright
from . import config


@contextmanager
def page(**ctx_kw):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=config.CHROMIUM_PATH, args=["--no-sandbox"])
        ctx = b.new_context(user_agent=config.USER_AGENT, viewport={"width": 1400, "height": 1000},
                            accept_downloads=True, **ctx_kw)
        pg = ctx.new_page()
        try:
            yield pg
        finally:
            ctx.close(); b.close()


def links(pg, pattern: str = r"\.(xlsx?|xlsb|zip|pdf|csv)(\?|$)") -> list[tuple[str, str]]:
    return pg.eval_on_selector_all(
        "a[href]",
        """(as, pat) => { const re = new RegExp(pat, 'i');
             return as.map(a => [(a.innerText || a.title || '').trim().replace(/\\s+/g, ' '), a.href])
                      .filter(([t, h]) => re.test(h)); }""", pattern)
