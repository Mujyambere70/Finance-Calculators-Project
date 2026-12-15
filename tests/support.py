"""Shared test helpers.

The tests run on SQLite by default. To run the same tests on PostgreSQL:
    TEST_DATABASE_URL=postgresql://user@host:5432/dbname python -m unittest discover tests
(the database is emptied before every test - use a database only for tests!)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.pop("DATABASE_URL", None)
os.environ["CALCWISE_WORKER"] = "0"
os.environ["CALCWISE_OFFLINE"] = "1"         # version 1.6: MarketPulse never goes online in tests            # version 1.4: no background thread in tests (they call jobs directly)

PG_URL = os.environ.get("TEST_DATABASE_URL", "")


def target(path):
    """Where a test database lives: the SQLite file `path`, or an emptied PostgreSQL database."""
    if not PG_URL:
        return path
    import psycopg
    with psycopg.connect(PG_URL, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    return PG_URL


FAKE_RATES = {"result": "success", "base_code": "USD", "time_last_update_unix": 1763683200,
              "rates": {"USD": 1, "EUR": 0.9, "RWF": 1400.0, "KES": 130.0, "RUB": 80.0, "UGX": 3600.0}}


def fake_fetch(url, timeout=10):
    """Rates for tests only - never shown to people (screenshots use real, cited rates)."""
    if "er-api" in url:
        return FAKE_RATES
    raise OSError("offline in tests")
