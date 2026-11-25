"""Runtime configuration from environment variables (no config files needed).

MFLENS_DATABASE_URL  Postgres URL (default: local mflens/mflens).
MFLENS_RAW_DIR       Immutable raw-file archive. Default: ~/Desktop/mflens_raw if a Desktop folder exists,
                     else ./data/raw_store (DECISIONS D-7: Desktop for now).
MFLENS_USER_AGENT    UA sent to sources.
MFLENS_MIN_DELAY_S   Minimum delay between requests to the same host (politeness).
"""
from __future__ import annotations
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def database_url() -> str:
    return os.environ.get("MFLENS_DATABASE_URL", "postgresql://mflens:mflens@localhost:5432/mflens")


def raw_dir() -> Path:
    env = os.environ.get("MFLENS_RAW_DIR")
    if env:
        p = Path(env).expanduser()
    else:
        desktop = Path.home() / "Desktop"
        p = desktop / "mflens_raw" if desktop.is_dir() else REPO_ROOT / "data" / "raw_store"
    p.mkdir(parents=True, exist_ok=True)
    return p


USER_AGENT = os.environ.get(
    "MFLENS_USER_AGENT",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
)
MIN_DELAY_S = float(os.environ.get("MFLENS_MIN_DELAY_S", "1.5"))
CHROMIUM_PATH = os.environ.get("MFLENS_CHROMIUM", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")
