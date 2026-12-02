from ccblind import rules, scan
from ccblind.git import Commit, parse_log, parse_paths

RULES = rules.compile_rules(rules.load())


def test_parse_log_keeps_pipes_and_newlines():
    out = "a" * 40 + "\x1fA <a@x>\x1fB <b@x>\x1ffeat: x | y\n\nbody\n\x1e\n"
    [c] = parse_log(out)
    assert c.author == "A <a@x>"
    assert c.message.strip() == "feat: x | y\n\nbody"


def test_parse_paths_dedupes():
    assert parse_paths("b\n\na\nb\n") == ["a", "b"]


def test_scan_finds_each_kind():
    commits = [
        Commit("b" * 40, "H <h@x>", "H <h@x>", "feat\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n"),
        Commit("a" * 40, "A <a@x>", "A <a@x>", "fix\n\nCo-authored-by: Bob <bob@example.com>\n"),
    ]
    paths = ["CLAUDE.md", ".claude/settings.local.json", "src/app.py"]
    got = {(f.rule_id, f.where) for f in scan.scan(RULES, commits, "claude/x", paths)}
    assert ("claude-coauthor", "bbbbbbb") in got
    assert ("agent-branch", "branch") in got
    assert ("agent-files", "file") in got
    assert ("agent-files-private", "file") in got
    assert not any(w == "aaaaaaa" for _, w in got)
    # the private file is reported once
    assert sum(1 for f in scan.scan(RULES, [], None, [".claude/settings.local.json"])) == 1
