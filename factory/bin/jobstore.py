"""Job state in Postgres: one row per job in `factory_jobs`, the job dict as jsonb.

factory/bin/job is the only writer; factory/bin/dashboard only reads. The
connection string is FACTORY_DATABASE_URL, or libpq's PGHOST, PGPORT, PGUSER,
PGPASSWORD and PGDATABASE when it isn't set. Every failure is a StoreError
with a one-line message that never contains the password.
"""

import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
PG_VARS = ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE")
SCHEMA = """
CREATE TABLE IF NOT EXISTS factory_jobs (
  id text PRIMARY KEY,
  issue integer NOT NULL,
  data jsonb NOT NULL,
  updated_at timestamptz
)
"""
SCHEMA_LOCK = 0x666163746F7279  # "factory": serializes concurrent first runs


class StoreError(Exception):
    pass


_psycopg = None


def psycopg():
    """The psycopg module, also looked up in the repo's .venv."""
    global _psycopg
    if _psycopg is None:
        try:
            import psycopg as module
        except ImportError:
            sys.path += [str(p) for p in sorted(REPO.glob(".venv/lib/python*/site-packages"))]
            try:
                import psycopg as module
            except ImportError:
                raise StoreError(f"psycopg isn't installed for {sys.executable} or in {REPO}/.venv; "
                                 "see INSTALL.md") from None
        _psycopg = module
    return _psycopg


def secrets():
    """Strings that must never appear in an error message."""
    found = [os.environ.get("PGPASSWORD")]
    url = os.environ.get("FACTORY_DATABASE_URL")
    if url:
        found.append(url)
        try:
            found.append(urlsplit(url).password)
        except ValueError:
            pass
        try:
            found.append(psycopg().conninfo.conninfo_to_dict(url).get("password"))
        except Exception:
            pass
    return sorted({s for s in found if s}, key=len, reverse=True)


def one_line(err):
    msg = " ".join(str(err).split()) or type(err).__name__
    for s in secrets():
        msg = msg.replace(s, "***")
    return msg


@contextmanager
def errors():
    """Turn any database error into a StoreError with a safe one-line message."""
    try:
        yield
    except StoreError:
        raise
    except Exception as e:
        if _psycopg is not None and isinstance(e, _psycopg.Error):
            raise StoreError(f"database error: {one_line(e)}") from None
        raise


def connect():
    """A new autocommit connection, with the schema created if it's missing."""
    url = os.environ.get("FACTORY_DATABASE_URL")
    if not url and not any(os.environ.get(v) for v in PG_VARS):
        raise StoreError("no database configured: set FACTORY_DATABASE_URL "
                         "(e.g. postgresql://factory:factory@localhost:5432/factory) "
                         "or the PG* variables; see INSTALL.md")
    pg = psycopg()
    with errors():
        try:
            conn = pg.connect(url or "", autocommit=True)
        except pg.OperationalError as e:
            raise StoreError(f"can't connect to the database: {one_line(e)}") from None
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
            conn.execute(SCHEMA)
    return conn


def lock_key(job_id):
    return int.from_bytes(hashlib.sha256(job_id.encode()).digest()[:8], "big", signed=True)


def all_jobs(conn):
    """Every job, sorted by id, without taking any lock."""
    with errors():
        return [r[0] for r in conn.execute("SELECT data FROM factory_jobs ORDER BY id")]


def get(conn, job_id):
    """One job without taking its lock, or None."""
    with errors():
        row = conn.execute("SELECT data FROM factory_jobs WHERE id = %s", (job_id,)).fetchone()
    return row[0] if row else None


def load(conn, job_id):
    """One job, or None, under its advisory lock. The lock is session-level: it
    is held until `conn` closes, which for factory/bin/job is when it exits."""
    with errors():
        conn.execute("SELECT pg_advisory_lock(%s)", (lock_key(job_id),))
    return get(conn, job_id)


def save(conn, job):
    """Write the whole job dict back to its row."""
    with errors(), conn.transaction():
        cur = conn.execute(
            "UPDATE factory_jobs SET issue = %s, data = %s, updated_at = now() WHERE id = %s",
            (job["issue"], psycopg().types.json.Jsonb(job), job["id"]))
        if cur.rowcount != 1:
            raise StoreError(f"no job {job['id']}")


def insert(conn, job):
    """Add a job. False, and nothing written, when its id already exists."""
    with errors():
        cur = conn.execute(
            "INSERT INTO factory_jobs (id, issue, data, updated_at) VALUES (%s, %s, %s, now()) "
            "ON CONFLICT (id) DO NOTHING",
            (job["id"], job["issue"], psycopg().types.json.Jsonb(job)))
    return cur.rowcount == 1


def delete(conn, job_id):
    with errors():
        conn.execute("DELETE FROM factory_jobs WHERE id = %s", (job_id,))
