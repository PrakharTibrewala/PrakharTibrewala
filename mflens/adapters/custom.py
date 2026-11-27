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
