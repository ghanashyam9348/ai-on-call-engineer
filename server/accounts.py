"""Tables and database accounts: python -m server.accounts

Run it with the owner's account. The web app and the executor each get an account that can do only
what they need, so neither can switch off the append-only rules.
Reads OWNER_DATABASE_URL, LIBRARY_DATABASE_URL (loaded before), WEB_DB_PASSWORD and
EXECUTOR_DB_PASSWORD.
"""

import os

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row

from server.store import create_database

WEB, EXECUTOR = "oncall_web", "oncall_executor"
# The web app may not say which pull request was opened; the executor may say nothing else.
GRANTS = f"""
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {WEB}, {EXECUTOR};
GRANT USAGE ON SCHEMA public TO {WEB}, {EXECUTOR};
GRANT SELECT ON users TO {WEB};
GRANT SELECT, INSERT, DELETE ON sessions TO {WEB};
GRANT SELECT, INSERT ON failed_logins, events, decisions TO {WEB};
GRANT SELECT, INSERT ON incidents TO {WEB};
GRANT UPDATE (status, report, evidence, usage, change, note) ON incidents TO {WEB};
GRANT SELECT, INSERT, UPDATE ON checkpoints, checkpoint_blobs, checkpoint_writes TO {WEB};
GRANT SELECT (id, change, pull_request_url), UPDATE (pull_request_url) ON incidents TO {EXECUTOR};
GRANT SELECT (incident_id, approval_id, approved, digest) ON decisions TO {EXECUTOR};
"""


def create_tables(url: str):
    create_database(url)
    # prepare_threshold and dict_row are what LangGraph's checkpointer needs.
    options = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    with psycopg.connect(url, **options) as conn:
        PostgresSaver(conn).setup()


def create_accounts(url: str, passwords: dict[str, str], library_url: str = ""):
    """Safe to repeat; it also changes the passwords."""
    create_tables(url)
    with psycopg.connect(url) as conn:
        for name, password in passwords.items():
            known = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone()
            statement = "ALTER ROLE {} " if known else "CREATE ROLE {} "
            conn.execute(
                sql.SQL(statement + "LOGIN PASSWORD {}").format(
                    sql.Identifier(name), sql.Literal(password)
                )
            )
        conn.execute(GRANTS)
    if library_url:
        with psycopg.connect(library_url) as conn:
            conn.execute(f"GRANT SELECT ON passages TO {WEB}")


def main():
    names = ("OWNER_DATABASE_URL", "WEB_DB_PASSWORD", "EXECUTOR_DB_PASSWORD")
    url, web, executor = (os.environ.get(n, "") for n in names)
    if not url or min(len(web), len(executor)) < 24:
        raise SystemExit(f"Set {', '.join(names)}; passwords need at least 24 characters")
    library = os.environ.get("LIBRARY_DATABASE_URL", "")
    create_accounts(url, {WEB: web, EXECUTOR: executor}, library)
    print("Tables and accounts are ready.")


if __name__ == "__main__":
    main()
