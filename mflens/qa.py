"""QA queue: every failed check lands here with a reason. Nothing is silently dropped."""
from __future__ import annotations
import json


def raise_issue(conn, check_name: str, severity: str, *, amc_id=None, scheme_id=None, as_of_date=None,
                raw_file_id=None, snapshot_id=None, details: dict | None = None, dedupe: str | None = None):
    conn.execute(
        """INSERT INTO qa_issue(check_name, severity, amc_id, scheme_id, as_of_date, raw_file_id, snapshot_id, details, dedupe_key)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (dedupe_key) DO UPDATE SET details=EXCLUDED.details, snapshot_id=EXCLUDED.snapshot_id""",
        (check_name, severity, amc_id, scheme_id, as_of_date, raw_file_id, snapshot_id,
         json.dumps(details or {}, default=str), dedupe))
