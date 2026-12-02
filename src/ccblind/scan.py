"""Matching rules against commits, the branch name and committed paths."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass

from ccblind.git import Commit
from ccblind.rules import Rule


@dataclass(frozen=True)
class Finding:
    rule_id: str
    confidence: str
    severity: str
    where: str  # short commit hash, "branch" or "file"
    field: str
    matched: str


def _first_line(s: str, limit: int = 80) -> str:
    return (s.splitlines() or [""])[0][:limit]


def scan(rules: list[Rule], commits: list[Commit], branch: str | None, paths: list[str]) -> list[Finding]:
    found: list[Finding] = []
    for c in commits:
        fields = {"commit_message": c.message, "author": c.author, "committer": c.committer}
        for r in rules:
            if r.regex is None:
                continue
            for t in r.targets:
                text = fields.get(t)
                if text and (m := r.regex.search(text)):
                    found.append(Finding(r.id, r.confidence, r.severity, c.hash[:7], t, _first_line(m.group(0))))

    if branch:
        for r in rules:
            if r.regex is not None and "branch" in r.targets and (m := r.regex.search(branch)):
                found.append(Finding(r.id, r.confidence, r.severity, "branch", "branch", m.group(0)))

    path_rules = [r for r in rules if "committed_paths" in r.targets and r.globs]
    for p in paths:
        hits = [r for r in path_rules if any(fnmatch.fnmatch(p, g) for g in r.globs)]
        ids = {r.id for r in hits}
        for r in hits:
            # a private file is reported once, as the more specific rule
            if r.id == "agent-files" and "agent-files-private" in ids:
                continue
            found.append(Finding(r.id, r.confidence, r.severity, "file", "path", p))
    return found
