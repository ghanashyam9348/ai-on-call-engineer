"""Add a person who may sign in, or change their password: python -m server.users NAME"""

import argparse
import getpass
import os
import re

import psycopg
from dotenv import load_dotenv

from server.accounts import create_tables
from server.auth import MIN_PASSWORD, hash_password
from server.store import DEFAULT_URL


def save_user(url: str, name: str, password: str):
    if not re.fullmatch(r"[a-z0-9._-]{1,40}", name):
        raise SystemExit("Use a name of small letters, digits, dots and dashes.")
    if len(password) < MIN_PASSWORD:
        raise SystemExit(f"Use at least {MIN_PASSWORD} characters.")
    create_tables(url)
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO users VALUES (%s, %s) "
            "ON CONFLICT (name) DO UPDATE SET password_hash = EXCLUDED.password_hash",
            (name, hash_password(password)),
        )
        conn.execute("DELETE FROM sessions WHERE user_name = %s", (name,))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("name")
    name = parser.parse_args().name
    load_dotenv()
    password = getpass.getpass("New password (not shown): ")
    if getpass.getpass("Again: ") != password:
        raise SystemExit("The passwords differ.")
    save_user(os.environ.get("ONCALL_DATABASE_URL", DEFAULT_URL), name, password)
    print(f"{name} can sign in.")


if __name__ == "__main__":
    main()
