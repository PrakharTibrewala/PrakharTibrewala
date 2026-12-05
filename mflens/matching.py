"""Map a sheet's scheme title (as printed by the AMC) to an AMFI scheme_id.

Order: stored alias (scheme_alias) -> exact normalised name -> fuzzy (token-set ratio) within the same AMC.
Fuzzy matches are stored unverified; low-confidence matches are NOT used — the sheet goes to QA.
"""
from __future__ import annotations
import re
from difflib import SequenceMatcher

STOP = {"fund", "funds", "scheme", "the", "plan", "an", "open", "ended", "mutual", "mf", "of", "and", "&", "direct", "regular",
        "growth", "idcw", "option", "formerly", "known", "as", "erstwhile", "india", "ltd", "limited", "portfolio"}
FUZZY_ACCEPT = 0.90


def norm(s: str | None) -> str:
    if not s:
        return ""
    s = s.lower()
    s = re.sub(r"\(\s*(formerly|erstwhile|earlier|ex\s*:?|ex-)[^)]*\)", " ", s)   # drop "(formerly ...)", "(Ex: ...)"
    s = re.sub(r"\bg\s*-?\s*secs?\b", "gsec", s)
    s = re.sub(r"\(\s*\d+\s*days?\s*\)", " ", s)                          # FMP tenor "(1927 Days)"
    s = re.sub(r"\b(jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", lambda m: m.group(1), s)
    s = re.sub(r"\b(small|mid|large|multi|flexi|micro)\s*-?\s*cap", r"\1cap", s)
    s = re.sub(r"\bmidcap\s*(\d)", r"midcap \1", s)
    s = re.sub(r"\blarge\s*-?\s*midcap\b", "largemidcap", s)              # index name: "Nifty LargeMidcap 250"
    for a, b in ((r"\bqlty\b", "quality"), (r"\bind\b", "index"), (r"\bfof\b", "fund of"), (r"\bcri\b", "crisil"),
                 (r"\bsept?\b", "sep"), (r"\bt\.?\s*i\.?\s*g\.?\s*e\.?\s*r\.?", "tiger"), (r"\bpsu\b", "psu"),
                 (r"\betf'?s\b", "etf"), (r"\bopportunities\b", "opportunities"), (r"\bsr\b", "series"),
                 (r"\badvt\b", "advantage"), (r"\balloc\b", "allocation"), (r"\bmultiasset\b", "multi asset")):
        s = re.sub(a, b, s)
    s = re.sub(r"\(\s*an?\s+open[^)]*\)", " ", s)                          # drop "(An open ended ...)"
    s = re.sub(r"\ban?\s+open[\s-]*ended\b.*", " ", s)
    s = s.replace("&", " and ").replace("'", "").replace("\u2019", "").replace("\u2018", "")   # Children’s = Children's
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", s)        # nifty200 -> nifty 200
    toks = [t for t in s.split() if t not in STOP]
    return " ".join(toks)


def _brand_strip(n: str, brands: list[str]) -> str:
    for b in brands:
        for v in (b, b.replace(" ", "")):          # AMFI sometimes runs the brand together: "MahindraManulife Banking ..."
            if v and n.startswith(v + " "):
                return n[len(v) + 1:]
    return n


def _nums(s: str) -> set[str]:
    return set(re.findall(r"\d+", s))


# words that make two otherwise-similar names different products
DISCRIMINATORS = {"next", "plus", "momentum", "quality", "value", "alpha", "equal", "weight", "low", "volatility",
                  "smallcap", "midcap", "largecap", "multicap", "flexicap", "microcap", "etf", "of", "index", "overnight",
                  "liquid", "ultra", "short", "long", "medium", "gilt", "sdl", "gsec", "arbitrage", "savings", "hybrid",
                  "conservative", "aggressive", "dynamic", "passive", "active", "debt", "equity", "gold", "silver",
                  "conglomerate", "consumption", "banking", "psu", "infrastructure", "pharma", "healthcare", "technology",
                  "dividend", "yield", "contra", "focused", "elss", "tax", "nasdaq", "us", "global", "international"}


def score(a: str, b: str) -> float:
    if _nums(a) != _nums(b):          # Series 60 vs 61, 2027 vs 2029: never fuzzy-equal
        return 0.0
    if (set(a.split()) ^ set(b.split())) & DISCRIMINATORS:   # Nifty 50 vs Nifty Next 50, ETF vs FoF of ETF
        return 0.0
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    jacc = len(ta & tb) / len(ta | tb)
    seq = SequenceMatcher(None, a, b).ratio()
    return max(jacc, seq) if ta == tb else 0.5 * jacc + 0.5 * seq


class SchemeMatcher:
    def __init__(self, conn, amc_id: int, brands: list[str]):
        self.conn, self.amc_id = conn, amc_id
        self.brands = sorted({norm(b) for b in brands if b}, key=len, reverse=True)
        rows = conn.execute("SELECT scheme_id, scheme_name, is_live, scheme_type FROM scheme WHERE amc_id=%s", (amc_id,)).fetchall()
        self.schemes = [(r["scheme_id"], _brand_strip(norm(r["scheme_name"]), self.brands), r["is_live"], r["scheme_type"]) for r in rows]
        self.aliases = {r["alias_norm"]: r for r in conn.execute("SELECT * FROM scheme_alias WHERE amc_id=%s", (amc_id,))}

    def match(self, *titles: str | None) -> tuple[int | None, str, float, str]:
        """Returns (scheme_id|None, method, score, alias_norm_used)."""
        cands = [t for t in titles if t]
        for t in cands:
            n = norm(t)
            if n in self.aliases:
                a = self.aliases[n]
                return a["scheme_id"], "alias:" + a["method"], float(a["score"] or 1), n
        best = (None, "none", 0.0, norm(cands[0]) if cands else "")
        for t in cands:
            n = _brand_strip(norm(t), self.brands)
            if not n:
                continue
            exact = [s for s in self.schemes if s[1] == n]
            if exact:
                exact.sort(key=lambda s: (not s[2], s[3] != "Open Ended", s[0]))   # prefer live, open-ended
                if len(exact) == 1 or exact[0][2] != exact[1][2]:
                    return exact[0][0], "normalised", 1.0, norm(t)
            for sid, sn, live, st in self.schemes:
                sc = score(n, sn) + (0.02 if live else 0)
                if sc > best[2]:
                    best = (sid, "fuzzy", sc, norm(t))
        if best[2] >= FUZZY_ACCEPT:
            return best
        return None, "unmatched", best[2], best[3]

    def remember(self, alias_norm: str, scheme_id: int | None, method: str, sc: float):
        self.conn.execute("""INSERT INTO scheme_alias(amc_id, alias_norm, scheme_id, method, score, verified)
                             VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (amc_id, alias_norm) DO NOTHING""",
                          (self.amc_id, alias_norm, scheme_id, method, sc, method == "manual"))
        self.aliases[alias_norm] = {"scheme_id": scheme_id, "method": method, "score": sc}
