"""Security master from NSE EQUITY_L (authoritative for NSE symbol/series/face value/listing date)."""
from __future__ import annotations
import pandas as pd
from . import fetch, rawstore

EQUITY_L = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"


def ingest_nse_equity_list(conn) -> int:
    raw = fetch.download(conn, EQUITY_L, kind="nse_equity_list")
    df = pd.read_csv(rawstore.path_of(raw), dtype=str)
    df.columns = [c.strip() for c in df.columns]
    n = 0
    for r in df.itertuples(index=False):
        isin = str(r[6]).strip()
        conn.execute("""INSERT INTO security_master(isin, company_name, nse_symbol, nse_series, face_value, listing_date, source, updated_at)
                        VALUES (%s,%s,%s,%s,%s,%s,'nse_equity_l', now())
                        ON CONFLICT (isin) DO UPDATE SET nse_symbol=EXCLUDED.nse_symbol, nse_series=EXCLUDED.nse_series,
                          face_value=EXCLUDED.face_value, listing_date=EXCLUDED.listing_date,
                          company_name=EXCLUDED.company_name, updated_at=now()""",
                     (isin, r[1].strip(), r[0].strip(), r[2].strip(), pd.to_numeric(r[7], errors="coerce"),
                      pd.to_datetime(r[3].strip(), format="%d-%b-%Y", errors="coerce").date()))
        n += 1
    return n
