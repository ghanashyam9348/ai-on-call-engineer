"""Prepare the cloud databases from this PC: python -m cloud.setup staging|production

Creates the tables, the limited accounts and the runbook library in a Neon project, and writes the
values for Render to var/cloud/, which Git ignores. Safe to repeat; run it again when tables or
runbooks change. The owner's account never leaves this PC.

Reads var/cloud/input.env: STAGING_DATABASE_URL and PRODUCTION_DATABASE_URL, as Neon shows them.
"""

import argparse
import getpass
import json
import secrets
from pathlib import Path

import psycopg
from dotenv import dotenv_values, load_dotenv
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from mcp_servers.library import Library, OpenAIModels, read_passages
from server.accounts import EXECUTOR, WEB, create_accounts
from server.store import ensure_database
from server.users import save_user

FOLDER = Path("var/cloud")
TESTER = "smoke-test"


def direct(url: str, database: str, **changes: str) -> str:
    """Neon's pooled address (-pooler) cannot be used for everything the app does."""
    host = conninfo_to_dict(url)["host"].replace("-pooler.", ".")
    return make_conninfo(url, dbname=database, host=host, **changes)


def as_url(conninfo: str) -> str:
    c = conninfo_to_dict(conninfo)
    options = "&".join(f"{k}={c[k]}" for k in ("sslmode", "channel_binding") if k in c)
    port = f":{c['port']}" if "port" in c else ""
    where = f"{c['host']}{port}/{c['dbname']}"
    return f"postgresql://{c['user']}:{c['password']}@{where}" + (f"?{options}" if options else "")


def passwords(name: str) -> dict[str, str]:
    """Made once, so running the setup again does not lock out the running services."""
    path = FOLDER / f"{name}-passwords.json"
    if not path.exists():
        path.write_text(json.dumps({n: secrets.token_hex(24) for n in (WEB, EXECUTOR, TESTER)}))
    return json.loads(path.read_text())


def prepare(name: str, owner_url: str, embed) -> dict[str, dict[str, str]]:
    """Returns the values that each service on Render needs."""
    secret = passwords(name)
    oncall, library = direct(owner_url, "oncall"), direct(owner_url, "library")
    ensure_database(library)
    written, removed = Library(library, embed).ingest(read_passages(Path("knowledge")))
    print(f"Library: {written} passages written, {removed} removed")
    create_accounts(oncall, {n: secret[n] for n in (WEB, EXECUTOR)}, library)

    def url(database: str, account: str) -> str:
        return as_url(direct(owner_url, database, user=account, password=secret[account]))

    for database, account in (("oncall", WEB), ("library", WEB), ("oncall", EXECUTOR)):
        psycopg.connect(url(database, account), connect_timeout=20).close()
    values = {
        "web": {
            "ONCALL_DATABASE_URL": url("oncall", WEB),
            "KNOWLEDGE_DATABASE_URL": url("library", WEB),
        }
    }
    if name == "staging":
        save_user(oncall, TESTER, secret[TESTER])
    else:
        values["executor"] = {"ONCALL_DATABASE_URL": url("oncall", EXECUTOR)}
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("name", choices=("staging", "production"))
    parser.add_argument("--add-user", metavar="NAME", help="only add a person who may sign in")
    args = parser.parse_args()
    load_dotenv()
    owner_url = dotenv_values(FOLDER / "input.env").get(f"{args.name.upper()}_DATABASE_URL")
    if not owner_url:
        raise SystemExit(f"Set {args.name.upper()}_DATABASE_URL in {FOLDER / 'input.env'}")
    if args.add_user:
        password = getpass.getpass("New password (not shown): ")
        if getpass.getpass("Again: ") != password:
            raise SystemExit("The passwords differ.")
        save_user(direct(owner_url, "oncall"), args.add_user, password)
        print(f"{args.add_user} can sign in to {args.name}.")
        return
    values = prepare(args.name, owner_url, OpenAIModels().embed)
    path = FOLDER / f"{args.name}.txt"
    lines = [
        f"{service}: {key}\n{value}\n" for service, v in values.items() for key, value in v.items()
    ]
    path.write_text("\n".join(lines), "utf-8")
    print(f"{args.name} is ready. The values for Render are in {path}")


if __name__ == "__main__":
    main()
