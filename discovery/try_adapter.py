"""Run an AMC adapter's discover() without a database and show which window months it finds.

    python discovery/try_adapter.py bandhan lic          # summary per AMC
    python discovery/try_adapter.py -v bandhan           # plus every selected file
"""
import sys
from mflens.adapters import REGISTRY, load_configs
from mflens.runner import last_n_month_ends


def run(code: str, verbose: bool):
    cfg = load_configs()[code]
    ad = REGISTRY[cfg["adapter"]]({"amc_id": None, "short_code": code}, cfg)
    try:
        sel = ad.select(ad.discover())
    except Exception as e:
        print(f"{code:<12} ERROR {e!r}"[:300]); return
    win = last_n_month_ends(12)
    got = [m for m in win if m in sel]
    miss = [str(m)[:7] for m in win if m not in sel]
    print(f"{code:<12} {len(got)}/12 months, {sum(len(sel[m]) for m in got)} files; missing {miss}", flush=True)
    if verbose:
        for m in sorted(sel):
            for r in sel[m]:
                print("  ", m, r.priority, r.label[:60].replace("\n", " "), r.url)


if __name__ == "__main__":
    args = sys.argv[1:]
    v = "-v" in args
    for c in [a for a in args if a != "-v"]:
        run(c, v)
