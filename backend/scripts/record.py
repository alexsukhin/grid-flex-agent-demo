"""Refresh backend/data/recorded.csv.  Usage: python scripts/record.py 2026-12-01 2026-12-14"""

import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gridflex.data import build_days, fetch_rows, save_rows  # noqa: E402

start, end = (date.fromisoformat(a) for a in sys.argv[1:3])
with httpx.Client(timeout=40) as client:
    rows = fetch_rows(start, end, client)
save_rows(rows)
print(f"{len(rows)} slots, {len(build_days(rows))} complete days")
