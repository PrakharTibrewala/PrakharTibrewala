"""AMC adapter framework.

One adapter per AMC (config in adapters/config.py, mirrored into the amc_adapter table). A broken site breaks only
its own adapter: the runner catches everything per AMC and records it in fetch_log + qa_issue.

Most AMC sites are "a page with links to month-end files", so LinkPageAdapter is configured, not coded.
AMCs that need clicks or an API get a small subclass.
"""
from __future__ import annotations
import logging, re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import unquote, urljoin, urlparse
from .. import browser, fetch
from ..dates import find_month

log = logging.getLogger(__name__)
FILE_RX = r"\.(xlsx?|xlsb|xlsm|zip)(\?|#|$)"
DEFAULT_INCLUDE = r"portfolio|holding|monthly|month[\s_-]*end|disclosure|scheme"
DEFAULT_EXCLUDE = (r"fortnight|half[\s_-]*year|semi[\s_-]*annual|\bannual|factsheet|riskometer|risk[\s_-]*o[\s_-]*meter|"
                   r"performance|\bter\b|expense|dividend|\bidcw\b|\bnav\b|investor[\s_-]*(charter|awareness|complaint|grievance)|commission|voting|\baum\b|\bsip\b|"
                   r"overlap|stress[\s_-]*test|liquidity|potential[\s_-]*risk|\bprc\b|valuation|trustee|\bforms?\b|"
                   r"\bkim\b|\bsid\b|\bsai\b|segregat|unclaimed|tracking[\s_-]*(error|difference)|brokerage|"
                   r"related[\s_-]*party|ytm[\s_-]*report|scheme[\s_-]*summary")


@dataclass
class FileRef:
    url: str
    month_end: date
    label: str = ""
    priority: int = 0            # higher wins when several files claim the same month
    meta: dict = field(default_factory=dict)


class Adapter:
    def __init__(self, amc: dict, cfg: dict):
        self.amc, self.cfg = amc, cfg

    def discover(self) -> list[FileRef]:
        raise NotImplementedError

    def download(self, conn, ref: FileRef) -> dict:
        return fetch.download(conn, ref.url, kind="portfolio", amc_id=self.amc["amc_id"], period_hint=ref.month_end,
                              original_name=self.cfg.get("name_from_label") and ref.label or None)

    def select(self, refs: list[FileRef]) -> dict[date, list[FileRef]]:
        """Per month keep the best-priority file(s). Per-scheme-file AMCs keep all files of the month."""
        by: dict[date, list[FileRef]] = {}
        for r in refs:
            by.setdefault(r.month_end, []).append(r)
        out = {}
        for m, rs in by.items():
            rs = list({r.url: r for r in rs}.values())
            if self.cfg.get("per_scheme_files"):
                out[m] = rs
            else:
                top = max(r.priority for r in rs)
                out[m] = [r for r in rs if r.priority == top][: self.cfg.get("max_files_per_month", 3)]
        return out


class LinkPageAdapter(Adapter):
    """Collect file links from one or more pages (static HTML or rendered), then classify by month.

    cfg keys: pages [urls], browser (bool), include (regex), exclude (regex), clicks [css/text selectors],
              prefer (regex -> priority+1), per_scheme_files (bool), month_from ('label'|'url'|'both')
    """

    def _links_static(self, url: str) -> list[tuple[str, str]]:
        r = fetch.get(url)
        html = r.text
        out = []
        for m in re.finditer(r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>", html, re.I | re.S):
            href, text = m.group(1), re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()
            out.append((text, urljoin(str(r.url), href)))
        return out

    def _links_browser(self, url: str) -> list[tuple[str, str]]:
        """Render, perform configured interactions, and collect (label, url) from the DOM *and* from JSON/XHR
        responses (many SPA sites deliver file URLs only via their API).

        cfg: clicks [selector...]                   click every match once (tabs, year buttons, 'load more')
             iterate_selects [{selector, match}]    for each option of select #1 (matching regex), and for each option
                                                     of select #2 ..., select it, run 'after' clicks, collect links
             after [selector...]                     clicks after each select change (e.g. a Submit/Go button)
             capture_xhr (bool)                      harvest file URLs from XHR/fetch response bodies
        """
        found: list[tuple[str, str]] = []
        api_rx = re.compile(r"""((?:https?:)?//[^"'\s<>]+?\.(?:xlsx?|xlsb|zip)(?:\?[^"'\s<>]*)?|/[^"'\s<>]+?\.(?:xlsx?|xlsb|zip))""", re.I)

        def harvest_json(resp):
            try:
                if resp.request.resource_type not in ("xhr", "fetch"):
                    return
                body = resp.text()
            except Exception:
                return
            for m in api_rx.finditer(body):
                ctx = body[max(0, m.start() - 250): m.start()]
                href = urljoin(resp.url, m.group(1).replace("\\/", "/"))
                found.append((re.sub(r"[\"{}\[\]\\]+", " ", ctx)[-160:], href))

        with browser.page() as pg:
            if self.cfg.get("capture_xhr"):
                pg.on("response", harvest_json)
            pg.goto(url, wait_until="domcontentloaded", timeout=90000)
            self._settle(pg)
            for sel in self.cfg.get("clicks", []):
                for el in pg.locator(sel).all()[:60]:
                    try:
                        el.click(timeout=3000); pg.wait_for_timeout(self.cfg.get("click_wait_ms", 900))
                        found.extend(browser.links(pg, r"."))
                    except Exception:
                        pass
            if self.cfg.get("iterate_selects"):
                self._iterate(pg, self.cfg["iterate_selects"], found)
            for _ in range(4):
                pg.mouse.wheel(0, 4000); pg.wait_for_timeout(400)
            found.extend(browser.links(pg, r"."))
        return found

    @staticmethod
    def _settle(pg, ms=20000):
        try:
            pg.wait_for_load_state("networkidle", timeout=ms)
        except Exception:
            pass

    def _iterate(self, pg, specs: list[dict], found: list, depth: int = 0):
        spec = specs[depth]
        sel = pg.locator(spec["selector"]).first
        try:
            opts = sel.evaluate("s => [...s.options].map(o => [o.value, o.text.trim()])")
        except Exception:
            return
        rx = re.compile(spec.get("match", r"."), re.I)
        opts = [o for o in opts if o[0] and rx.search(o[1])][: spec.get("max", 24)]
        for value, text in opts:
            try:
                sel.select_option(value=value, timeout=3000)
            except Exception:       # hidden/custom-styled <select>: set value + fire change in JS
                try:
                    sel.evaluate("(s, v) => { s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }", value)
                except Exception:
                    continue
            pg.wait_for_timeout(spec.get("wait_ms", 1200))
            if depth + 1 < len(specs):
                self._iterate(pg, specs, found, depth + 1)
                continue
            for a in self.cfg.get("after", []):
                try:
                    pg.locator(a).first.click(timeout=4000); pg.wait_for_timeout(1500)
                except Exception:
                    pass
            self._settle(pg, 8000)
            found.extend(browser.links(pg, r"."))

    def discover(self) -> list[FileRef]:
        inc = re.compile(self.cfg.get("include", DEFAULT_INCLUDE), re.I)
        exc = re.compile(self.cfg.get("exclude", DEFAULT_EXCLUDE), re.I)
        file_rx = re.compile(self.cfg.get("file_rx", FILE_RX), re.I)
        prefer = re.compile(self.cfg["prefer"], re.I) if self.cfg.get("prefer") else None
        refs = []
        for page in self.cfg["pages"]:
            links = self._links_browser(page) if self.cfg.get("browser") else self._links_static(page)
            for text, href in links:
                if not file_rx.search(href):
                    continue
                path = unquote(urlparse(href).path)
                fname = path.rsplit("/", 1)[-1]
                blob = f"{text} {path}"
                if not inc.search(blob) and not self.cfg.get("include_all"):
                    continue
                if exc.search(f"{text[-120:]} {fname}"):      # exclusions look at link text + file name, not folders
                    continue
                src = self.cfg.get("month_from", "both")
                m = (find_month(fname) if src == "filename" else None) or \
                    (find_month(text) if src in ("label", "both") else None) or \
                    (find_month(urlparse(href).path) if src in ("url", "both") else None)
                if not m:
                    continue
                refs.append(FileRef(href, m, text, priority=1 if prefer and prefer.search(blob) else 0))
        return refs


REGISTRY: dict[str, type[Adapter]] = {"link_page": LinkPageAdapter}


def register(key: str):
    def deco(cls):
        REGISTRY[key] = cls
        return cls
    return deco
