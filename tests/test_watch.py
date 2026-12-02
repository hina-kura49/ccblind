import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

from ccblind import cli, config, hooks, watch
from ccblind.scan import Finding

SIGNED = ["-m", "feat", "-m", "Co-Authored-By: Claude <noreply@anthropic.com>"]


def git(*args, cwd=None, **kw):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, cwd=cwd, **kw).stdout.strip()


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A throwaway HOME and global git config, so nothing touches the real ones."""
    h = tmp_path / "home"
    h.mkdir()
    gitconfig = h / ".gitconfig"
    gitconfig.write_text("")
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("CCBLIND_DATA_DIR", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("CCBLIND_ASK_TIMEOUT", raising=False)
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "t")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "t@example.com")
    return h


@pytest.fixture
def repo(home, tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    git("init", "-q", "--bare", "-b", "main", str(remote))
    r = tmp_path / "repo"
    r.mkdir()
    monkeypatch.chdir(r)
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", str(remote))
    git("commit", "-q", "--allow-empty", "-m", "init")
    git("push", "-q", "origin", "main")
    return r


class FakeApp:
    """Stands in for the menu bar app: keeps app.alive fresh and answers requests."""

    def __init__(self, decision: str | None):
        self.decision = decision
        self.seen: list[dict] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        watch.data_dir().mkdir(parents=True, exist_ok=True)
        (watch.data_dir() / "app.alive").touch()
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        (watch.data_dir() / "app.alive").unlink(missing_ok=True)

    def _run(self):
        while not self._stop.is_set():
            (watch.data_dir() / "app.alive").touch()
            d = watch.requests_dir()
            for req in d.glob("*.json") if d.exists() else []:
                ans = req.with_suffix(".answer")
                if ans.exists():
                    continue
                try:
                    self.seen.append(json.loads(req.read_text()))
                except ValueError:
                    continue
                if self.decision:
                    ans.write_text(json.dumps({"decision": self.decision}))
            time.sleep(0.05)


def push(*args, env_extra=None):
    """git push without a controlling terminal, like a GUI client would."""
    import os

    env = {**os.environ, **(env_extra or {})}
    return subprocess.run(
        ["git", "push", *args], capture_output=True, text=True, start_new_session=True, env=env, check=False
    )


# --- ranges ------------------------------------------------------------------


def test_parse_push_lines():
    text = "refs/heads/a 1111 refs/heads/a 0000\n\nbroken line\n"
    assert hooks.parse_push_lines(text) == [("refs/heads/a", "1111", "refs/heads/a", "0000")]


def test_push_range(repo):
    base = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "two")
    head = git("rev-parse", "HEAD")
    zero = "0" * 40
    assert hooks.push_range(head, base) == [f"{base}..{head}"]
    assert hooks.push_range(head, zero) == [head, "--not", "--remotes"]  # new branch
    assert hooks.push_range(head, "f" * 40) == [head, "--not", "--remotes"]  # never fetched
    assert hooks.push_range(zero, base) is None  # deletion


def test_scan_push_new_branch_only_sees_new_commits(repo):
    git("checkout", "-q", "-b", "claude/x")
    git("commit", "-q", "--allow-empty", *SIGNED)
    head = git("rev-parse", "HEAD")
    findings, branches = hooks.scan_push([("refs/heads/claude/x", head, "refs/heads/claude/x", "0" * 40)])
    assert branches == ["claude/x"]
    ids = {f.rule_id for f in findings}
    assert {"claude-coauthor", "agent-branch"} <= ids


def test_scan_push_respects_repo_ignore(repo):
    git("commit", "-q", "--allow-empty", *SIGNED)
    (repo / ".ccblind.toml").write_text('ignore = ["claude-coauthor", "anthropic-email"]\n')
    base, head = git("rev-parse", "HEAD~1"), git("rev-parse", "HEAD")
    findings, _ = hooks.scan_push([("refs/heads/main", head, "refs/heads/main", base)])
    assert findings == []


# --- state and ignore ----------------------------------------------------------


def test_watch_state(home, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert watch.is_watched(a)
    watch.set_watched(False, a)
    assert not watch.is_watched(a) and watch.is_watched(b)
    watch.set_watched(False)
    assert not watch.is_watched(b)
    watch.set_watched(True)
    watch.set_watched(True, a)
    assert watch.is_watched(a) and watch.is_watched(b)
    assert watch.load_state() == {"disabled": False, "disabled_repos": []}


def test_add_ignore_creates_and_appends(tmp_path):
    assert config.add_ignore("claude-coauthor", tmp_path)
    p = tmp_path / ".ccblind.toml"
    assert p.read_text() == 'ignore = ["claude-coauthor"]\n'
    assert not config.add_ignore("claude-coauthor", tmp_path)
    p.write_text('# mine\nignore = [\n  "a",\n]\n\n[[rule]]\nid = "x"\nignore = ["not-top-level"]\n')
    assert config.add_ignore("b", tmp_path)
    text = p.read_text()
    assert text.startswith('# mine\nignore = ["a", "b"]\n')
    assert 'ignore = ["not-top-level"]' in text


def test_add_ignore_without_existing_key_goes_first(tmp_path):
    p = tmp_path / ".ccblind.toml"
    p.write_text('[[rule]]\nid = "x"\n')
    config.add_ignore("b", tmp_path)
    assert p.read_text().startswith('ignore = ["b"]\n[[rule]]')


def test_add_ignore_rejects_odd_ids(tmp_path):
    with pytest.raises(ValueError):
        config.add_ignore('x"]\n[evil', tmp_path)


def test_cli_ignore_and_watch(repo, capsys):
    assert cli.main(["ignore", "agent-files"]) == 0
    assert "agent-files" in (repo / ".ccblind.toml").read_text()
    assert cli.main(["watch", "off", "--here"]) == 0
    assert not watch.is_watched(repo)
    assert cli.main(["watch", "on", "--here"]) == 0
    assert watch.is_watched(repo)


# --- request / answer --------------------------------------------------------------

F = [Finding("claude-coauthor", "high", "warn", "abc1234", "commit_message", "Co-Authored-By: Claude")]


@pytest.mark.parametrize("decision", ["push", "cancel"])
def test_ask_app_gets_answer(home, decision):
    with FakeApp(decision) as app:
        assert watch.app_running()
        assert watch.ask_app({"repo": "/r", "remote": "origin", "branch": "main"}, F, timeout=5) == decision
    assert app.seen[0]["findings"][0]["rule_id"] == "claude-coauthor"
    assert list(watch.requests_dir().iterdir()) == []  # cleaned up


def test_ask_app_times_out(home):
    with FakeApp(None):
        assert watch.ask_app({"repo": "/r"}, F, timeout=0.5) == "timeout"
    assert list(watch.requests_dir().iterdir()) == []


def test_app_not_running(home):
    assert not watch.app_running()
    watch.data_dir().mkdir(parents=True)
    alive = watch.data_dir() / "app.alive"
    alive.touch()
    old = time.time() - 60
    import os

    os.utime(alive, (old, old))
    assert not watch.app_running()


# --- global install -------------------------------------------------------------------


def test_install_global_and_uninstall(home):
    d = home / ".config" / "ccblind" / "hooks"
    assert cli.main(["install", "--global"]) == 0
    assert git("config", "--global", "core.hooksPath") == str(d)
    assert (d / "pre-push").stat().st_mode & 0o111
    assert (d / "pre-commit").exists()
    assert watch.load_state()["command"][1:] == ["-I", "-m", "ccblind"]
    assert cli.main(["install", "--global"]) == 0  # again is fine
    assert cli.main(["uninstall", "--global"]) == 0
    assert (
        subprocess.run(["git", "config", "--global", "core.hooksPath"], capture_output=True, check=False).returncode
        == 1
    )
    assert not d.exists()


def test_install_global_refuses_foreign_hooks_path(home, capsys):
    git("config", "--global", "core.hooksPath", "/somewhere/else")
    assert cli.main(["install", "--global"]) == 1
    assert "/somewhere/else" in capsys.readouterr().err
    assert git("config", "--global", "core.hooksPath") == "/somewhere/else"
    assert cli.main(["uninstall", "--global"]) == 0  # leaves it alone
    assert git("config", "--global", "core.hooksPath") == "/somewhere/else"


# --- end to end: real `git push` through the global hook ------------------------------


@pytest.fixture
def watched(repo):
    assert cli.main(["install", "--global"]) == 0
    return repo


def events():
    return watch.read_events()


def test_clean_push_is_silent_and_recorded(watched):
    git("commit", "-q", "--allow-empty", "-m", "fix")
    p = push("-q", "origin", "main")
    assert p.returncode == 0, p.stderr
    assert p.stderr == ""
    [e] = events()
    assert e["decision"] == "clean" and e["branch"] == "main" and e["repo"] == str(watched.resolve())


def test_app_says_push(watched):
    git("commit", "-q", "--allow-empty", *SIGNED)
    with FakeApp("push") as app:
        p = push("-q", "origin", "main")
    assert p.returncode == 0, p.stderr
    assert app.seen[0]["remote"] == "origin"
    assert events()[-1]["decision"] == "push"


def test_app_says_cancel(watched):
    git("commit", "-q", "--allow-empty", *SIGNED)
    with FakeApp("cancel"):
        p = push("origin", "main")
    assert p.returncode != 0
    assert "push cancelled" in p.stderr
    assert git("rev-parse", "origin/main") != git("rev-parse", "HEAD")


def test_app_silent_times_out(watched):
    git("commit", "-q", "--allow-empty", *SIGNED)
    with FakeApp(None):
        p = push("origin", "main", env_extra={"CCBLIND_ASK_TIMEOUT": "1"})
    assert p.returncode != 0
    assert "no answer within 1 s" in p.stderr
    assert events()[-1]["decision"] == "timeout"


def test_no_app_no_terminal_blocks(watched):
    git("commit", "-q", "--allow-empty", *SIGNED)
    p = push("origin", "main")
    assert p.returncode != 0
    assert "claude-coauthor" in p.stderr and "--no-verify" in p.stderr
    assert events()[-1]["decision"] == "blocked"


def test_watch_off_skips(watched):
    git("commit", "-q", "--allow-empty", *SIGNED)
    watch.set_watched(False, watched)
    assert push("-q", "origin", "main").returncode == 0
    assert events() == []


def test_repo_hooks_still_run(watched):
    hooks_dir = Path(git("rev-parse", "--git-common-dir")).resolve() / "hooks"
    (hooks_dir / "pre-push").write_text('#!/bin/sh\necho "$1" > pushed-args\ncat > pushed-stdin\n')
    (hooks_dir / "pre-push").chmod(0o755)
    (hooks_dir / "pre-commit").write_text("#!/bin/sh\ntouch committed\n")
    (hooks_dir / "pre-commit").chmod(0o755)
    git("commit", "-q", "--allow-empty", "-m", "fix")
    assert (watched / "committed").exists()
    assert push("-q", "origin", "main").returncode == 0
    assert (watched / "pushed-args").read_text().strip() == "origin"
    assert "refs/heads/main" in (watched / "pushed-stdin").read_text()


def test_repo_hook_can_still_block(watched):
    hooks_dir = Path(git("rev-parse", "--git-common-dir")).resolve() / "hooks"
    (hooks_dir / "pre-push").write_text("#!/bin/sh\nexit 1\n")
    (hooks_dir / "pre-push").chmod(0o755)
    git("commit", "-q", "--allow-empty", "-m", "fix")
    assert push("-q", "origin", "main").returncode != 0


@pytest.mark.parametrize(("typed", "pushed"), [(b"y\n", True), (b"\n", False)])
def test_no_app_asks_on_terminal(watched, typed, pushed):
    pty = pytest.importorskip("pty")
    import os

    git("commit", "-q", "--allow-empty", *SIGNED)
    pid, fd = pty.fork()
    if pid == 0:  # child: git push with this pty as its terminal
        os.execvp("git", ["git", "push", "-q", "origin", "main"])
    out, sent = b"", False
    while True:
        try:
            chunk = os.read(fd, 1024)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
        if b"[y/N]" in out and not sent:
            os.write(fd, typed)
            sent = True
    _, status = os.waitpid(pid, 0)
    assert sent, out
    assert (os.waitstatus_to_exitcode(status) == 0) is pushed, out
    assert events()[-1]["via"] == "terminal"
