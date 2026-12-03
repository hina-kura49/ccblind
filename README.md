# ccblind

> [!IMPORTANT]
> **ccblind has moved to [agent-door](https://github.com/hina-kura49/agent-door).**
> The push check is now `agent-door guard`, and the menu bar app is AgentDoor
> (signed and notarized). This repository is archived and no longer developed.
>
> To switch:
>
> ```sh
> brew install --cask hina-kura49/tap/agent-door
> agent-door guard install --global
> ```
>
> `agent-door guard install --global` takes over ccblind's global hooks and
> settings automatically (`.ccblind.toml` and `~/.config/ccblind/config.toml`
> keep working), so there is no need to run `ccblind uninstall --global` first.
> Then open AgentDoor, remove CCBlindBar (`ccblind app --uninstall`, or quit it
> and move it to the Trash) and finally `pipx uninstall ccblind`.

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

## Quick start (macOS)

1. Install the command-line tool:
   ```sh
   pipx install git+https://github.com/hina-kura49/ccblind
   ```
2. Check every `git push` on this Mac:
   ```sh
   ccblind install --global
   ```
3. Install the menu bar app and open it:
   ```sh
   ccblind app
   ```
   Or download `CCBlindBar-<version>-macOS.zip` from
   [Releases](https://github.com/hina-kura49/ccblind/releases/latest), unzip it
   and move CCBlindBar.app to Applications.

Then turn on **Open at Login** in its menu. That's it: clean pushes go through
silently, and a push that would publish an AI signature waits for you.

CCBlindBar is signed with a Developer ID and notarized by Apple, so it opens
normally. It needs macOS 14+ (Apple silicon or Intel). `ccblind app` downloads
the latest release, checks its sha256, puts it in `/Applications` (or
`~/Applications`) and opens it; run it again to update, and
`ccblind app --uninstall` to remove it.

## Install (command line only)

```sh
pipx install git+https://github.com/hina-kura49/ccblind
# or: pip install git+https://github.com/hina-kura49/ccblind
```

Python 3.11+ and git. No other dependencies. Works on Linux too; only the
menu bar app is macOS-only.

## Usage

```sh
ccblind                    # commits not pushed yet (@{u}..HEAD)
ccblind main..HEAD         # any revision range
ccblind --strict           # exit 1 when a warning is found
ccblind --json             # machine-readable findings on stdout
ccblind install            # add a pre-push hook to this repo
ccblind uninstall          # remove it
ccblind install --global   # watch every push in every repo (see below)
ccblind ignore RULE-ID     # skip a rule in this repo (.ccblind.toml)
ccblind app                # install or update the menu bar app (macOS)
ccblind app --uninstall    # remove it
```

Exit codes: `0` ok (findings are only printed), `1` findings with `--strict`,
`2` error (e.g. not a git repository).

`ccblind install` never overwrites a pre-push hook it didn't write. If you
already have one, add a `ccblind --strict` line to it yourself.

## Watch every push (menu bar)

`ccblind install --global` checks every `git push` on your machine, in every
repository. When a push is clean, nothing happens. When it would publish an
AI signature, the push waits and asks you first.

```sh
ccblind install --global          # sets git config --global core.hooksPath
ccblind app                       # installs and opens the menu bar app (see Quick start)
```

**How a push is checked**

- ccblind looks only at what this push publishes (`remote..local`, or for a
  new branch, the commits no remote has yet), plus the branch name.
- Nothing found: silent, the push goes ahead.
- Only `info` findings (e.g. a committed `CLAUDE.md`): they are listed, the push goes ahead.
- A `warn` finding: the push pauses. The menu bar app shows a small panel with
  the findings and two buttons, **Push anyway** and **Cancel**. No answer within
  30 seconds means Cancel, and `git push` fails with a message saying so.
- If the menu bar app isn't running, ccblind asks `push anyway? [y/N]` in the
  terminal instead (30 seconds, then No). With no app and no terminal (a GUI
  git client, a script), the push is stopped and the reason is printed.
  Stopping is the safe default: a signature pushed by mistake can't be taken back.

It never rewrites a commit. To push once without asking, use `git push --no-verify`.

**The menu**

- Recent pushes: repository, branch, time and findings. Each one opens the
  repository in Finder or Terminal, and a finding can be ignored for that
  repository ("Ignore this rule in this repo" adds it to `.ccblind.toml`,
  creating the file if needed).
- Watch every push: on/off for all repositories, or per repository.
- Scan now: check the unpushed commits of any repository.
- Open at Login.

**Turning it off**

```sh
ccblind watch off                 # stop watching every repo (watch on to resume)
ccblind watch off --here          # stop watching this repo
ccblind uninstall --global        # remove the global hooks completely
```

Setting `core.hooksPath` makes git skip `.git/hooks`, so ccblind's hooks
directory forwards the usual client hooks (`pre-commit`, `commit-msg`,
`post-checkout`, `pre-push`, ...) to the repository's own ones: existing hooks
keep working. `ccblind install --global` refuses to run if you already have a
global `core.hooksPath`, and `uninstall --global` only removes it if it still
points to ccblind. Repositories that set their own `core.hooksPath` (husky,
for example) are not covered; add `ccblind hook pre-push "$@" || exit 1` to their
pre-push hook.

Everything is local files, no network (only `ccblind app` talks to GitHub, to download the app): settings in `~/.config/ccblind/state.json`,
push history and the app's questions in `~/Library/Application Support/ccblind/`.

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
swift build --package-path macos/CCBlindBar   # the menu bar app
macos/make-app.sh                             # builds macos/CCBlindBar.app, signed ad hoc
```

Releases: push a `v*` tag matching `__version__`. The release workflow builds a
universal CCBlindBar.app, signs it with the Developer ID, notarizes and staples
it, and attaches `CCBlindBar-<version>-macOS.zip` and its `.sha256`.

## License

MIT
