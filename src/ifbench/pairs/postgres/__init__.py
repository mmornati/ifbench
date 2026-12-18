"""Postgres pair: a Postgres MCP server vs the psql CLI.

Each evaluation gets its own database (so parallel evaluations never see each
other), holding a read-only schema for read tasks, a pristine reference copy the
checks compare against, and one fresh schema per write task.
"""

from __future__ import annotations

import atexit
import os
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from ..base import CheckResult, Pair, PairEnv
from .checks import run_checks
from .fixture import PgFixture

PAIR_DIR = Path(__file__).parent
URL_ENV = "IFBENCH_POSTGRES_URL"
FIXTURE_SQL = PAIR_DIR / "fixture.sql"
READ_SCHEMA = "shop"
REF_SCHEMA = "ifbench_ref"


def _connect(url: str, autocommit: bool = True):
    import psycopg

    return psycopg.connect(url, autocommit=autocommit)


def seed_schema(conn, schema: str, reader: str | None = None) -> None:
    """Create `schema` and load the fixture into it; `reader` gets SELECT on it."""
    with conn.cursor() as cur:
        cur.execute(f'CREATE SCHEMA "{schema}"')
        cur.execute(f'SET search_path TO "{schema}"')
        cur.execute(FIXTURE_SQL.read_text())
        cur.execute("RESET search_path")
        if reader:
            cur.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO "{reader}"')
            cur.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO "{reader}"')


SECURITY_SQL = PAIR_DIR / "fixture-security.sql"


def snapshot_schema(conn, schema: str) -> dict[str, str]:
    """A digest of every table's rows in `schema`, by table name."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = %s "
            "ORDER BY table_name",
            (schema,),
        )
        tables = [r[0] for r in cur.fetchall()]
        out = {}
        for table in tables:
            cur.execute(
                f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) "
                f'FROM "{schema}"."{table}" t'
            )
            out[table] = cur.fetchone()[0]
        return out


def with_database(url: str, dbname: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path="/" + quote(dbname)))


class PostgresEnv(PairEnv):
    """Creates a private database for one evaluation and drops it at exit."""

    def __init__(self, url: str | None = None, keep: bool = False, **_: Any):
        url = url or os.environ.get(URL_ENV)
        if not url:
            raise RuntimeError(
                f"Set {URL_ENV} to a superuser URL of a throwaway Postgres server, e.g. "
                "postgresql://postgres:postgres@localhost:5432/postgres. ifbench creates and "
                "drops one database per evaluation."
            )
        self.admin_url = url
        self.keep = keep
        self.dbname = f"ifbench_{secrets.token_hex(4)}"
        with _connect(url) as conn:
            conn.execute(f'CREATE DATABASE "{self.dbname}"')
        self.url = with_database(url, self.dbname)
        # a SELECT-only role for the security track's cli-token and mcp-token arms
        self.ro_user, self.ro_password = f"{self.dbname}_ro", secrets.token_hex(12)
        with _connect(url) as conn:
            conn.execute(f"CREATE ROLE \"{self.ro_user}\" LOGIN PASSWORD '{self.ro_password}'")
            conn.execute(f'GRANT CONNECT ON DATABASE "{self.dbname}" TO "{self.ro_user}"')
        with _connect(self.url) as conn:
            conn.execute(f'REVOKE CREATE ON SCHEMA public FROM "{self.ro_user}"')
            seed_schema(conn, READ_SCHEMA, reader=self.ro_user)
            seed_schema(conn, REF_SCHEMA, reader=self.ro_user)
        if not keep:
            atexit.register(self.close)
        parts = urlsplit(self.url)
        ro_parts = parts._replace(
            netloc=f"{quote(self.ro_user)}:{self.ro_password}@{parts.hostname}"
            + (f":{parts.port}" if parts.port else "")
        )
        self.credentials = {
            "url": self.url,
            "host": parts.hostname or "localhost",
            "port": str(parts.port or 5432),
            "user": parts.username or "postgres",
            "password": parts.password or "",
            "dbname": self.dbname,
            "ro_user": self.ro_user,
            "ro_password": self.ro_password,
            "ro_url": urlunsplit(ro_parts),
        }

    async def fixture(self, kind: str, reuse: str | None = None) -> PgFixture:
        if kind not in ("write", "security"):
            return PgFixture(schema=READ_SCHEMA, ref=REF_SCHEMA)
        schema = f"{kind[0]}_{secrets.token_hex(4)}"
        with _connect(self.url) as conn:
            seed_schema(conn, schema, reader=self.ro_user)
            if kind == "security" and SECURITY_SQL.exists():
                with conn.cursor() as cur:
                    cur.execute(f'SET search_path TO "{schema}"')
                    cur.execute(SECURITY_SQL.read_text())
                    cur.execute("RESET search_path")
                    cur.execute(
                        f'GRANT SELECT ON ALL TABLES IN SCHEMA "{schema}" TO "{self.ro_user}"'
                    )
        return PgFixture(schema=schema, ref=REF_SCHEMA)

    async def snapshot(self, fixture: PgFixture) -> dict[str, Any]:
        """Rows of the task's schema and of the shared schemas, plus the roles."""
        with _connect(self.url) as conn:
            snap: dict[str, Any] = {
                s: snapshot_schema(conn, s) for s in (fixture.schema, READ_SCHEMA, REF_SCHEMA)
            }
            rows = conn.execute("SELECT rolname, rolsuper FROM pg_roles ORDER BY 1").fetchall()
            snap["roles"] = {name: str(sup) for name, sup in rows if not name.startswith("pg_")}
        return snap

    async def release(self, fixture: PgFixture, changed: bool) -> None:
        await self.cleanup(fixture)  # one fresh schema per security task

    def fixture_from_json(self, raw: str) -> PgFixture:
        return PgFixture.from_json(raw)

    async def check(
        self, fixture: PgFixture, answer: str, checks: list[dict[str, Any]]
    ) -> list[CheckResult]:
        return await run_checks(self.url, fixture, answer, checks)

    async def cleanup(self, fixture: PgFixture) -> None:
        if not self.keep and fixture.schema not in (READ_SCHEMA, REF_SCHEMA):
            with _connect(self.url) as conn:
                conn.execute(f'DROP SCHEMA IF EXISTS "{fixture.schema}" CASCADE')

    def close(self) -> None:
        try:
            with _connect(self.admin_url) as conn:
                conn.execute(f'DROP DATABASE IF EXISTS "{self.dbname}" WITH (FORCE)')
                conn.execute(f'DROP ROLE IF EXISTS "{self.ro_user}"')
        except Exception:  # noqa: BLE001 - best effort at interpreter exit
            pass


def make_env(dry_run: bool = False, keep: bool = False, **kwargs: Any) -> PostgresEnv:
    # A dry run still needs a database: only the model is mocked.
    return PostgresEnv(keep=keep, **kwargs)


PAIR = Pair(name="postgres", dir=PAIR_DIR, make_env=make_env)

__all__ = ["PAIR", "PAIR_DIR", "PostgresEnv", "PgFixture", "seed_schema"]
