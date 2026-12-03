"""Render a page (optionally clicking things) and print every anchor whose text or href matches a regex,
plus the clickable elements whose text matches. For finding where an AMC hides its portfolio files.

    python discovery/dom_links.py URL [--rx portfolio] [--click "text=Monthly Portfolio"] ...
"""
import argparse, re
from mflens import browser

ap = argparse.ArgumentParser()
ap.add_argument("url")
ap.add_argument("--rx", default=r"portfolio")
ap.add_argument("--click", action="append", default=[])
ap.add_argument("--wait", type=int, default=2500)
ap.add_argument("--html", action="store_true", help="also print matching snippets of the HTML source")
a = ap.parse_args()
rx = re.compile(a.rx, re.I)
with browser.page() as pg:
    pg.goto(a.url, wait_until="domcontentloaded", timeout=90000)
    try:
        pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    for c in a.click:
        try:
            pg.locator(c).first.click(timeout=6000); pg.wait_for_timeout(a.wait)
        except Exception as e:
            print("click failed", c, str(e)[:120])
    anchors = pg.eval_on_selector_all("a", "as => as.map(a => [(a.innerText||a.title||'').trim().replace(/\\s+/g,' '), a.href || a.getAttribute('href') || ''])")
    for t, h in anchors:
        if rx.search(t) or rx.search(h):
            print("A", t[:90], "|", h[:220])
    clk = pg.eval_on_selector_all("button, [role=tab], li, option, span, div",
                                  "es => es.filter(e => e.children.length < 3).map(e => [e.tagName, (e.innerText||'').trim().replace(/\\s+/g,' ')])")
    seen = set()
    for tag, t in clk:
        if t and len(t) < 80 and rx.search(t) and (tag, t) not in seen:
            seen.add((tag, t)); print("E", tag, t)
    for s in pg.eval_on_selector_all("select", "ss => ss.map(s => [s.id, s.name, s.className, [...s.options].slice(0, 15).map(o => o.value + '=' + o.text.trim())])"):
        print("S", s)
    if a.html:
        html = pg.content()
        for m in rx.finditer(html):
            print("H", html[max(0, m.start() - 150): m.end() + 150].replace("\n", " "))
