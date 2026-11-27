import json, re, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from mflens import browser
JUNK = r"google|facebook|clarity|notifyvisitors|clevertap|netcore|bing|linkedin|hotjar|analytics|mpulse|trackjs|ipify|ipinfo|jsonip|youtube|gstatic|doubleclick|cloudflareinsights|jsdelivr|cdnjs|bootstrapcdn|jquery|unpkg|devnagri|anuvadak|haptik|perfdrive|tifinwealth|creativecdn|evgnet|dropbox|licdn|w\.org|go-mpulse|devrev|translate|hubspot|webengage|moengage|smartech|wzrk|branch\.io|fonts|recaptcha|twitter|x\.com|instagram|zoho|freshchat|tawk|sentry|newrelic|nr-data|segment|mixpanel|amplitude|yandex|taboola|outbrain|criteo|adnxs|adsrvr|quantserve|scorecardresearch|onesignal|pushcrew|izooto|cdn\.ampproject|vimeo|gtag"
def one(u):
    bad = {}
    try:
        with browser.page() as pg:
            pg.on("requestfailed", lambda r: bad.setdefault(re.sub(r"^https?://([^/]+).*", r"\1", r.url), r.failure))
            pg.goto(u, wait_until="domcontentloaded", timeout=45000); pg.wait_for_timeout(9000)
    except Exception as e:
        bad["__error__"] = repr(e)[:100]
    return u, {h: f for h, f in bad.items() if not re.search(JUNK, h)}
if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(one, u) for u in sys.argv[1:]]):
            u, b = f.result(); print(u[:70], json.dumps(b)[:400], flush=True)
