"""SQLite for development, PostgreSQL for a shared service."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

BASE = Path(__file__).resolve().parents[1]
SCHEMA = """
CREATE TABLE IF NOT EXISTS people(
 email TEXT PRIMARY KEY, name TEXT NOT NULL, password TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('Resident','Reviewer')), contact TEXT);
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY, email TEXT REFERENCES people, expires BIGINT, portal TEXT);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS cases(
 id TEXT PRIMARY KEY, owner TEXT REFERENCES people, category TEXT NOT NULL,
 title TEXT NOT NULL, address TEXT NOT NULL, description TEXT NOT NULL,
 status TEXT CHECK(status IN ('Submitted','In review','Approved','Rejected')),
 created TEXT, updated TEXT, filename TEXT, excerpt TEXT, document BLOB,
 fingerprint TEXT, UNIQUE(owner,fingerprint));
CREATE INDEX IF NOT EXISTS owner_cases ON cases(owner,created);
CREATE INDEX IF NOT EXISTS recent_cases ON cases(created);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, case_id TEXT REFERENCES cases, actor TEXT REFERENCES people,
 status TEXT, note TEXT, stamp TEXT, seen INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS events_case ON events(case_id);
CREATE TABLE IF NOT EXISTS attempts(ip TEXT, stamp BIGINT);
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, case_id TEXT REFERENCES cases, kind TEXT, state TEXT,
 available BIGINT, attempts INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS pending_jobs ON jobs(state,available);
CREATE TABLE IF NOT EXISTS challenges(
 state TEXT PRIMARY KEY, verifier TEXT, nonce TEXT, expires BIGINT, portal TEXT);
"""
CONFLICT = (sqlite3.IntegrityError, psycopg.errors.UniqueViolation)


def azure():
    return os.getenv("GOV_MODE") == "azure"


def managed():
    mode = os.getenv("GOV_MODE", "local")
    if mode not in {"local", "managed", "azure"}:
        raise ValueError("GOV_MODE must be local, azure or managed")
    return mode in {"managed", "azure"}


class Postgres:
    def __init__(self, con):
        self.con = con

    def execute(self, sql, args=()):
        return self.con.execute(sql.replace("?", "%s"), args)


@contextmanager
def database():
    if managed() or os.getenv("GOV_DSN"):
        options = (
            dict(sslmode="verify-full", sslrootcert=os.environ["GOV_CA"])
            if managed()
            else {}
        )
        with psycopg.connect(
            os.environ["GOV_DSN"], row_factory=dict_row, connect_timeout=5, **options
        ) as con:
            yield Postgres(con)
    else:
        path = Path(os.getenv("GOV_DB", str(BASE / "data" / "permits.sqlite")))
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        con = sqlite3.connect(path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            with con:
                yield con
        finally:
            con.close()


def initialize():
    with database() as db:
        if isinstance(db, Postgres):
            db.execute("SELECT pg_advisory_xact_lock(731204)")
            for stmt in (
                SCHEMA.replace("BLOB", "BYTEA")
                .replace("id INTEGER PRIMARY KEY", "id BIGSERIAL PRIMARY KEY")
                .split(";")
            ):
                if stmt.strip():
                    db.execute(stmt)
        else:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)


if __name__ == "__main__":
    initialize()
