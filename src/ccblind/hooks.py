"""Git hooks: the per-repo pre-push hook, the global hooks directory, and the pre-push check."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from ccblind import config, git, report, rules, scan, watch
from ccblind.scan import Finding

HOOK_MARK = "# installed by ccblind"
HOOK = f"""#!/bin/sh
{HOOK_MARK}
command -v ccblind >/dev/null 2>&1 || exit 0
exec ccblind
"""

GLOBAL_MARK = "# installed by ccblind (global)"

# Setting core.hooksPath turns off every hook in .git/hooks, so the global
# directory forwards these to the repository's own hook when it has one.
# (reference-transaction and post-index-change run very often and are left out.)
PASS_THROUGH = (
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "post-rewrite",
    "pre-auto-gc",
    "sendemail-validate",
)


# --- per-repo hook -----------------------------------------------------------


def hook_path() -> Path:
    return Path(git.run("rev-parse", "--git-path", "hooks")) / "pre-push"


def install() -> int:
    p = hook_path()
    if p.exists() and HOOK_MARK not in p.read_text(encoding="utf-8", errors="replace"):
        print(f"ccblind: {p} already exists and is not ours; add `ccblind` to it yourself", file=sys.stderr)
        return 1
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(HOOK, encoding="utf-8")
    p.chmod(0o755)
    print(f"ccblind: installed {p}", file=sys.stderr)
    return 0


def uninstall() -> int:
    p = hook_path()
    if p.exists() and HOOK_MARK in p.read_text(encoding="utf-8", errors="replace"):
        p.unlink()
        print(f"ccblind: removed {p}", file=sys.stderr)
    return 0


# --- global hooks directory ------------------------------------------------


def global_hooks_dir() -> Path:
    return watch.config_dir() / "hooks"


def ccblind_command() -> list[str]:
    """How the hook and the menu bar app should call this ccblind."""
    return [sys.executable, "-I", "-m", "ccblind"]


def pre_push_script() -> str:
    py = shlex.quote(sys.executable)
    return f"""#!/bin/sh
{GLOBAL_MARK}
# Checks the push for AI signatures, then runs this repository's own pre-push hook.
py={py}
if [ -x "$py" ]; then exec "$py" -I -m ccblind hook pre-push "$@"; fi
if command -v ccblind >/dev/null 2>&1; then exec ccblind hook pre-push "$@"; fi
own="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/pre-push"
if [ -x "$own" ]; then exec "$own" "$@"; fi
exit 0
"""


def pass_through_script(name: str) -> str:
    return f"""#!/bin/sh
{GLOBAL_MARK}
# Runs this repository's own {name} hook, if it has one.
own="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/{name}"
if [ -x "$own" ]; then exec "$own" "$@"; fi
exit 0
"""


def _global_get(key: str) -> str | None:
    p = subprocess.run(["git", "config", "--global", "--get", key], capture_output=True, text=True, check=False)
    return p.stdout.strip() or None if p.returncode == 0 else None


def _same_dir(a: str, b: Path) -> bool:
    return Path(a).expanduser().resolve() == b.resolve()


def _ours(p: Path) -> bool:
    try:
        return GLOBAL_MARK in p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def install_global() -> int:
    d = global_hooks_dir()
    cur = _global_get("core.hooksPath")
    if cur and not _same_dir(cur, d):
        print(
            f"ccblind: core.hooksPath is already set globally to {cur}\n"
            "  ccblind won't replace it. Either:\n"
            f'  - add this line to {cur}/pre-push:  ccblind hook pre-push "$@" || exit 1\n'
            "  - or unset it and run `ccblind install --global` again:\n"
            "      git config --global --unset core.hooksPath",
            file=sys.stderr,
        )
        return 1
    d.mkdir(parents=True, exist_ok=True)
    scripts = {"pre-push": pre_push_script(), **{n: pass_through_script(n) for n in PASS_THROUGH}}
    for name, body in scripts.items():
        p = d / name
        if p.exists() and not _ours(p):
            print(f"ccblind: {p} is not ours; left as is", file=sys.stderr)
            continue
        p.write_text(body, encoding="utf-8")
        p.chmod(0o755)
    subprocess.run(["git", "config", "--global", "core.hooksPath", str(d)], check=True)
    state = watch.load_state()
    state["command"] = ccblind_command()
    watch.save_state(state)
    print(
        f"ccblind: watching every push (git config --global core.hooksPath {d})\n"
        "  repositories with their own core.hooksPath (e.g. husky) are not covered; "
        "use `ccblind install` there",
        file=sys.stderr,
    )
    return 0


def uninstall_global() -> int:
    d = global_hooks_dir()
    cur = _global_get("core.hooksPath")
    if cur and _same_dir(cur, d):
        subprocess.run(["git", "config", "--global", "--unset", "core.hooksPath"], check=True)
        print("ccblind: removed core.hooksPath from your global git config", file=sys.stderr)
    elif cur:
        print(f"ccblind: core.hooksPath points to {cur}, not ccblind; left as is", file=sys.stderr)
    if d.is_dir():
        for p in d.iterdir():
            if _ours(p):
                p.unlink()
        try:
            d.rmdir()
        except OSError:
            pass
    return 0


# --- the pre-push check ------------------------------------------------------


def _zero(sha: str) -> bool:
    return set(sha) <= {"0"}


def _exists(sha: str) -> bool:
    try:
        git.run("cat-file", "-e", f"{sha}^{{commit}}")
    except git.GitError:
        return False
    return True


def parse_push_lines(text: str) -> list[tuple[str, str, str, str]]:
    """`<local ref> <local sha> <remote ref> <remote sha>` lines from pre-push stdin."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4:
            out.append((parts[0], parts[1], parts[2], parts[3]))
    return out


def push_range(local_sha: str, remote_sha: str) -> list[str] | None:
    """Revisions this push publishes, as `git log` arguments. None for a deletion."""
    if _zero(local_sha):
        return None
    if not _zero(remote_sha) and _exists(remote_sha):
        return [f"{remote_sha}..{local_sha}"]
    # a new branch, or the remote has commits we never fetched
    return [local_sha, "--not", "--remotes"]


def branch_name(ref: str) -> str | None:
    return ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None


def scan_push(lines: list[tuple[str, str, str, str]]) -> tuple[list[Finding], list[str]]:
    """Findings for everything the push publishes, and the pushed branch names."""
    rs = rules.compile_rules(config.apply(rules.load()))
    found: list[Finding] = []
    branches: list[str] = []
    for _local_ref, local_sha, remote_ref, remote_sha in lines:
        rng = push_range(local_sha, remote_sha)
        if rng is None:
            continue
        branch = branch_name(remote_ref)
        if branch:
            branches.append(branch)
        for f in scan.scan(rs, git.commits(rng), branch, git.committed_paths(rng)):
            if f not in found:
                found.append(f)
    return found, branches


def own_hook(name: str) -> Path | None:
    """The repository's own hook in .git/hooks, unless it is one of ours."""
    try:
        p = Path(git.run("rev-parse", "--git-common-dir")) / "hooks" / name
    except git.GitError:
        return None
    if not p.is_file() or not os.access(p, os.X_OK):
        return None
    if p.resolve().parent == global_hooks_dir().resolve():
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    if HOOK_MARK in text:  # our per-repo hook (or a copy of the global one) would scan twice
        return None
    return p


def _via_global_dir() -> bool:
    """True when git ran us from ccblind's hooks directory (not from a hook line someone added)."""
    try:
        cur = git.run("config", "core.hooksPath")
    except git.GitError:
        return False
    return _same_dir(cur, global_hooks_dir())


def _blocked_help() -> str:
    return (
        "  - push anyway once:        git push --no-verify\n"
        "  - skip a rule here:        ccblind ignore <rule-id>\n"
        "  - stop watching this repo: ccblind watch off --here"
    )


def decide(info: dict, findings: list[Finding], timeout: float) -> tuple[str, str]:
    """Ask whether to push. Returns (decision, via)."""
    if watch.app_running():
        return watch.ask_app(info, findings, timeout=timeout), "app"
    report.print_text(findings)
    answer = watch.ask_tty(f"ccblind: push to {info['remote']} anyway? [y/N] ", timeout=timeout)
    if answer is None:
        return "blocked", "none"
    return answer, "terminal"


def pre_push(argv: list[str], stdin: bytes) -> int:
    remote = argv[0] if argv else ""
    url = argv[1] if len(argv) > 1 else ""
    try:
        repo = git.run("rev-parse", "--show-toplevel")
    except git.GitError:
        repo = ""
    if repo and watch.is_watched(repo):
        rc = check_push(repo, remote, url, stdin.decode("utf-8", errors="replace"))
        if rc != 0:
            return rc
    own = own_hook("pre-push") if _via_global_dir() else None
    if own is None:
        return 0
    return subprocess.run([str(own), *argv], input=stdin, check=False).returncode


def check_push(repo: str, remote: str, url: str, stdin: str) -> int:
    try:
        findings, branches = scan_push(parse_push_lines(stdin))
    except (git.GitError, ValueError) as e:
        print(f"ccblind: {e} (push not checked)", file=sys.stderr)
        return 0
    try:
        timeout = float(os.environ.get("CCBLIND_ASK_TIMEOUT", watch.ASK_TIMEOUT))
    except ValueError:
        timeout = watch.ASK_TIMEOUT
    info = {"repo": repo, "remote": remote, "url": url, "branch": ", ".join(branches)}
    warn = [f for f in findings if f.severity == "warn"]
    if not findings:
        decision, via = "clean", ""
    elif not warn:
        report.print_text(findings)  # info only: mention it, don't stop the push
        decision, via = "info", ""
    else:
        decision, via = decide(info, findings, timeout)
    try:
        watch.record_event(
            {
                **info,
                "time": watch.now_iso(),
                "findings": [asdict(f) for f in findings],
                "decision": decision,
                "via": via,
            }
        )
    except OSError:
        pass
    if decision in ("clean", "info", "push"):
        return 0
    why = {
        "cancel": "push cancelled",
        "timeout": f"push cancelled (no answer within {timeout:g} s)",
        "blocked": "push stopped: AI signatures found and there is nobody to ask (no menu bar app, no terminal)",
    }[decision]
    if via == "app":
        report.print_text(findings)
    print(f"ccblind: {why}\n{_blocked_help()}", file=sys.stderr)
    return 1
