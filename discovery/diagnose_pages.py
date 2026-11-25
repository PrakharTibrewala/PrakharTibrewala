"""For AMC pages where generic discovery found nothing: dump links, dropdowns, buttons, XHR endpoints."""
import json, re, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from mflens import browser
from mflens.adapters import load_configs


def diag(code):
    url = load_configs()[code]["pages"][0]
    out = {"url": url}
    try:
        with browser.page() as pg:
            xhr = []
            pg.on("request", lambda r: xhr.append(f"{r.method} {r.url[:180]} {(r.post_data or '')[:150]}") if r.resource_type in ("xhr", "fetch") else None)
            resp = pg.goto(url, wait_until="domcontentloaded", timeout=60000)
            out["status"] = resp.status if resp else None
            try: pg.wait_for_load_state("networkidle", timeout=20000)
            except Exception: pass
            for _ in range(3): pg.mouse.wheel(0, 3000); pg.wait_for_timeout(500)
            out["title"] = pg.title()
            links = pg.eval_on_selector_all("a[href]", "as=>as.map(a=>[(a.innerText||'').trim().replace(/\\s+/g,' ').slice(0,60), a.href])")
            out["n_links"] = len(links)
            out["file_links"] = [l for l in links if re.search(r"\.(xlsx?|xlsb|zip|pdf|csv)(\?|$)", l[1], re.I)][:15]
            out["portfolio_links"] = [l for l in links if re.search(r"portfolio", " ".join(l), re.I)][:15]
            out["selects"] = pg.eval_on_selector_all("select", "ss=>ss.map(s=>({id:s.id,name:s.name,opts:[...s.options].slice(0,15).map(o=>o.text.trim())}))")
            out["comboboxes"] = pg.eval_on_selector_all("[role=combobox],[aria-haspopup=listbox]", "cs=>cs.map(c=>(c.innerText||c.getAttribute('aria-label')||'').trim().slice(0,60))")
            out["buttons"] = [b for b in pg.eval_on_selector_all("button,[role=tab],li a,.tab", "bs=>bs.map(b=>(b.innerText||'').trim().replace(/\\s+/g,' ').slice(0,50))")
                              if re.search(r"portfolio|month|20\d\d|download|disclos|equity|scheme", b, re.I)][:30]
            out["xhr"] = [x for x in dict.fromkeys(xhr) if not re.search(r"google|facebook|clarity|notifyvisitors|clevertap|netcore|bing|linkedin|hotjar|analytics|mpulse|trackjs|ipify|ipinfo|jsonip", x)][:25]
            out["text"] = re.sub(r"\s+", " ", pg.evaluate("document.body.innerText"))[:700]
    except Exception as e:
        out["error"] = repr(e)[:300]
    return code, out


if __name__ == "__main__":
    res = {}
    with ProcessPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(diag, c) for c in sys.argv[1:]]):
            c, o = f.result(); res[c] = o; print(c, o.get("status"), o.get("n_links"), len(o.get("file_links", [])), o.get("error", "")[:80], flush=True)
    json.dump(res, open("docs/phase1_page_diagnostics.json", "w"), indent=1)
