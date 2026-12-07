"""Load KERNEL schema + seed data into your Neon database.

Usage (from the project root, with the backend virtualenv active):
    python database/load_to_neon.py
It reads DATABASE_URL from backend/.env (or the environment) and runs, in order:
    01_schema.sql  02_seed_master.sql  03_seed_shopfloor.sql  04_seed_sample.sql
Safe to re-run: 01_schema.sql drops and recreates the `kernel` schema.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend" / ".env")
except Exception:
    pass

FILES = ["01_schema.sql", "02_seed_master.sql", "03_seed_shopfloor.sql", "04_seed_sample.sql"]


def main() -> None:
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL not set. Copy backend/.env.example to backend/.env and paste your Neon connection string.")
    import psycopg
    with psycopg.connect(url, autocommit=True) as conn:
        for f in FILES:
            t0 = time.time()
            sql = (HERE / f).read_text(encoding="utf-8")
            with conn.cursor() as cur:
                cur.execute(sql)
            print(f"✓ {f:24s} {time.time() - t0:5.1f}s")
        with conn.cursor() as cur:
            cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname = 'kernel' ORDER BY relname")
            rows = cur.fetchall()
            cur.execute("SELECT count(*) FROM kernel.loss_events")
            n = cur.fetchone()[0]
    print(f"\nLoaded. kernel.loss_events = {n} rows (expected 6989).")
    for r in rows:
        print(f"  {r[0]:22s} ~{r[1]}")


if __name__ == "__main__":
    main()
