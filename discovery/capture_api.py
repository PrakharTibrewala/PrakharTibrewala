"""Capture XHR requests+responses (bodies truncated) on a page, optionally after clicking things."""
import json, re, sys
from mflens import browser

url = sys.argv[1]; clicks = sys.argv[2:]
with browser.page() as pg:
    rec = []
    def on_resp(r):
        if r.request.resource_type in ("xhr", "fetch") and not re.search(r"google|clarity|notifyvisitors|clevertap|netcore|facebook|bing|activegate|rb_", r.url):
            try: body = r.text()[:1500]
            except Exception: body = "<n/a>"
            rec.append({"m": r.request.method, "url": r.url[:200], "post": (r.request.post_data or "")[:400], "status": r.status, "body": body})
    pg.on("response", on_resp)
    pg.goto(url, wait_until="domcontentloaded", timeout=90000)
    try: pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception: pass
    for c in clicks:
        try: pg.locator(c).first.click(timeout=5000); pg.wait_for_timeout(2500)
        except Exception as e: print("click failed", c, e)
    for r in rec: print(json.dumps(r)[:1800]); print()
