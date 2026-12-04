"""Polite HTTP: per-host rate limit, retries with backoff, robots.txt respect, raw-file capture."""
from __future__ import annotations
import time, logging, urllib.robotparser
from urllib.parse import urlparse
import httpx
from . import config, rawstore

log = logging.getLogger(__name__)
_last_hit: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_client: httpx.Client | None = None


class Blocked(Exception):
    """Source refused us (robots.txt, WAF/bot wall, 401/403)."""


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(headers={"User-Agent": config.USER_AGENT, "Accept": "*/*"},
                               follow_redirects=True, timeout=httpx.Timeout(120, connect=30))
    return _client


# Recorded, per-path exceptions to robots.txt, each approved by the Head of Research (see DECISIONS.md). Registered by the
# runner from an adapter's `robots_exception` config; a URL is exempt only if it starts with one of these prefixes.
ROBOTS_EXCEPTIONS: dict[str, str] = {}      # url prefix -> decision reference


def allow_robots_exception(prefix: str, decision: str):
    ROBOTS_EXCEPTIONS[prefix] = decision


def _robots_ok(url: str) -> bool:
    for prefix, decision in ROBOTS_EXCEPTIONS.items():
        if url.startswith(prefix):
            log.info("robots.txt exception (%s): %s", decision, url)
            return True
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = client().get(base + "/robots.txt", timeout=20)
            if r.status_code == 200 and "text" in r.headers.get("content-type", "text"):
                rp.parse(r.text.splitlines())
                _robots[base] = rp
            else:
                _robots[base] = None
        except httpx.HTTPError:
            _robots[base] = None
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(config.USER_AGENT, url)


def _throttle(host: str):
    wait = config.MIN_DELAY_S - (time.monotonic() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.monotonic()


def get(url: str, *, retries: int = 3, method: str = "GET", **kw) -> httpx.Response:
    if not _robots_ok(url):
        raise Blocked(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    for attempt in range(retries + 1):
        _throttle(host)
        try:
            r = client().request(method, url, **kw)
        except httpx.TransportError as e:
            if attempt == retries:
                raise
            time.sleep(2 ** attempt * 2)
            continue
        if r.status_code in (401, 403) or "errors.edgesuite.net" in r.text[:2000]:
            raise Blocked(f"{r.status_code} from {host}")
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            time.sleep(2 ** attempt * 3)
            continue
        return r
    return r


def download(conn, url: str, *, kind: str, amc_id=None, period_hint=None, original_name=None) -> dict:
    """Download a URL into the immutable raw store. Returns the raw_file row."""
    r = get(url)
    r.raise_for_status()
    name = original_name or urlparse(url).path.rsplit("/", 1)[-1] or "download"
    return rawstore.store_bytes(conn, r.content, kind=kind, original_name=name, source_url=url, amc_id=amc_id,
                                period_hint=period_hint, content_type=r.headers.get("content-type"))
