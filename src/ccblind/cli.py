"""Command-line entry point."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ccblind import __version__, app, config, git, hooks, report, rules, scan, watch

# kept for anything importing them from here
HOOK_MARK = hooks.HOOK_MARK
HOOK = hooks.HOOK

SUBCOMMANDS = """subcommands:
  install [--global]        add a pre-push hook to this repo (--global: watch every repo)
  uninstall [--global]      remove it
  watch on|off [--here]     turn watching on/off for every repo, or just this one
  watch status              show what is watched
  ignore RULE-ID            add a rule id to this repo's .ccblind.toml
  app [--uninstall]         install (or update) the menu bar app from GitHub Releases, or remove it"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ccblind",
        description="Find AI signatures (Co-Authored-By, agent branches, agent files) before you push.",
        epilog=SUBCOMMANDS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("range", nargs="?", help="revision range (default: commits not yet pushed)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when a warning is found")
    ap.add_argument("--json", action="store_true", help="print findings as JSON on stdout")
    ap.add_argument("--version", action="version", version=f"ccblind {__version__}")
    return ap


def toplevel() -> Path:
    return Path(git.run("rev-parse", "--show-toplevel"))


def cmd_install(args: list[str], remove: bool) -> int:
    if "--global" in args:
        return hooks.uninstall_global() if remove else hooks.install_global()
    return hooks.uninstall() if remove else hooks.install()


def cmd_watch(args: list[str]) -> int:
    here = "--here" in args
    words = [a for a in args if a != "--here"]
    if words == ["status"] or not words:
        state = watch.load_state()
        print("watching every push: " + ("off" if state.get("disabled") else "on"))
        for r in state.get("disabled_repos", []):
            print(f"  off for {r}")
        return 0
    if words not in (["on"], ["off"]):
        print("usage: ccblind watch on|off [--here] | status", file=sys.stderr)
        return 2
    repo = toplevel() if here else None
    watch.set_watched(words == ["on"], repo)
    print(f"ccblind: watching {words[0]} for {repo or 'every repository'}", file=sys.stderr)
    return 0


def cmd_ignore(args: list[str]) -> int:
    if len(args) != 1:
        print("usage: ccblind ignore RULE-ID", file=sys.stderr)
        return 2
    repo = toplevel()
    if config.add_ignore(args[0], repo):
        print(f"ccblind: {args[0]} is now ignored in {repo / '.ccblind.toml'}", file=sys.stderr)
    return 0


MOVED_HINT = (
    "ccblind: ccblind has moved to agent-door (https://github.com/hina-kura49/agent-door): "
    "brew install --cask hina-kura49/tap/agent-door && agent-door guard install --global"
)


def moved_hint() -> None:
    """One line on stderr: this tool is no longer developed (CCBLIND_NO_MOVED_HINT=1 hides it)."""
    if not os.environ.get("CCBLIND_NO_MOVED_HINT"):
        print(MOVED_HINT, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    moved_hint()
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    try:
        if cmd in ("install", "uninstall"):
            return cmd_install(rest, remove=cmd == "uninstall")
        if cmd == "watch":
            return cmd_watch(rest)
        if cmd == "ignore":
            return cmd_ignore(rest)
        if cmd == "app":
            return app.main(rest)
        if cmd == "hook":
            if rest[:1] != ["pre-push"]:
                print("usage: ccblind hook pre-push <remote> <url>", file=sys.stderr)
                return 2
            return hooks.pre_push(rest[1:], sys.stdin.buffer.read())
        args = build_parser().parse_args(argv)
        rs = rules.compile_rules(config.apply(rules.load()))
        rng = [args.range] if args.range else git.default_range()
        findings = scan.scan(rs, git.commits(rng), git.current_branch(), git.committed_paths(rng))
    except (git.GitError, ValueError) as e:
        print(f"ccblind: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(report.to_json(findings))
    else:
        report.print_text(findings)
    if args.strict and any(f.severity == "warn" for f in findings):
        return 1
    return 0
