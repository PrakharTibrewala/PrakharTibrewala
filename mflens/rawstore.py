"""Immutable, content-addressed raw-file archive + raw_file registry.

Files are written once to {raw_dir}/{kind}/{sha[:2]}/{sha}__{safe_name} and made read-only.
Every parsed number must point back to a raw_file row.
"""
from __future__ import annotations
import hashlib, os, re, stat, zipfile, io
from datetime import date
from pathlib import Path
from . import config


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[-120:] or "file"


def store_bytes(conn, data: bytes, *, kind: str, original_name: str, source_url: str | None,
                amc_id: int | None = None, period_hint: date | None = None, content_type: str | None = None,
                parent_raw_file_id: int | None = None, member_name: str | None = None) -> dict:
    sha = hashlib.sha256(data).hexdigest()
    existing = conn.execute(
        "SELECT * FROM raw_file WHERE sha256=%s AND source_url IS NOT DISTINCT FROM %s AND member_name IS NOT DISTINCT FROM %s",
        (sha, source_url, member_name)).fetchone()
    if existing:
        return existing
    rel = Path(kind) / sha[:2] / f"{sha}__{_safe(original_name)}"
    full = config.raw_dir() / rel
    if not full.exists():
        full.parent.mkdir(parents=True, exist_ok=True)
        tmp = full.with_suffix(full.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, full)
        os.chmod(full, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return conn.execute(
        """INSERT INTO raw_file(sha256, source_url, parent_raw_file_id, member_name, original_name, stored_path,
                                bytes, content_type, kind, amc_id, period_hint)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (sha, source_url, parent_raw_file_id, member_name, original_name, str(rel), len(data), content_type,
         kind, amc_id, period_hint)).fetchone()


def path_of(raw: dict) -> Path:
    return config.raw_dir() / raw["stored_path"]


def explode_zip(conn, raw: dict) -> list[dict]:
    """Register each member of a ZIP as its own raw_file (child of the archive)."""
    out = []
    with zipfile.ZipFile(path_of(raw)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            data = z.read(info)
            name = info.filename.encode("cp437").decode("utf-8", "replace") if info.flag_bits & 0x800 == 0 else info.filename
            out.append(store_bytes(conn, data, kind=raw["kind"], original_name=Path(name).name, source_url=None,
                                   amc_id=raw["amc_id"], period_hint=raw["period_hint"],
                                   parent_raw_file_id=raw["raw_file_id"], member_name=name))
    return out


def sniff(data_or_path) -> str:
    """Return 'xlsx' | 'xls' | 'zip' | 'pdf' | 'xlsb' | 'html' | 'unknown' by magic bytes (never by extension)."""
    head = Path(data_or_path).read_bytes()[:4096] if isinstance(data_or_path, (str, Path)) else data_or_path[:4096]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        return "xls"
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(io.BytesIO(Path(data_or_path).read_bytes() if isinstance(data_or_path, (str, Path)) else data_or_path)).namelist()
        except zipfile.BadZipFile:
            return "unknown"
        if "xl/workbook.xml" in names:
            return "xlsx"
        if "xl/workbook.bin" in names:
            return "xlsb"
        return "zip"
    low = head.lower()
    if b"<html" in low or b"<!doctype html" in low:
        return "html"
    return "unknown"
