"""Incidents, decisions, sign-in and the audit log in Postgres."""

import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from agent.schema import Alert
from server.changes import Change

DEFAULT_URL = "postgresql://postgres@127.0.0.1:5433/oncall"

BUSY = ("investigating", "opening")  # the statuses in which the server is working

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    name text PRIMARY KEY,
    password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash text PRIMARY KEY,
    user_name text NOT NULL REFERENCES users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS failed_logins (
    user_name text NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS incidents (
    id text PRIMARY KEY,
    alert jsonb NOT NULL,
    status text NOT NULL,
    created_by text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    report jsonb,
    evidence jsonb,
    usage jsonb,
    change jsonb,
    note text,
    pull_request_url text,
    recording text
);
ALTER TABLE incidents ADD COLUMN IF NOT EXISTS recording text;
CREATE TABLE IF NOT EXISTS decisions (
    incident_id text PRIMARY KEY REFERENCES incidents,  -- one decision per incident, ever
    approval_id uuid NOT NULL UNIQUE,
    approved boolean NOT NULL,
    digest text NOT NULL,
    user_name text NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    incident_id text NOT NULL REFERENCES incidents,
    at timestamptz NOT NULL DEFAULT now(),
    kind text NOT NULL,
    data jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS events_of_incident ON events (incident_id, id);
CREATE OR REPLACE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS
    $$ BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE OR REPLACE TRIGGER events_append_only BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE OR REPLACE TRIGGER decisions_append_only BEFORE UPDATE OR DELETE ON decisions
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
"""


class Conflict(Exception):
    """The request does not fit the state of the incident. The message is shown to people."""


def ensure_database(url: str):
    name = conninfo_to_dict(url)["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def create_database(url: str):
    """Create the database if it is missing, then its tables."""
    ensure_database(url)
    with psycopg.connect(url) as conn:
        conn.execute(SCHEMA)


@asynccontextmanager
async def open_pool(url: str):
    # autocommit and dict_row are what LangGraph's checkpointer needs.
    options = {"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0}
    # Checked before use, because a database that slept has dropped its connections.
    check = AsyncConnectionPool.check_connection
    async with AsyncConnectionPool(
        url, min_size=1, max_size=10, kwargs=options, check=check
    ) as pool:
        yield pool


class LimitReached(Exception):
    """The message is shown to people."""


class Store:
    def __init__(self, pool: AsyncConnectionPool, daily_limit: int = 50):
        self.pool = pool
        self.daily_limit = daily_limit  # investigations in 24 hours, each about 2 cents

    async def _one(self, query: str, *values) -> dict | None:
        async with self.pool.connection() as conn:
            return await (await conn.execute(query, values)).fetchone()

    async def _all(self, query: str, *values) -> list[dict]:
        async with self.pool.connection() as conn:
            return await (await conn.execute(query, values)).fetchall()

    async def create(self, alert: Alert, user: str, recording: str | None = None) -> bool:
        """False if this incident exists already. Raises LimitReached for a new one."""
        async with self.pool.connection() as conn, conn.transaction():
            query = "SELECT 1 FROM incidents WHERE id = %s"
            if await (await conn.execute(query, (alert.alert_id,))).fetchone():
                return False
            await self._check_limit(conn)
            created = await conn.execute(
                "INSERT INTO incidents (id, alert, status, created_by, recording) "
                "VALUES (%s, %s, 'investigating', %s, %s) ON CONFLICT DO NOTHING",
                (alert.alert_id, Jsonb(alert.model_dump(mode="json")), user, recording),
            )
            if created.rowcount:
                await _log(conn, alert.alert_id, "started", {"by": user})
            return bool(created.rowcount)

    async def count_attempt(self, incident_id: str):
        """Call before every investigation, also a repeated one. Raises LimitReached."""
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(1)")  # count one at a time
            await self._check_limit(conn)
            await _log(conn, incident_id, "attempt", {})

    async def _check_limit(self, conn):
        found = await conn.execute(
            "SELECT count(*) AS n FROM events "
            "WHERE kind = 'attempt' AND at > now() - interval '24 hours'"
        )
        if (await found.fetchone())["n"] >= self.daily_limit:
            raise LimitReached(
                f"The limit of {self.daily_limit} investigations in 24 hours is reached. "
                "Raise MAX_INVESTIGATIONS_PER_DAY or try later."
            )

    async def incidents(self) -> list[dict]:
        return await self._all(
            "SELECT id, alert, status, created_at, recording, report->>'component' AS component, "
            "report->>'fault_type' AS fault_type FROM incidents "
            "ORDER BY created_at DESC LIMIT 50"
        )

    async def incident(self, incident_id: str) -> dict | None:
        return await self._one("SELECT * FROM incidents WHERE id = %s", incident_id)

    async def is_busy(self, incident_id: str) -> bool:
        """Whether more events will come without a person doing something."""
        incident = await self._one("SELECT status FROM incidents WHERE id = %s", incident_id)
        return incident["status"] in BUSY

    async def decision(self, incident_id: str) -> dict | None:
        return await self._one("SELECT * FROM decisions WHERE incident_id = %s", incident_id)

    async def unfinished(self) -> list[str]:
        rows = await self._all(
            "SELECT id FROM incidents WHERE status = ANY(%s) ORDER BY id", list(BUSY)
        )
        return [r["id"] for r in rows]

    async def log(self, incident_id: str, kind: str, data: dict):
        async with self.pool.connection() as conn:
            await _log(conn, incident_id, kind, data)

    async def events(self, incident_id: str, after: int) -> list[dict]:
        return await self._all(
            "SELECT id, at, kind, data FROM events WHERE incident_id = %s AND id > %s ORDER BY id",
            incident_id,
            after,
        )

    async def save_report(self, incident_id: str, report: dict, evidence: dict, usage: dict):
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute(
                "UPDATE incidents SET report = %s, evidence = %s, usage = %s WHERE id = %s",
                (Jsonb(report), Jsonb(evidence), Jsonb(usage), incident_id),
            )
            await _log(conn, incident_id, "report", {})

    async def set_status(
        self, incident_id: str, status: str, note: str | None = None, change: Change | None = None
    ):
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute(
                "UPDATE incidents SET status = %s, note = %s, change = COALESCE(%s, change) "
                "WHERE id = %s",
                (status, note, Jsonb(change.model_dump()) if change else None, incident_id),
            )
            data = {"status": status, "note": note}
            if change:
                data["digest"] = change.digest
            await _log(conn, incident_id, "status", data)

    async def decide(self, incident_id: str, approved: bool, digest: str, user: str) -> bool:
        """Record the one decision on an incident. False if the same decision was made before."""
        async with self.pool.connection() as conn, conn.transaction():
            query = "SELECT status, change FROM incidents WHERE id = %s FOR UPDATE"
            incident = await (await conn.execute(query, (incident_id,))).fetchone()
            query = "SELECT approved, digest FROM decisions WHERE incident_id = %s"
            earlier = await (await conn.execute(query, (incident_id,))).fetchone()
            if earlier:
                if (earlier["approved"], earlier["digest"]) == (approved, digest):
                    return False
                raise Conflict("Someone has already decided on this change.")
            if incident is None or incident["status"] != "awaiting_approval":
                raise Conflict("No change is waiting for approval.")
            if Change(**incident["change"]).digest != digest:
                raise Conflict("The change is not the one you were shown. Reload the page.")
            await conn.execute(
                "INSERT INTO decisions (incident_id, approval_id, approved, digest, user_name) "
                "VALUES (%s, %s, %s, %s, %s)",
                (incident_id, uuid.uuid4(), approved, digest, user),
            )
            status = "opening" if approved else "rejected"
            await conn.execute(
                "UPDATE incidents SET status = %s WHERE id = %s", (status, incident_id)
            )
            data = {"by": user, "approved": approved, "digest": digest}
            await _log(conn, incident_id, "decision", data)
            return True

    async def retry(self, incident_id: str, user: str) -> bool:
        """Continue a failed incident where it stopped. False if it has not failed."""
        async with self.pool.connection() as conn, conn.transaction():
            updated = await conn.execute(
                "UPDATE incidents SET note = NULL, status = CASE WHEN EXISTS "
                "(SELECT 1 FROM decisions WHERE incident_id = incidents.id AND approved) "
                "THEN 'opening' ELSE 'investigating' END WHERE id = %s AND status = 'failed'",
                (incident_id,),
            )
            if updated.rowcount:
                await _log(conn, incident_id, "retry", {"by": user})
            return bool(updated.rowcount)

    # --- sign-in ---

    async def password_hash(self, user: str) -> str | None:
        row = await self._one("SELECT password_hash FROM users WHERE name = %s", user)
        return row and row["password_hash"]

    async def recent_failures(self, user: str) -> int:
        row = await self._one(
            "SELECT count(*) AS n FROM failed_logins "
            "WHERE user_name = %s AND at > now() - interval '15 minutes'",
            user,
        )
        return row["n"]

    async def add_failure(self, user: str):
        async with self.pool.connection() as conn:
            await conn.execute("INSERT INTO failed_logins (user_name) VALUES (%s)", (user,))

    async def add_session(self, token_hash: str, user: str, expires_at: datetime):
        async with self.pool.connection() as conn:
            await conn.execute("DELETE FROM sessions WHERE expires_at < now()")
            await conn.execute(
                "INSERT INTO sessions VALUES (%s, %s, %s)", (token_hash, user, expires_at)
            )

    async def session_user(self, token_hash: str) -> str | None:
        row = await self._one(
            "SELECT user_name FROM sessions WHERE token_hash = %s AND expires_at > now()",
            token_hash,
        )
        return row and row["user_name"]

    async def end_session(self, token_hash: str):
        async with self.pool.connection() as conn:
            await conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


async def _log(conn, incident_id: str, kind: str, data: dict):
    await conn.execute(
        "INSERT INTO events (incident_id, kind, data) VALUES (%s, %s, %s)",
        (incident_id, kind, Jsonb(data)),
    )
