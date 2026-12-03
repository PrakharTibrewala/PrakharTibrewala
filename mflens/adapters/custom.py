"""Adapters that need more than 'collect links from a page'. Each is registered under its own key."""
from __future__ import annotations
from .base import LinkPageAdapter, register  # noqa: F401

import json
from datetime import date
from .base import Adapter, FileRef
from .. import fetch
from ..dates import find_month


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
    items (dot path to list), url_field, title_field, base, size, max_pages, include (regex on title), stop_before (date)."""

    def discover(self):
        import re as _re
        from urllib.parse import urljoin
        cfg, refs = self.cfg, []
        inc = _re.compile(cfg.get("include", "."), _re.I)
        exc = _re.compile(cfg.get("exclude", r"half[\s-]*year|fortnight"), _re.I)
        oldest = min(_window())
        for page in range(1, cfg.get("max_pages", 60) + 1):
            payload = json.loads(json.dumps(cfg["payload"]).replace('"{page}"', str(page)).replace('"{size}"', str(cfg.get("size", 100))))
            r = fetch.get(cfg["endpoint"], method="POST", json=payload, headers=cfg.get("headers", {}))
            r.raise_for_status()
            items = r.json()
            for k in cfg["items"].split("."):
                items = items[k]
            if not items:
                break
            page_months = []
            for it in items:
                title, url = it.get(cfg["title_field"], ""), it.get(cfg["url_field"])
                if not url or not inc.search(title) or exc.search(title):
                    continue
                me = find_month(title) or find_month(url)
                if me:
                    page_months.append(me)
                    refs.append(FileRef(urljoin(cfg["base"], url), me, title))
            if page_months and max(page_months) < oldest:      # results are newest-first: stop once past the window
                break
        return refs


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
         month_from ('title' | 'url' | 'both')."""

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
            for m in rx.finditer(r.text):
                title, url = m.group("title").strip(), urljoin(str(r.url), m.group("url").replace("\\/", "/")).replace(" ", "%20")
                blob = f"{title} {url}"
                if not inc.search(blob) or exc.search(title) or re_fortnight(blob):
                    continue
                src = self.cfg.get("month_from", "both")
                fname = url.split("?")[0].rsplit("/", 1)[-1]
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
