import subprocess

import pytest

from demo_app.publish import publish
from demo_app.releases import ReleaseHistory


def test_publishing_the_shop_never_overwrites_by_accident(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(remote)], check=True)  # noqa: S603, S607
    ours = ReleaseHistory(tmp_path / "ours")
    head = ["git", "-C", str(remote), "rev-parse", "main"]

    def on_remote():
        return subprocess.run(head, capture_output=True, text=True, check=True).stdout  # noqa: S603

    publish(ours.repo, str(remote), "secret-token")
    ours.before_fault("payments-missing-rate")
    publish(ours.repo, str(remote), "secret-token")
    assert on_remote() == ours._git("rev-parse", "HEAD")

    theirs = ReleaseHistory(tmp_path / "theirs")
    with pytest.raises(SystemExit, match="commits that this copy lacks") as error:
        publish(theirs.repo, str(remote), "secret-token")
    assert "secret-token" not in str(error.value)
    assert on_remote() == ours._git("rev-parse", "HEAD")
    publish(theirs.repo, str(remote), "secret-token", overwrite=True)
    assert on_remote() == theirs._git("rev-parse", "HEAD")
    assert "secret-token" not in (ours.repo / ".git" / "config").read_text()
