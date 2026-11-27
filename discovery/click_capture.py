"""Usage: click_capture.py URL [click-selector ...]  -> prints XHR responses containing spreadsheet URLs, DOM file links, page text lines."""
import json, re, sys
from mflens import browser
RX = re.compile(r"[^\"'\s<>]+\.(?:xlsx?|xlsb|zip)\b", re.I)
url, clicks = sys.argv[1], sys.argv[2:]
with browser.page() as pg:
    xs = []
    def on(r):
        if r.request.resource_type in ("xhr", "fetch"):
            try: b = r.text()
            except Exception: return
            xs.append((r.request.method, r.url[:180], (r.request.post_data or "")[:200], len(RX.findall(b)), b[:500]))
    pg.on("response", on)
    pg.goto(url, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(8000)
    for c in clicks:
        try: pg.locator(c).first.click(timeout=8000); pg.wait_for_timeout(4000); print("clicked", c, "->", pg.url)
        except Exception as e: print("noclick", c, str(e)[:80])
    print("URL", pg.url)
    for x in xs:
        if x[3]: print("XHR", json.dumps(x)[:700])
    fl = browser.links(pg, r"\.(xlsx?|xlsb|zip)(\?|$)")
    print("DOM files", len(fl)); [print("  ", t[:40], "|", h[-120:]) for t, h in fl[:12]]
    print("TEXT", [l for l in pg.evaluate("document.body.innerText").split("\n") if re.search(r"portfolio|month|20\d\d", l, re.I)][:20])
