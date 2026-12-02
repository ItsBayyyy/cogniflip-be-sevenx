"""Create the Cogniflip tables if they do not exist yet.

Runs schema.sql (idempotent, never drops data) against DATABASE_URL, then checks
that every table the API uses is present. Railway runs it as the pre-deploy
command, so a fresh Postgres service is ready before the API starts.

Usage:
    python scripts/init_db.py                 # uses $DATABASE_URL
    python scripts/init_db.py <database-url>  # e.g. Railway's DATABASE_PUBLIC_URL
"""
import asyncio
import os
import sys
from pathlib import Path

import asyncpg

SCHEMA = Path(__file__).resolve().parent.parent / "schema.sql"
REQUIRED_TABLES = {"users", "sessions", "transcripts", "otps"}


async def init_db(url: str) -> None:
    conn = await asyncpg.connect(url)
    try:
        async with conn.transaction():
            await conn.execute(SCHEMA.read_text(encoding="utf-8"))
        rows = await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
        missing = REQUIRED_TABLES - {r["table_name"] for r in rows}
        if missing:
            raise RuntimeError(f"Tables still missing after init: {sorted(missing)}")
        print(f"Database ready: {', '.join(sorted(REQUIRED_TABLES))}")
    finally:
        await conn.close()


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL is not set (pass it as an argument or environment variable).", file=sys.stderr)
        return 1
    asyncio.run(init_db(url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
