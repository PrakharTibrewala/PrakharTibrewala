from .base import REGISTRY, Adapter, FileRef, LinkPageAdapter, register   # noqa: F401
from . import custom   # noqa: F401  (registers custom adapters)
from .config import ADAPTER_CONFIG


def load_configs() -> dict:
    return ADAPTER_CONFIG


def sync_registry(conn):
    """Mirror adapters/config.py into the amc_adapter table (config is versioned in git; table is for ops/UI)."""
    import json
    for code, cfg in ADAPTER_CONFIG.items():
        row = conn.execute("SELECT amc_id FROM amc WHERE short_code=%s", (code,)).fetchone()
        if not row:
            continue
        conn.execute("""INSERT INTO amc_adapter(amc_id, adapter_key, discovery_url, enabled, config, status_note)
                        VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (amc_id) DO UPDATE SET adapter_key=EXCLUDED.adapter_key, discovery_url=EXCLUDED.discovery_url,
                          enabled=EXCLUDED.enabled, config=EXCLUDED.config, status_note=EXCLUDED.status_note""",
                     (row["amc_id"], cfg["adapter"], (cfg.get("pages") or [None])[0], cfg.get("enabled", True),
                      json.dumps(cfg), cfg.get("note")))
