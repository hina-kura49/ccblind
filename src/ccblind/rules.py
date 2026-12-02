"""Loading and compiling detection rules."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from importlib.resources import files


@dataclass(frozen=True)
class Rule:
    id: str
    targets: list[str]
    confidence: str
    severity: str  # "warn" (default) or "info"
    regex: re.Pattern[str] | None
    globs: list[str] = field(default_factory=list)


def load() -> list[dict]:
    """Return the built-in rules as raw dicts."""
    text = files("ccblind").joinpath("rules.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["rule"]


def compile_rules(raw: list[dict]) -> list[Rule]:
    """Turn raw rule dicts into Rule objects, compiling regexes once."""
    rules: list[Rule] = []
    for item in raw:
        t = item["target"]
        targets = [t] if isinstance(t, str) else list(t)
        regex = None
        if item.get("regex"):
            try:
                regex = re.compile(item["regex"])
            except re.error as e:
                raise ValueError(f"rule {item['id']}: {e}") from e
        rules.append(
            Rule(
                id=item["id"],
                targets=targets,
                confidence=item["confidence"],
                severity=item.get("severity", "warn"),
                regex=regex,
                globs=list(item.get("globs", [])),
            )
        )
    return rules
