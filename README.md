# ccblind

**Find AI signatures in your commits before you push.**

Coding agents leave traces: a `Co-Authored-By: Claude` trailer, a
`🤖 Generated with ...` line, a `claude/` or `copilot/` branch name, a
committed `CLAUDE.md` or `.claude/settings.local.json`. Sometimes you want
them. Sometimes you'd rather decide before they hit a public history forever.

`ccblind` looks at the commits you haven't pushed yet and quietly tells you
what it found. It never rewrites anything and stays silent when there is
nothing to say.

```console
$ ccblind
ccblind: 3 AI signatures before push
  3f2a9c1  claude-coauthor      Co-Authored-By: Claude <noreply@anthropic.com>
  branch   agent-branch         claude/
  file     agent-files-private  .claude/settings.local.json
```

## Install

```sh
pipx install git+https://github.com/hina-kura49/ccblind
# or: pip install git+https://github.com/hina-kura49/ccblind
```

Python 3.11+ and git. No other dependencies.

## Usage

```sh
ccblind                    # commits not pushed yet (@{u}..HEAD)
ccblind main..HEAD         # any revision range
ccblind --strict           # exit 1 when a warning is found
ccblind --json             # machine-readable findings on stdout
ccblind install            # add a pre-push hook to this repo
ccblind uninstall          # remove it
```

Exit codes: `0` ok (findings are only printed), `1` findings with `--strict`,
`2` error (e.g. not a git repository).

`ccblind install` never overwrites a pre-push hook it didn't write. If you
already have one, add a `ccblind --strict` line to it yourself.

## What it detects

| Where | Examples |
|---|---|
| Commit message | `Co-Authored-By: Claude`, `Generated with Claude Code`, `Co-authored-by: Codex`, aider, Cursor `Made-with:`, Copilot, Amp, `Assisted-by:` trailers |
| Author / committer | `noreply@anthropic.com`, `cursoragent@cursor.com`, `*[bot]` agent accounts |
| Branch | `claude/`, `copilot/`, `codex/`, `cursor/`, `devin/` |
| Committed files | `CLAUDE.md`, `.claude/`, `AGENTS.md`, `.cursor/`, `.github/copilot-instructions.md`, ... (info) and private ones like `.claude/settings.local.json` (warn) |

All rules live in [`rules.toml`](src/ccblind/rules.toml), one per entry,
each with a confidence level.

## Configuration

Put a `.ccblind.toml` at the repository root (or
`~/.config/ccblind/config.toml` for all repos):

```toml
ignore = ["agent-files"]          # rule ids to skip

[[rule]]                          # add your own
id = "my-bot"
target = "author"                 # commit_message | author | committer | branch
confidence = "high"
regex = '(?i)my-bot@example\.com'
```

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest && ruff check src tests
```

## License

MIT
