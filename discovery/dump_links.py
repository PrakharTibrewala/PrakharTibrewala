"""Dump every file-like link (label, url) an AMC's configured page yields, for writing precise include rules."""
import json, os, re, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from mflens import db
from mflens.adapters import load_configs
from mflens.adapters.base import LinkPageAdapter

def one(code):
    cfg = {**load_configs()[code], "browser": True, "capture_xhr": True}
    try:
        with db.connect() as c:
            amc = c.execute("SELECT * FROM amc WHERE short_code=%s", (code,)).fetchone()
    except Exception:               # link dumping needs no database
        amc = {"amc_id": None, "short_code": code}
    ad = LinkPageAdapter(amc, cfg)
    out = []
    try:
        for p in cfg.get("pages", []):
            out += ad._links_browser(p)
    except Exception as e:
        return code, {"error": repr(e)[:200]}
    files = sorted({(re.sub(r"\s+", " ", t)[-90:], h) for t, h in out if re.search(r"\.(xlsx?|xlsb|zip)(\?|$)", h, re.I)}, key=lambda x: x[1])
    return code, {"n": len(files), "files": files}

if __name__ == "__main__":
    res = {}
    with ProcessPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(one, c) for c in sys.argv[1:]]):
            c, r = f.result(); res[c] = r; print(c, r.get("n", r.get("error")), flush=True)
    out = os.environ.get("MFLENS_LINKS_OUT", "links_dump.json")
    json.dump(res, open(out, "w"), indent=0)
    print("wrote", out)
