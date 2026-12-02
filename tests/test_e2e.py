import json
import subprocess

import pytest

from ccblind import cli


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "t")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "t@example.com")
    r = tmp_path / "repo"
    r.mkdir()
    monkeypatch.chdir(r)
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "init")
    return r


def git(*args):
    subprocess.run(["git", *args], check=True, capture_output=True)


def test_clean_is_silent(repo, capsys):
    git("commit", "-q", "--allow-empty", "-m", "fix: y")
    assert cli.main(["HEAD~1..HEAD"]) == 0
    out = capsys.readouterr()
    assert out.out == out.err == ""


def test_signed_warns_and_strict_fails(repo, capsys):
    git("commit", "-q", "--allow-empty", "-m", "feat", "-m", "Co-Authored-By: Claude <noreply@anthropic.com>")
    assert cli.main(["HEAD~1..HEAD"]) == 0
    assert "claude-coauthor" in capsys.readouterr().err
    assert cli.main(["HEAD~1..HEAD", "--strict"]) == 1
    cli.main(["HEAD~1..HEAD", "--json"])
    assert "claude-coauthor" in {f["rule_id"] for f in json.loads(capsys.readouterr().out)}


def test_not_a_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert cli.main([]) == 2


def test_install_keeps_foreign_hook(repo):
    hook = repo / ".git" / "hooks" / "pre-push"
    assert cli.main(["install"]) == 0
    assert "ccblind" in hook.read_text()
    assert cli.main(["uninstall"]) == 0
    assert not hook.exists()
    hook.write_text("#!/bin/sh\necho mine\n")
    assert cli.main(["install"]) == 1
    assert hook.read_text() == "#!/bin/sh\necho mine\n"


def test_repo_config(repo, capsys):
    git("commit", "-q", "--allow-empty", "-m", "feat", "-m", "Co-Authored-By: Claude <noreply@anthropic.com>")
    (repo / ".ccblind.toml").write_text(
        'ignore = ["claude-coauthor"]\n[[rule]]\nid = "me"\ntarget = "author"\n'
        "confidence = \"high\"\nregex = 't@example\\.com'\n"
    )
    cli.main(["HEAD~1..HEAD", "--json"])
    ids = {f["rule_id"] for f in json.loads(capsys.readouterr().out)}
    assert "claude-coauthor" not in ids
    assert "me" in ids
