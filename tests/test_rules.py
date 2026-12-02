import pytest

from ccblind import rules

RULES = {r.id: r for r in rules.compile_rules(rules.load())}


def hits(rule_id: str, text: str) -> bool:
    return bool(RULES[rule_id].regex.search(text))


def test_builtin_rules_load():
    assert len(rules.load()) > 0


def test_broken_regex_names_the_rule():
    with pytest.raises(ValueError, match="oops"):
        rules.compile_rules([{"id": "oops", "target": "author", "confidence": "low", "regex": "(unclosed"}])


@pytest.mark.parametrize(
    ("rule_id", "text", "expected"),
    [
        ("claude-coauthor", "Co-Authored-By: Claude <noreply@anthropic.com>", True),
        ("claude-coauthor", "co-authored-by: Claude Opus 4 <noreply@anthropic.com>", True),
        ("claude-coauthor", "Co-Authored-By: Alice <alice@example.com>", False),
        ("claude-coauthor", "Claude helped me think", False),
        ("claude-generated-line", "🤖 Generated with [Claude Code](https://claude.com/claude-code)", True),
        ("claude-generated-line", "Generated with love", False),
        ("codex-coauthor", "Co-authored-by: Codex <noreply@openai.com>", True),
        ("codex-coauthor", "Co-authored-by: Codex Fan <fan@example.com>", False),
        ("aider", "Co-authored-by: aider (gpt-4o) <aider@aider.chat>", True),
        ("aider", "aiders club", False),
        ("cursor", "Made-with: Cursor", True),
        ("copilot", "Copilot <copilot@github.com>", True),
        ("agent-branch", "claude/fix-login", True),
        ("agent-branch", "feature/claude-docs", False),
    ],
)
def test_rule_examples(rule_id, text, expected):
    assert hits(rule_id, text) is expected
