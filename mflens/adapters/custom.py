"""Adapters that need more than 'collect links from a page'. Each is registered under its own key."""
from __future__ import annotations
from .base import LinkPageAdapter, register  # noqa: F401

import json
import re
import logging
from datetime import date
from .base import Adapter, FileRef
from .. import fetch
from ..dates import find_month

log = logging.getLogger(__name__)


@register("hdfc_api")
class HdfcApiAdapter(Adapter):
    """HDFC: cms.hdfcfund.com API -> per-scheme monthly XLSX on files.hdfcfund.com."""
    API = "https://cms.hdfcfund.com/en/hdfc/api/v2/disclosures/"

    def _post(self, ep, data):
        r = fetch.get(self.API + ep, method="POST", files={k: (None, str(v)) for k, v in data.items()},
                      headers={"Origin": "https://www.hdfcfund.com", "Referer": "https://www.hdfcfund.com/"})
        r.raise_for_status()
        return r.json()["data"]

    def discover(self):
        refs = []
        for y in sorted({date.today().year, date.today().year - 1}):
            months = self._post("portfolioMonths", {"year": y, "type": "monthly"}).get("months") or {}
            for m in months:
                for f in self._post("monthfortportfolio", {"year": y, "type": "monthly", "month": m}).get("files", []):
                    url, title = f["file"]["url"], f.get("title", "")
                    me = find_month(title) or find_month(url)
                    if me and me.month == int(m) and me.year == y:
                        refs.append(FileRef(url, me, title))
        return refs


@register("json_list")
class JsonListAdapter(Adapter):
    """Paged JSON API that lists documents. cfg: endpoint, payload (dict with '{page}'/'{size}' placeholders),
    items (dot path to list), url_field, title_field (dot paths allowed, e.g. 'title.text'), base, size, max_pages,
    include (regex on title), stop_before (date). url_prefix: plain string prefix (path kept, spaces %-quoted) used instead
    of urljoin when the API returns site-absolute paths that live under a sub-path (ICICI: /blob)."""

    def discover(self):
        import re as _re
        from urllib.parse import urljoin
        cfg, refs = self.cfg, []
        inc = _re.compile(cfg.get("include", "."), _re.I)
        exc = _re.compile(cfg.get("exclude", r"half[\s-]*year|fortnight"), _re.I)
        oldest = min(_window())
        for page in range(1, cfg.get("max_pages", 60) + 1):
            q = '"' if cfg.get("string_paging") else ""          # ICICI's API wants "1", not 1
            payload = json.loads(json.dumps(cfg["payload"]).replace('"{page}"', f"{q}{page}{q}").replace('"{size}"', f"{q}{cfg.get('size', 100)}{q}"))
            r = fetch.get(cfg["endpoint"], method="POST", json=payload, headers=cfg.get("headers", {}))
            r.raise_for_status()
            items = r.json()
            for k in cfg["items"].split("."):
                items = items[k]
            if not items:
                break
            page_months = []
            for it in items:
                title, url = _dig(it, cfg["title_field"]) or "", _dig(it, cfg["url_field"])
                if not url or not inc.search(title) or exc.search(title):
                    continue
                me = find_month(title) or find_month(url)
                if me:
                    page_months.append(me)
                    if cfg.get("url_prefix"):
                        from urllib.parse import quote
                        full = cfg["url_prefix"].rstrip("/") + quote(url if url.startswith("/") else "/" + url, safe="/-_.~%")
                    else:
                        full = urljoin(cfg["base"], url)
                    refs.append(FileRef(full, me, title))
            if page_months and max(page_months) < oldest:      # results are newest-first: stop once past the window
                break
        return refs


def _dig(obj, path):
    for k in path.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


def _window():
    from ..runner import last_n_month_ends
    return last_n_month_ends(12)


@register("axis_api")
class AxisApiAdapter(Adapter):
    """Axis: bearer token from /cms/token, then consolidated monthly portfolio per (year, month)."""
    BASE = "https://www.axismf.com/cms/"
    H = {"Origin": "https://www.axismf.com", "Referer": "https://www.axismf.com/statutory-disclosures"}

    def discover(self):
        import calendar, re as _re
        tok = fetch.get(self.BASE + "token", method="POST", json={}, headers=self.H).json()["data"]["token"]
        refs = []
        for me in _window():
            # files are listed under the month they were posted (month-end itself, or early next month)
            for y, m in {(me.year, me.month), ((me.year + me.month // 12), me.month % 12 + 1)}:
                r = fetch.get(self.BASE + "get-scheme-documents", method="POST", headers={**self.H, "Authorization": tok},
                              json={"sdType": "yearMonthSchemeDocs", "sdID": "sdMonthSchemePortfolio", "year": str(y),
                                    "month": calendar.month_name[m], "schemeCode": "Consolidated"})
                for d in r.json()["data"].get("documentList") or []:
                    name = d.get("documentName") or ""
                    if _re.search(r"^\s*monthly\s*portfolio", name, _re.I):
                        fm = find_month(name) or find_month(d.get("docuementURL", ""))
                        if fm == me:
                            refs.append(FileRef(d["docuementURL"], me, name))
        return refs


@register("quant_api")
class QuantApiAdapter(Adapter):
    """quant: page method statutorydisclosures.aspx/displaydisclouser returns HTML anchors per (year, category)."""
    URL = "https://quantmutual.com/statutorydisclosures.aspx/displaydisclouser"

    def discover(self):
        import re as _re
        from html import unescape
        from urllib.parse import urljoin
        refs = []
        for y in sorted({m.year for m in _window()}):
            r = fetch.get(self.URL, method="POST", content="{id:'%d',cat:'Monthly Portfolio'}" % y,
                          headers={"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest",
                                   "Referer": "https://quantmutual.com/statutory-disclosures"})
            body = unescape(r.text.encode().decode("unicode_escape", "ignore"))
            for href, text in _re.findall(r"""href=['"]([^'"]+\.xlsx?)['"][^>]*>(.*?)</a>""", body, _re.I | _re.S):
                text = _re.sub(r"<[^>]+>|\s+", " ", text).strip()
                me = find_month(text) or find_month(href)          # never infer the year from the request
                if me:
                    refs.append(FileRef(urljoin("https://quantmutual.com/", href), me, text))
        return refs


@register("whiteoak_api")
class WhiteOakAdapter(Adapter):
    """WhiteOak: Strapi CMS /api/scheme-portfolios (one file per scheme per month, period='Monthly')."""
    URL = "https://cms.whiteoakamc.com/api/scheme-portfolios"

    def discover(self):
        refs, oldest = [], min(_window())
        for page in range(1, 40):
            r = fetch.get(self.URL, params={"pagination[page]": page, "pagination[pageSize]": 100, "populate": "*",
                                            "sort[0]": "published_date:desc", "filters[period][$eq]": "Monthly"})
            data = r.json().get("data") or []
            if not data:
                break
            for d in data:
                a = d["attributes"]
                f = ((a.get("doc_file") or {}).get("data") or {}).get("attributes") or {}
                url = f.get("url") or a.get("doc_link")
                me = find_month(a.get("doc_name", "")) or find_month(f.get("name", ""))
                if url and me and not re_fortnight(a.get("doc_name", "")):
                    refs.append(FileRef(url if url.startswith("http") else "https://cms.whiteoakamc.com" + url, me, a.get("doc_name", "")))
            dates = [d["attributes"].get("published_date") or "" for d in data]
            if dates and min(dates) < str(oldest):
                break
        return refs


@register("invesco_api")
class InvescoAdapter(Adapter):
    """Invesco: the literature page's own list API, /api/CompleteMonthlyHoldings?year=YYYY&classification=<c>.
    One record per scheme with <Mon>Url and <Mon>Name ('11/25'); the month comes from <Mon>Name and must agree
    with the field it sits in. The page only ever requests classification=equity for the current year, which
    is why hybrid schemes and the previous year were missed before (D-26)."""
    URL = "https://www.invescomutualfund.com/api/CompleteMonthlyHoldings"
    MONS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    def discover(self):
        import calendar
        win = set(_window())
        refs = []
        for year in sorted({m.year for m in win}):
            for cls in self.cfg.get("classifications", ["equity", "hybrid"]):
                for rec in fetch.get(self.URL, params={"year": year, "classification": cls}).json() or []:
                    name = (rec.get("Name") or "").strip()
                    for i, mon in enumerate(self.MONS, 1):
                        url, lab = rec.get(f"{mon}Url"), (rec.get(f"{mon}Name") or "").strip()
                        if not url:
                            continue
                        mm = re.fullmatch(r"(\d{1,2})/(\d{2})", lab)
                        if not mm or (int(mm.group(1)), 2000 + int(mm.group(2))) != (i, year):
                            log.warning("invesco: %s %s%s label %r does not match its field; skipped", name, mon, year, lab)
                            continue
                        me = date(year, i, calendar.monthrange(year, i)[1])
                        if me in win:
                            refs.append(FileRef(url, me, f"{name} | {cls} | {lab}"))
        return refs


@register("pgim_api")
class PgimAdapter(Adapter):
    """PGIM India: /api/v1/brochure/published/disclosure (monthly-portfolio section, all tabs)."""
    URL = "https://www.pgimindia.com/api/v1/brochure/published/disclosure"

    def discover(self):
        r = fetch.get(self.URL, method="POST", json={"headerId": 2, "sectionId": self.cfg.get("section", "SECTION_747960037"),
                                                     "source": "W", "branchCode": None})
        refs = []
        for tab in r.json().get("data") or []:
            for c in tab.get("content") or []:
                title, path = c.get("title") or "", c.get("pdfPath") or ""
                if not path.lower().endswith((".xls", ".xlsx", ".xlsb", ".zip")) or re_fortnight(title):
                    continue
                me = find_month(c.get("dateMonthYear") or "") or find_month(title)
                if me:
                    refs.append(FileRef(path.replace(" ", "%20"), me, title))
        return refs


def re_fortnight(s: str) -> bool:
    import re as _re
    return bool(_re.search(r"fortnight|half[\s-]*year|weekly|daily|adhoc|ad-hoc", s or "", _re.I))


@register("uti_api")
class UtiAdapter(Adapter):
    """UTI: /api/get-consolidate-portfolio-disclosure?year=YYYY&month=Name -> ZIP of all scheme portfolios."""

    def discover(self):
        import calendar
        refs = []
        for me in _window():
            r = fetch.get("https://www.utimf.com/api/get-consolidate-portfolio-disclosure",
                          params={"year": me.year, "month": calendar.month_name[me.month]})
            for row in r.json().get("rows") or []:
                url = row.get("doc") or row.get("url")
                fm = find_month(row.get("name", "")) or find_month(url or "")
                if url and fm == me:
                    refs.append(FileRef(url, me, row.get("name", "")))
        return refs


@register("trust_api")
class TrustApiAdapter(Adapter):
    """Trust MF: /api/api/Trust/GetData (disclosuresweb.xml / GetDisclosureByType, slug portfolio-monthly-disclosure).
    Month-end is read from the title ("... as on 31.10.2026"); file names after Feb-2026 carry no date."""
    URL = "https://www.trustmf.com/api/api/Trust/GetData"

    def discover(self):
        from urllib.parse import quote
        r = fetch.get(self.URL, method="POST", json={
            "systemQueryFileName": "disclosuresweb.xml", "tagName": "GetDisclosureByType", "searchField": "", "searchValue": "",
            "sortField": "uploaddate", "sortDirection": "DESC", "replaceField": "_slug_", "replaceValue": "portfolio-monthly-disclosure"},
            headers={"Origin": "https://www.trustmf.com", "Referer": "https://www.trustmf.com/disclosures"})
        r.raise_for_status()
        refs = []
        for x in r.json().get("resultSetArray") or []:
            title, url = x.get("title") or "", x.get("fileurl") or ""
            me = find_month(title)
            if me and url and not re_fortnight(title) and url.lower().endswith((".xls", ".xlsx", ".xlsb", ".zip")):
                refs.append(FileRef(quote(url, safe=":/?=&%"), me, title))
        return refs


@register("navi_api")
class NaviAdapter(Adapter):
    """Navi: WordPress REST nv/v1/documents (category 884 = Monthly portfolio), one file per scheme.
    Needs the page's WP nonce. The month-end is read from each file's title, never from the request."""
    PAGE = "https://navi.com/mutual-fund/downloads/portfolio/"

    def discover(self):
        import calendar, html, re as _re
        page = fetch.get(self.PAGE).text
        nonce = _re.search(r'navi_property = \{[^}]*"nonce":"(\w+)"', page).group(1)
        refs = []
        for me in _window():
            fy = f"{me.year}-{me.year + 1}" if me.month >= 4 else f"{me.year - 1}-{me.year}"
            r = fetch.get("https://navi.com/wp-json/nv/v1/documents", method="POST",
                          data={"financial_year": fy, "value": calendar.month_name[me.month], "category": "884",
                                "type": "Monthly", "order": "DESC"},
                          headers={"WP-NONCE": nonce, "X-Requested-With": "XMLHttpRequest", "Referer": self.PAGE})
            for d in r.json().get("data") or []:
                title = html.unescape(d.get("title") or "")
                fm = find_month(title) or find_month(d.get("url") or "")
                if d.get("url") and fm == me and not re_fortnight(title):
                    refs.append(FileRef(d["url"], me, title))
        return refs


@register("regex_page")
class RegexPageAdapter(Adapter):
    """Static page whose file list is embedded in the HTML/JS source (not as <a> tags).
    cfg: pages, item_rx (regex with named groups 'title' and 'url'), include/exclude (regex on title+url),
         month_from ('title' | 'url' | 'both'), slice [start_rx, end_rx], base (url to resolve relative links against)."""

    def discover(self):
        import re as _re
        from urllib.parse import urljoin
        from .base import DEFAULT_EXCLUDE
        rx = _re.compile(self.cfg["item_rx"], _re.S)
        inc = _re.compile(self.cfg.get("include", "."), _re.I)
        exc = _re.compile(self.cfg.get("exclude", DEFAULT_EXCLUDE), _re.I)
        refs = []
        for page in self.cfg["pages"]:
            r = fetch.get(page)
            text = r.text
            if self.cfg.get("slice"):        # [start_rx, end_rx]: only read items inside one section
                a = _re.search(self.cfg["slice"][0], text, _re.S)
                if not a:
                    continue
                b = _re.search(self.cfg["slice"][1], text[a.end():], _re.S)
                text = text[a.end(): a.end() + b.start()] if b else text[a.end():]
            for m in rx.finditer(text):
                title, url = m.group("title").strip(), urljoin(self.cfg.get("base") or str(r.url), m.group("url").replace("\\/", "/")).replace(" ", "%20")
                blob = f"{title} {url}"
                fname = url.split("?")[0].rsplit("/", 1)[-1]
                # exclusions look at the title + file name only, not folders (e.g. '/Monthly-Fortnightly-Portfolio/')
                if not inc.search(blob) or exc.search(title) or re_fortnight(f"{title} {fname}"):
                    continue
                src = self.cfg.get("month_from", "both")
                me = (find_month(title) if src in ("title", "both") else None) or (find_month(fname) if src in ("url", "both") else None)
                if me:
                    refs.append(FileRef(url, me, title))
        return refs


@register("form_post_html")
class FormPostHtmlAdapter(Adapter):
    """A form endpoint that returns an HTML fragment of file anchors for one (year, month).
    cfg: endpoint, data (dict; '{year}', '{month}', '{month_name}' placeholders), referer, include (regex on caption+href),
         anchor_rx (optional; default <a href=...>caption</a>), base.
    The month-end is read from each anchor's caption or file name; it is never taken from the request."""

    def discover(self):
        import calendar, re as _re
        from html import unescape
        from urllib.parse import urljoin, quote
        cfg, refs = self.cfg, []
        arx = _re.compile(cfg.get("anchor_rx", r"""<a[^>]+href=["']([^"']+)["'][^>]*>(.*?)</a>"""), _re.I | _re.S)
        inc = _re.compile(cfg.get("include", "."), _re.I)
        for me in _window():
            data = {k: str(v).format(year=me.year, month=me.month, month_name=calendar.month_name[me.month])
                    for k, v in cfg["data"].items()}
            r = fetch.get(cfg["endpoint"], method="POST", data=data,
                          headers={"X-Requested-With": "XMLHttpRequest", "Referer": cfg.get("referer", cfg["endpoint"])})
            for href, cap in arx.findall(r.text):
                cap = _re.sub(r"<[^>]+>|\s+", " ", unescape(cap)).strip()
                url = quote(urljoin(cfg["base"], href.strip()), safe=":/?=&%")
                if not inc.search(f"{cap} {href}") or re_fortnight(cap):
                    continue
                fm = find_month(cap) or find_month(href.rsplit("/", 1)[-1])
                if fm == me:
                    refs.append(FileRef(url, me, cap))
        return refs


@register("manual_drop")
class ManualDropAdapter(Adapter):
    """Files a person downloaded by hand from the AMC site (DECISIONS D-8b), for sites behind a CAPTCHA.

    Drop the AMC's official file, unrenamed, into <raw_dir>/manual_drop/<short_code>/. The month comes from the
    file name only; a file whose name has no month is skipped (never guessed). Optional sidecar
    '<file>.url' holds the page/URL it was downloaded from and is kept as the label for provenance.
    """
    EXT = (".xls", ".xlsx", ".xlsb", ".xlsm", ".zip")

    def folder(self):
        from ..config import raw_dir
        return raw_dir() / "manual_drop" / self.amc["short_code"]

    def discover(self) -> list[FileRef]:
        d = self.folder()
        out = []
        if not d.is_dir():
            return out
        for p in sorted(d.iterdir()):
            if not p.is_file() or p.suffix.lower() not in self.EXT:
                continue
            m = find_month(p.stem)
            if not m:
                continue
            side = p.with_name(p.name + ".url")
            src = side.read_text().strip() if side.exists() else ""
            out.append(FileRef(f"manual://{self.amc['short_code']}/{p.name}", m,
                               label=f"{p.name} (manual drop{'; from ' + src if src else ''})", meta={"path": str(p)}))
        return out

    def download(self, conn, ref: FileRef) -> dict:
        from .. import rawstore
        from pathlib import Path
        p = Path(ref.meta["path"])
        return rawstore.store_bytes(conn, p.read_bytes(), kind="portfolio", original_name=p.name, source_url=ref.url,
                                    amc_id=self.amc["amc_id"], period_hint=ref.month_end, content_type=None)


@register("bandhan_ui")
class BandhanUiAdapter(Adapter):
    """Bandhan's portfolio page fetches one (scheme, month) record at a time from an encrypted API and decrypts it in
    the page. We drive the page's own Year / Month / Scheme dropdowns and read each decrypted record with the
    read-only JSON.parse hook (no API replay, no crypto). Month comes from the record's document_name and must equal
    the month requested. Only schemes in the page's current scheme list are reachable (closed schemes drop off)."""
    PAGE = "https://bandhanmutual.com/statutory-disclosures/scheme-portfolios/monthly-half-yearly"

    def discover(self) -> list[FileRef]:
        import calendar, html, json, time
        from .. import browser
        from ..runner import last_n_month_ends
        from .base import JSON_HOOK
        months = self.cfg.get("months_override") or getattr(self, "window", None) or last_n_month_ends(self.cfg.get("months", 12))
        months = [m for m in months if m not in getattr(self, "skip_months", set())]
        out: dict[str, FileRef] = {}
        with browser.page() as pg:
            pg.add_init_script(JSON_HOOK)
            pg.goto(self.PAGE, wait_until="load", timeout=120000)
            pg.wait_for_timeout(8000)
            drops = pg.locator("button:has(div.truncate)")

            def count():
                return pg.evaluate("(window.__mflJson || []).length")

            def current(i):
                return drops.nth(i).inner_text().strip()

            def choose(i, text):
                if current(i) == text:
                    return
                n = count()
                drops.nth(i).click(timeout=self.cfg.get("click_timeout_ms", 90000))   # the page stays busy ~25 s per record
                pg.wait_for_timeout(400)
                pg.locator("li").filter(has_text=text).get_by_text(text, exact=True).first.click(timeout=8000)
                t0 = time.time()
                while count() <= n and time.time() - t0 < self.cfg.get("wait_s", 6):
                    pg.wait_for_timeout(300)

            first = json.loads(pg.evaluate("window.__mflJson[0]"))
            schemes = self._in_scope(first.get("scheme_titles") or [])
            texts: list[str] = []

            def reload(me):
                # a stuck page (e.g. after the machine slept) is replaced, keeping the records read so far
                texts.extend(pg.evaluate("window.__mflJson || []"))
                pg.goto(self.PAGE, wait_until="load", timeout=120000)
                pg.wait_for_timeout(8000)
                choose(0, str(me.year))
                choose(1, calendar.month_name[me.month])

            for me in months:
                try:
                    choose(0, str(me.year))
                    choose(1, calendar.month_name[me.month])
                except Exception as e:  # a year/month the page does not offer
                    log.warning("bandhan: cannot select %s: %s", me, e)
                    continue
                fails = 0
                for s in schemes:
                    for attempt in (1, 2):
                        try:
                            choose(2, s)
                            break
                        except Exception as e:
                            log.warning("bandhan: scheme %s %s (try %d): %s", s, me, attempt, str(e)[:120])
                            fails += 1
                            try:
                                reload(me)
                            except Exception as e2:
                                log.warning("bandhan: reload failed %s: %s", me, str(e2)[:120])
                    if fails >= self.cfg.get("max_fails_per_month", 6):
                        log.warning("bandhan: giving up on %s after %d failures", me, fails)
                        break
                    time.sleep(self.cfg.get("delay_s", 0.3))
                log.info("bandhan: walked %s", me)
            texts.extend(pg.evaluate("window.__mflJson || []"))
        for t in texts:
            try:
                d = json.loads(t)
            except Exception:
                continue
            for rec in d.get("data") or []:
                acf = rec.get("acf_fields") or {}
                doc = html.unescape(acf.get("document_name") or rec.get("title") or "")
                m = find_month(doc)
                if not m:
                    continue
                scheme = ((acf.get("funds_mapping") or {}).get("post_title")) or ""
                for f in acf.get("disclosure_files") or []:
                    u = (f.get("url") or "").replace(" ", "%20")
                    if u.lower().split("?")[0].endswith((".xls", ".xlsx", ".xlsb", ".zip")):
                        out[u] = FileRef(u, m, label=f"{doc} | {scheme}")
        return list(out.values())

    def _in_scope(self, titles: list[str]) -> list[str]:
        """Each scheme-month costs ~25 s on this site, so with `scope_tiers` set only schemes that match a live AMFI
        scheme in those tiers are requested. A title the matcher cannot place is still requested (never dropped
        on a guess); the skipped titles are logged."""
        tiers = self.cfg.get("scope_tiers")
        if not tiers:
            return titles
        from .. import db
        from ..loader import _brands
        from ..matching import SchemeMatcher
        with db.connect() as c:
            m = SchemeMatcher(c, self.amc["amc_id"], _brands(c, self.amc["amc_id"]))
            tier = {r["scheme_id"]: (r["scope_tier"], r["is_live"]) for r in
                    c.execute("SELECT scheme_id, scope_tier, is_live FROM scheme WHERE amc_id=%s", (self.amc["amc_id"],))}
        keep, skip = [], []
        for t in titles:
            sid = m.match(t)[0]
            (keep if sid is None or (tier.get(sid, (None, False))[0] in tiers and tier[sid][1]) else skip).append(t)
        log.info("bandhan: requesting %d of %d schemes (tiers %s); skipped: %s", len(keep), len(titles), tiers, skip)
        return keep


@register("bajaj_ajax")
class BajajAjaxAdapter(Adapter):
    """Bajaj Finserv's downloads page fills its 'Monthly Portfolio' accordion (section_id 757) from a public
    admin-ajax action (bajaj_get_downloads) keyed by financial year ('2026-27') and month name. The nonce comes
    from the page's own bajajDownloads config. Month is taken from the file title and must equal the request."""

    def discover(self) -> list[FileRef]:
        import calendar, html, re
        from ..runner import last_n_month_ends
        page = self.cfg.get("page", "https://www.bajajamc.com/downloads")
        t = fetch.get(page).text
        m = re.search(r"var bajajDownloads = (\{.*?\});", t)
        if not m:
            raise RuntimeError("bajajDownloads config not found on page")
        js = json.loads(m.group(1))
        out = []
        for me in last_n_month_ends(self.cfg.get("months", 12)):
            fy0 = me.year if me.month >= 4 else me.year - 1
            data = {"action": "bajaj_get_downloads", "nonce": js["nonce"], "section_id": str(self.cfg.get("section_id", 757)),
                    "year": f"{fy0}-{str(fy0 + 1)[-2:]}", "month": calendar.month_name[me.month]}
            r = fetch.get(js["ajaxUrl"], method="POST", data=data, headers={"Referer": page})
            body = (r.json().get("data") or {}).get("html") or ""
            for title, url in re.findall(r'bd-download-title">([^<]*)<.*?href="([^"]+)"', body, re.S):
                title = html.unescape(title).strip()
                if find_month(title) != me or not re.search(self.cfg.get("include", "portfolio"), title, re.I):
                    continue
                out.append(FileRef(html.unescape(url), me, label=title))
        return out


@register("select_filter_page")
class SelectFilterPageAdapter(Adapter):
    """Static page with <select> year/month filters submitted as GET params (e.g. a Drupal exposed view, Taurus).
    The option value for each year/month is read from the page's own <select> each run (no hard-coded ids), then one
    GET per window month. Month comes from the file name/link text and must equal the month requested.
    cfg: page, year_param, month_param, include, exclude."""

    def discover(self) -> list[FileRef]:
        import calendar, html as _html, re
        from urllib.parse import urljoin, unquote
        from ..runner import last_n_month_ends
        page = self.cfg["page"]
        t = fetch.get(page).text

        def options(name):
            m = re.search(rf'<select[^>]*name="{re.escape(name)}"[^>]*>(.*?)</select>', t, re.S)
            if not m:
                raise RuntimeError(f"select {name} not found")
            return {lbl.strip(): val for val, lbl in re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)<', m.group(1))}
        years, months = options(self.cfg["year_param"]), options(self.cfg["month_param"])
        inc = re.compile(self.cfg.get("include", "portfolio"), re.I)
        exc = re.compile(self.cfg.get("exclude", r"fortnight|half"), re.I)
        out = []
        for me in last_n_month_ends(self.cfg.get("months", 12)):
            y, mo = years.get(str(me.year)), months.get(calendar.month_name[me.month])
            if not (y and mo):
                continue
            r = fetch.get(page, params={self.cfg["year_param"]: y, self.cfg["month_param"]: mo})
            for href, text in re.findall(r"<a\b[^>]*href\s*=\s*['\"]\s*([^'\"]+?)\s*['\"][^>]*>(.*?)</a>", r.text, re.S):
                if not re.search(r"\.(xlsx?|xlsb|zip)(\?|$)", href, re.I):
                    continue
                url = urljoin(str(r.url), href.replace(" ", "%20"))
                fname = unquote(url.split("?")[0].rsplit("/", 1)[-1])
                label = _html.unescape(re.sub(r"<[^>]+>|\s+", " ", text)).strip()
                if not inc.search(fname + " " + label) or exc.search(fname + " " + label):
                    continue
                if (find_month(fname) or find_month(label)) != me:
                    continue
                out.append(FileRef(url, me, label=label or fname))
        return out


@register("strapi_api")
class StrapiApiAdapter(Adapter):
    """Public Strapi collection that lists document records (e.g. AlphaGrep's /api/portfolios).
    cfg: endpoint, params, base (for relative /uploads urls), require {dotted.path: regex} on each record,
         title_field (dotted path), file_field (dotted path to a media object with url/name/hash).
    Month comes from the media file name/hash (which carry the year); titles like 'September Report' alone are not used."""

    @staticmethod
    def _get(o, path):
        for k in path.split("."):
            o = (o or {}).get(k) if isinstance(o, dict) else None
        return o

    def discover(self) -> list[FileRef]:
        import re
        from urllib.parse import urljoin
        out, page = [], 1
        while True:
            params = dict(self.cfg.get("params", {}), **{"pagination[page]": page, "pagination[pageSize]": 100})
            d = fetch.get(self.cfg["endpoint"], params=params).json()
            for rec in d.get("data") or []:
                if any(not re.search(rx, str(self._get(rec, p) or ""), re.I) for p, rx in self.cfg.get("require", {}).items()):
                    continue
                media = self._get(rec, self.cfg.get("file_field", "file"))
                for f in (media if isinstance(media, list) else [media]):
                    if not f or not f.get("url"):
                        continue
                    name = f.get("name") or ""
                    m = find_month(name) or find_month(f.get("hash") or "")
                    if not m:
                        continue
                    title = str(self._get(rec, self.cfg.get("title_field", "title")) or "")
                    out.append(FileRef(urljoin(self.cfg["base"], f["url"]), m, label=f"{title} | {name}"))
            pg = (d.get("meta") or {}).get("pagination") or {}
            if page >= pg.get("pageCount", 1):
                break
            page += 1
        return out


@register("jio_ui")
class JioUiAdapter(Adapter):
    """Jio BlackRock: a Next.js page whose fiscal-year / month pickers (Ant Design) call a server action that returns
    the month's documents. We drive the pickers per window month and read the action's responses (read-only).
    Month comes from the record title ('...-Monthly-Portfolio-31-10-2026') and must equal the month requested."""
    PAGE = "https://www.jioblackrockamc.com/statutory-disclosure/disclosures/monthly-portfolio-disclosure"

    def discover(self) -> list[FileRef]:
        import calendar, re, time
        from .. import browser
        from ..runner import last_n_month_ends
        bodies, unreachable, extra = [], [], []
        with browser.page() as pg:
            pg.on("response", lambda r: bodies.append(r) if r.request.method == "POST" and "/statutory-disclosure/" in r.url else None)
            pg.goto(self.cfg.get("page", self.PAGE), wait_until="load", timeout=120000)
            pg.wait_for_timeout(6000)
            sels = pg.locator(".ant-select")

            def pick(i, title):
                cur = sels.nth(i).locator(".ant-select-selection-item").get_attribute("title")
                if cur == title:
                    return
                n = len(bodies)
                sels.nth(i).click()
                pg.wait_for_timeout(600)
                opt = pg.locator(f".ant-select-dropdown:visible .ant-select-item-option[title='{title}']")
                for _ in range(6):          # options are a virtual list: scroll until the wanted one is rendered
                    if opt.count():
                        break
                    pg.locator(".ant-select-dropdown:visible .rc-virtual-list-holder").evaluate("e => e.scrollTop += 200")
                    pg.wait_for_timeout(300)
                if opt.count() == 0:
                    pg.keyboard.press("Escape")
                    raise LookupError(title)
                opt.first.click()
                t0 = time.time()
                while len(bodies) <= n and time.time() - t0 < 20:
                    pg.wait_for_timeout(300)
                pg.wait_for_timeout(800)

            for me in last_n_month_ends(self.cfg.get("months", 12)):
                fy0 = me.year if me.month >= 4 else me.year - 1
                try:
                    pick(0, f"{fy0}-{fy0 + 1}")
                    pick(1, calendar.month_name[me.month])
                except LookupError:
                    # the site's FY month list stops at December; 'View All' + month returns that month of every
                    # year, and each record's own title still decides its month below
                    try:
                        pick(0, "View All")
                        pick(1, calendar.month_name[me.month])
                    except LookupError as e:
                        log.warning("jio: option %s not offered by the pickers for %s; calling the page's action", e, me)
                        unreachable.append((f"FI{fy0}-{fy0 + 1}", calendar.month_name[me.month]))
                time.sleep(self.cfg.get("delay_s", 0.5))
            # Months the pickers cannot select (the site's month list stops at December): send the same server
            # action the pickers send, with the action id and headers captured from the page's own request.
            if unreachable and bodies:
                req = bodies[-1].request
                hdr = {k: v for k, v in req.headers.items() if k.lower() in ("next-action", "next-router-state-tree", "content-type", "accept")}
                tmpl = json.loads(req.post_data)
                for fy, mon in unreachable:
                    tmpl[1] = dict(tmpl[1], year=fy, month=mon)
                    txt = pg.evaluate("([u, h, b]) => fetch(u, {method: 'POST', headers: h, body: b}).then(r => r.text())",
                                      [req.url, hdr, json.dumps(tmpl)])
                    extra.append(txt)
                    time.sleep(self.cfg.get("delay_s", 0.5))
            texts = list(extra)
            for r in bodies:
                try:
                    texts.append(r.text())
                except Exception:
                    pass
        out = {}
        for t in texts:
            for line in t.splitlines():
                m = re.match(r"^\w+:(\{.*\})\s*$", line)
                if not m:
                    continue
                try:
                    d = json.loads(m.group(1))
                except Exception:
                    continue
                for rec in d.get("data") or [] if isinstance(d, dict) else []:
                    url = ((rec.get("file") or {}).get("url")) or ""
                    title = rec.get("title") or ""
                    me = find_month(title)
                    if me and re.search(r"\.(xlsx?|xlsb|zip)$", url, re.I) and re.search(self.cfg.get("include", "monthly"), title, re.I):
                        out[url] = FileRef(url, me, label=title)
        return list(out.values())


@register("choice_api")
class ChoiceApiAdapter(Adapter):
    """Choice MF: the portfolio page POSTs /api/monthly-portfolio-report/portfolio-website-list and builds download
    links as https://doc.choicemf.com/<file_path> (same as the page's own JS). Month: from the file name when it has
    one (must agree with the record's report_date), else the AMC's report_date label."""

    def discover(self) -> list[FileRef]:
        import re
        from datetime import date as _d
        page = "https://choicemf.com/disclosures/monthly-portfolio"
        r = fetch.get("https://choicemf.com/api/monthly-portfolio-report/portfolio-website-list", method="POST", json={},
                      headers={"Referer": page, "Origin": "https://choicemf.com"})
        out = []
        for s in (r.json().get("body") or {}).get("data") or []:
            for rep in s.get("reports") or []:
                fp = (rep.get("file_path") or "").lstrip("/")
                if not re.search(r"\.(xlsx?|xlsb|zip)$", fp, re.I) or re_fortnight(fp):
                    continue
                rd = find_month(rep.get("report_date") or "")
                fm = find_month(fp.rsplit("/", 1)[-1])
                if fm and rd and fm != rd:
                    log.warning("choice: file name month %s disagrees with report_date %s for %s; skipped", fm, rd, fp)
                    continue
                me = fm or rd
                if me:
                    out.append(FileRef("https://doc.choicemf.com/" + fp.replace(" ", "%20"), me,
                                       label=f"{s.get('scheme_name', '')} | {rep.get('report_date', '')}"))
        return out
