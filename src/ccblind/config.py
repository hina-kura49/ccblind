"""User and repository config: ~/.config/ccblind/config.toml and .ccblind.toml."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from ccblind import git


def config_paths() -> list[Path]:
    paths = [Path.home() / ".config" / "ccblind" / "config.toml"]
    try:
        paths.append(Path(git.run("rev-parse", "--show-toplevel")) / ".ccblind.toml")
    except git.GitError:
        pass
    return paths


def apply(raw: list[dict]) -> list[dict]:
    """Add custom rules and drop ignored ones."""
    ignore: set[str] = set()
    for p in config_paths():
        if not p.exists():
            continue
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{p}: {e}") from e
        ignore |= set(data.get("ignore", []))
        raw = raw + list(data.get("rule", []))
    return [r for r in raw if r["id"] not in ignore]


RULE_ID = re.compile(r"[A-Za-z0-9_.-]+")
IGNORE_LINE = re.compile(r"^[ \t]*ignore[ \t]*=[ \t]*\[.*?\]", re.MULTILINE | re.DOTALL)


def add_ignore(rule_id: str, repo: Path) -> bool:
    """Append a rule id to `ignore` in <repo>/.ccblind.toml. Returns False if it was already there."""
    if not RULE_ID.fullmatch(rule_id):
        raise ValueError(f"not a rule id: {rule_id!r}")
    p = repo / ".ccblind.toml"
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{p}: {e}") from e
    ignore = list(data.get("ignore", []))
    if rule_id in ignore:
        return False
    ignore.append(rule_id)
    line = "ignore = [" + ", ".join(json.dumps(x) for x in ignore) + "]"
    if "ignore" in data:
        new, n = IGNORE_LINE.subn(lambda _: line, text, count=1)
    else:
        # top-level keys must come before any [table], so put it first
        new, n = line + "\n" + text, 1
    try:
        ok = n == 1 and tomllib.loads(new).get("ignore") == ignore
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:
        raise ValueError(f"{p}: could not add {rule_id!r} to `ignore`; please edit it by hand")
    p.write_text(new, encoding="utf-8")
    return True
