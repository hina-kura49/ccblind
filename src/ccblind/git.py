"""Reading commits, branch name and changed paths from git."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

LOG_FORMAT = "%H%x1f%an <%ae>%x1f%cn <%ce>%x1f%B%x1e"


class GitError(Exception):
    """git failed, or we are not inside a repository."""


@dataclass(frozen=True)
class Commit:
    hash: str
    author: str
    committer: str
    message: str


def run(*args: str) -> str:
    try:
        p = subprocess.run(["git", *args], check=False, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise GitError("git is not installed") from e
    if p.returncode != 0:
        raise GitError(p.stderr.strip() or f"git {args[0]} failed")
    return p.stdout.rstrip("\n")


def current_branch() -> str | None:
    """Name of the checked-out branch, or None when HEAD is detached."""
    b = run("rev-parse", "--abbrev-ref", "HEAD")
    return None if b == "HEAD" else b


def default_range() -> list[str]:
    """Commits that are not pushed yet."""
    try:
        run("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except GitError:
        return ["HEAD", "--not", "--remotes"]
    return ["@{u}..HEAD"]


def parse_log(out: str) -> list[Commit]:
    commits = []
    for rec in out.split("\x1e"):
        rec = rec.strip()
        if not rec:
            continue
        h, author, committer, message = rec.split("\x1f", 3)
        commits.append(Commit(h, author, committer, message))
    return commits


def parse_paths(out: str) -> list[str]:
    return sorted({line for line in out.splitlines() if line})


def commits(rng: list[str]) -> list[Commit]:
    return parse_log(run("log", f"--format={LOG_FORMAT}", *rng))


def committed_paths(rng: list[str]) -> list[str]:
    out = run("-c", "core.quotepath=off", "log", "--name-only", "--format=", "--diff-filter=AMR", *rng)
    return parse_paths(out)
