"""A proposed change: the exact file contents a person approves, and nothing decided later.

Changes are computed with git, never written by the model. The only kind is undoing one deploy.
"""

import difflib
import hashlib
import json
import subprocess
from pathlib import Path

from pydantic import BaseModel

from agent.schema import Report
from mcp_servers.masking import INVISIBLE
from mcp_servers.repo import LocalRepo

BASE = "main"
MAX_FILES = 20
MAX_BYTES = 200_000


class CannotPropose(Exception):
    """The message is shown to people."""


class FileChange(BaseModel):
    path: str
    before: str | None  # None: the file does not exist
    after: str | None


class Change(BaseModel):
    repository: str
    base: str
    branch: str
    title: str
    body: str
    files: list[FileChange]

    @property
    def digest(self) -> str:
        """Identifies everything that will be sent. An approval is for one digest."""
        text = json.dumps(self.model_dump(), sort_keys=True, ensure_ascii=True)
        return hashlib.sha256(text.encode()).hexdigest()

    @property
    def diff(self) -> str:
        """Derived from the files, so what is shown cannot differ from what is sent."""
        return "".join(_file_diff(f) for f in self.files)


def _file_diff(file: FileChange) -> str:
    lines = difflib.unified_diff(
        (file.before or "").splitlines(keepends=True),
        (file.after or "").splitlines(keepends=True),
        "/dev/null" if file.before is None else f"a/{file.path}",
        "/dev/null" if file.after is None else f"b/{file.path}",
    )
    return "".join(x if x.endswith("\n") else x + "\n\\ No newline at end of file\n" for x in lines)


def propose(report: Report, repo: LocalRepo, incident_id: str, repository: str) -> Change:
    """The change for a report, or CannotPropose with the reason."""
    if report.action not in ("rollback", "config_change"):
        raise CannotPropose("The proposed action is not a code change, so a person has to do it.")
    if not report.suspect_deploy_id:
        raise CannotPropose("The report blames no deploy, so there is nothing to undo.")
    deploy = next((d for d in repo.deploys() if d.deploy_id == report.suspect_deploy_id), None)
    if deploy is None:
        raise CannotPropose("The blamed deploy is not in the deploy history.")
    body = (
        f"Undoes {deploy.deploy_id} ({deploy.commit}).\n\n"
        f"Incident: {incident_id}\n\n"
        f"{_quote(report.summary)}\n\n"
        "Proposed by the on-call agent and approved by a person."
    )
    return Change(
        repository=repository,
        base=BASE,
        branch=f"oncall/{incident_id}",
        title=f'Revert "{" ".join(INVISIBLE.sub("", deploy.summary).split())[:100]}"',
        body=body,
        files=_undo(repo.root / "repo", deploy.commit),
    )


def _quote(text: str) -> str:
    """The model wrote this from untrusted data: as code, GitHub follows no mentions or links."""
    return "```text\n" + text.replace("`", "'") + "\n```"


def _undo(repo: Path, commit: str) -> list[FileChange]:
    """What undoing a commit does to the newest version. The working files are not touched."""
    merged = _git(
        repo, "merge-tree", "--write-tree", f"--merge-base={commit}", "HEAD", f"{commit}^"
    )
    if merged.returncode == 1:
        raise CannotPropose("Later changes touch the same lines, so a person has to undo it.")
    if merged.returncode != 0:
        raise CannotPropose("The deploy could not be undone automatically.")
    tree = merged.stdout.decode().split()[0]
    listed = _git(repo, "diff-tree", "-r", "-z", "--no-renames", "HEAD", tree)
    listed.check_returncode()
    parts = listed.stdout.decode().split("\0")[:-1]
    if not parts:
        raise CannotPropose("This deploy has already been undone.")
    files = []
    for info, path in zip(parts[::2], parts[1::2], strict=True):
        modes = set(info.lstrip(":").split()[:2]) - {"000000"}
        if modes != {"100644"}:
            raise CannotPropose(f"{path} is not an ordinary file, so a person has to undo it.")
        files.append(
            FileChange(path=path, before=_read(repo, "HEAD", path), after=_read(repo, tree, path))
        )
    size = sum(len(f.before or "") + len(f.after or "") for f in files)
    if len(files) > MAX_FILES or size > MAX_BYTES:
        raise CannotPropose("The change is too large to review here.")
    return files


def _read(repo: Path, tree: str, path: str) -> str | None:
    if not _git(repo, "ls-tree", tree, "--", path).stdout:
        return None
    shown = _git(repo, "cat-file", "blob", f"{tree}:{path}")
    shown.check_returncode()
    try:
        return shown.stdout.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CannotPropose(f"{path} is not a text file.") from error


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    if not (repo / ".git").is_dir():  # otherwise git would search parent folders
        raise FileNotFoundError(repo)
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        timeout=20,
        stdin=subprocess.DEVNULL,
    )
