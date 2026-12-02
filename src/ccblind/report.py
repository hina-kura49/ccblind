"""Printing findings quietly."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from typing import TextIO

from ccblind.scan import Finding


def to_json(findings: list[Finding]) -> str:
    return json.dumps([asdict(f) for f in findings], ensure_ascii=False)


def print_text(findings: list[Finding], out: TextIO | None = None) -> None:
    """Nothing found -> print nothing."""
    if not findings:
        return
    out = out or sys.stderr
    n = len(findings)
    print(f"ccblind: {n} AI signature{'s' if n != 1 else ''} before push", file=out)
    for f in findings:
        print(f"  {f.where:<8} {f.rule_id:<20} {f.matched}", file=out)
