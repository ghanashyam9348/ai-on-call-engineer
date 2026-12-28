"""Send the shop's history to GitHub: python -m demo_app.publish [--overwrite]

This plays the part of the shop's developers: GitHub then holds the code that pull requests change.
Run it after switching a fault. It sends var/shop/repo to the main branch of GITHUB_REPO.
"""

import argparse
import base64
import os
import re
import subprocess
from pathlib import Path

from dotenv import load_dotenv

from demo_app.faultctl import HISTORY_DIR


def publish(repo: Path, address: str, token: str, overwrite: bool = False):
    """Refuses if GitHub has commits this copy lacks, such as a merged pull request."""
    if not (repo / ".git").is_dir():
        raise SystemExit("There is no shop history yet. Switch a fault on first.")
    login = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    # Through the environment, so the token is in no command line, file or address.
    settings = {
        "http.extraHeader": f"Authorization: Basic {login}",
        "credential.helper": "",
        "core.hooksPath": os.devnull,
    }
    env = os.environ | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": str(len(settings)),
    }
    for i, (key, value) in enumerate(settings.items()):
        env |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
    command = ["git", "-C", str(repo), "push", *(["--force"] if overwrite else [])]
    pushed = subprocess.run(  # noqa: S603
        [*command, address, "main:main"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if pushed.returncode and "rejected" in pushed.stderr:
        raise SystemExit(
            "GitHub has commits that this copy lacks, such as a merged pull request.\n"
            "Add --overwrite to replace main on GitHub with this copy."
        )
    if pushed.returncode:
        raise SystemExit(f"The upload failed: {pushed.stderr.strip()[-500:]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("--overwrite", action="store_true", help="replace main on GitHub")
    args = parser.parse_args()
    load_dotenv()
    name, token = (os.environ.get(k, "").strip() for k in ("GITHUB_REPO", "GITHUB_TOKEN"))
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name) or not token:
        raise SystemExit("Set GITHUB_REPO (owner/name) and GITHUB_TOKEN in .env")
    publish(HISTORY_DIR / "repo", f"https://github.com/{name}.git", token, args.overwrite)
    print(f"Sent the shop's history to {name}.")


if __name__ == "__main__":
    main()
