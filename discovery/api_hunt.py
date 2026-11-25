"""For each AMC page: click portfolio-ish elements, record XHR endpoints whose responses contain spreadsheet URLs."""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from mflens import browser
from mflens.adapters import load_configs
RX = re.compile(r"[^\"'\s<>]+\.(?:xlsx?|xlsb|zip)\b", re.I)
CLICKS = ["text=/monthly\\s*portfolio/i", "text=/^\\s*portfolios?\\s*$/i", "text=/portfolio\\s*disclosure/i", "text=/scheme\\s*portfolio/i"]

def hunt(code):
    url = load_configs()[code].get("pages", [None])[0]
    if not url: return code, {"skip": "no page"}
    hits, texts = [], []
    try:
        with browser.page() as pg:
            def on(r):
                if r.request.resource_type in ("xhr", "fetch"):
                    try: b = r.text()
                    except Exception: return
                    fs = RX.findall(b)
                    if fs: hits.append({"m": r.request.method, "url": r.url[:200], "post": (r.request.post_data or "")[:300], "n": len(fs), "ex": fs[:4]})
            pg.on("response", on)
            pg.goto(url, wait_until="domcontentloaded", timeout=45000)
            try: pg.wait_for_load_state("networkidle", timeout=15000)
            except Exception: pass
            for c in CLICKS:
                for el in pg.locator(c).all()[:3]:
                    try: el.click(timeout=3000); pg.wait_for_timeout(2500)
                    except Exception: pass
            dom = [h for t, h in browser.links(pg, r"\.(xlsx?|xlsb|zip)(\?|$)")]
            texts = [l for l in pg.evaluate("document.body.innerText").split("\n") if re.search(r"portfolio", l, re.I)][:15]
    except Exception as e:
        return code, {"error": repr(e)[:200]}
    return code, {"api_hits": hits[:6], "dom_files": dom[:8], "n_dom": len(dom), "texts": texts}

if __name__ == "__main__":
    res = {}
    with ProcessPoolExecutor(max_workers=4) as ex:
        for f in as_completed([ex.submit(hunt, c) for c in sys.argv[1:]]):
            try:
                c, r = f.result(timeout=400)
            except Exception as e:
                continue
            res[c] = r
            json.dump(res, open("/tmp/claude-0/-home-user-PrakharTibrewala/c1d1bbf4-e0f7-5278-9006-8b71c6074a77/scratchpad/api_hunt.json", "w"), indent=1)
            print(c, "api:", len(r.get("api_hits", [])), "dom:", r.get("n_dom"), r.get("error", "")[:60], flush=True)
    json.dump(res, open("/tmp/claude-0/-home-user-PrakharTibrewala/c1d1bbf4-e0f7-5278-9006-8b71c6074a77/scratchpad/api_hunt.json", "w"), indent=1)
