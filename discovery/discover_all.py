"""Run every AMC adapter's discover() in parallel (no downloads) and report month coverage for the window."""
import json, sys, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from mflens import db
from mflens.adapters import REGISTRY, load_configs
from mflens.runner import last_n_month_ends

WINDOW = last_n_month_ends(12)


def one(code):
    cfg = load_configs()[code]
    try:
        with db.connect() as c:
            amc = c.execute("SELECT * FROM amc WHERE short_code=%s", (code,)).fetchone()
        ad = REGISTRY[cfg["adapter"]](amc, cfg)
        refs = ad.discover()
        sel = ad.select(refs)
        got = [str(m) for m in WINDOW if m in sel]
        sample = {str(m): [r.url for r in sel[m]][:2] for m in WINDOW if m in sel}
        return code, {"refs": len(refs), "window_months": len(got), "missing": [str(m) for m in WINDOW if m not in sel],
                      "sample": dict(list(sample.items())[-2:]), "hosts": sorted({__import__("urllib.parse").parse.urlparse(r.url).netloc for rs in sel.values() for r in rs})}
    except Exception as e:
        return code, {"error": repr(e)[:300]}


if __name__ == "__main__":
    codes = sys.argv[1:] or list(load_configs())
    out = {}
    with ProcessPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(one, c) for c in codes]):
            code, res = f.result()
            out[code] = res
            print(code, res.get("window_months", res.get("error")), res.get("refs"), flush=True)
    prev = json.load(open("docs/phase1_discovery.json")) if __import__("os").path.exists("docs/phase1_discovery.json") else {}
    prev.update(out); json.dump(prev, open("docs/phase1_discovery.json", "w"), indent=1, default=str)
