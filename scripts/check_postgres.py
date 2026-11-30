"""Verify the local PostgreSQL connection without printing credentials."""
import os
from dotenv import load_dotenv

load_dotenv()
url = os.getenv("DATABASE_URL", "").strip()
if not url:
    raise SystemExit("DATABASE_URL is missing from .env")
if ".railway.internal" in url:
    raise SystemExit("Use Railway public DATABASE_URL or an active Railway tunnel for local access")
try:
    import psycopg
except ImportError as exc:
    raise SystemExit("Install dependencies first: pip install -r requirements.txt") from exc
try:
    with psycopg.connect(url, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute("select current_database(), current_user")
            database, user = cur.fetchone()
    print(f"POSTGRES_CONNECTED database={database} user={user}")
except Exception as exc:
    raise SystemExit(f"POSTGRES_CONNECTION_FAILED: {type(exc).__name__}: {exc}") from exc


