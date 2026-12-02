"""User and repository config: ~/.config/ccblind/config.toml and .ccblind.toml."""

from __future__ import annotations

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
