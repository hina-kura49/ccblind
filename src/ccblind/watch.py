"""Watching every push: state, event log and the ask-the-menu-bar protocol.

Files (all plain JSON, so the menu bar app can read and write them too):

  ~/.config/ccblind/state.json          {"disabled": false, "disabled_repos": [...], "command": [...]}
  <data>/events.jsonl                   one line per checked push
  <data>/requests/<id>.json             a paused push waiting for an answer
  <data>/requests/<id>.answer           {"decision": "push" | "cancel"}, written by the app
  <data>/app.alive                      touched by the app every few seconds

<data> is ~/Library/Application Support/ccblind on macOS
(~/.local/state/ccblind elsewhere, or $CCBLIND_DATA_DIR).
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from ccblind.scan import Finding

ASK_TIMEOUT = 30.0  # seconds; no answer -> cancel
ALIVE_WITHIN = 10.0  # the app counts as running if app.alive is fresher than this
EVENTS_KEEP = 500  # events.jsonl is trimmed to the last N lines


def config_dir() -> Path:
    return Path.home() / ".config" / "ccblind"


def data_dir() -> Path:
    if env := os.environ.get("CCBLIND_DATA_DIR"):
        return Path(env)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ccblind"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "ccblind"


def requests_dir() -> Path:
    return data_dir() / "requests"


def _write_json(p: Path, data: object) -> None:
    """Write atomically, so a reader never sees half a file."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


# --- state -----------------------------------------------------------------


def state_path() -> Path:
    return config_dir() / "state.json"


def load_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> None:
    _write_json(state_path(), state)


def _norm(repo: str | Path) -> str:
    return str(Path(repo).resolve())


def is_watched(repo: str | Path, state: dict | None = None) -> bool:
    state = load_state() if state is None else state
    if state.get("disabled"):
        return False
    return _norm(repo) not in {_norm(r) for r in state.get("disabled_repos", [])}


def set_watched(on: bool, repo: str | Path | None = None) -> None:
    """Turn watching on/off globally (repo=None) or for one repository."""
    state = load_state()
    if repo is None:
        state["disabled"] = not on
    else:
        r = _norm(repo)
        repos = [x for x in state.get("disabled_repos", []) if _norm(x) != r]
        if not on:
            repos.append(r)
        state["disabled_repos"] = repos
    save_state(state)


# --- events ----------------------------------------------------------------


def events_path() -> Path:
    return data_dir() / "events.jsonl"


def now_iso() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def record_event(event: dict) -> None:
    p = events_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
        if len(lines) > EVENTS_KEEP * 2:
            tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
            tmp.write_text("\n".join(lines[-EVENTS_KEEP:]) + "\n", encoding="utf-8")
            os.replace(tmp, p)
    except OSError:
        pass


def read_events(limit: int = 20) -> list[dict]:
    try:
        lines = events_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


# --- asking the menu bar app -----------------------------------------------


def app_running() -> bool:
    try:
        return time.time() - (data_dir() / "app.alive").stat().st_mtime < ALIVE_WITHIN
    except OSError:
        return False


def ask_app(info: dict, findings: list[Finding], timeout: float = ASK_TIMEOUT, poll: float = 0.2) -> str:
    """Write a request and wait for the app's answer.

    Returns "push", "cancel" or "timeout". The request is always removed afterwards,
    which is how the app knows to close its panel.
    """
    rid = uuid.uuid4().hex
    d = requests_dir()
    req, ans = d / f"{rid}.json", d / f"{rid}.answer"
    _write_json(
        req,
        {
            **info,
            "id": rid,
            "pid": os.getpid(),
            "time": now_iso(),
            "expires": time.time() + timeout,
            "findings": [asdict(f) for f in findings],
        },
    )
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if ans.exists():
                try:
                    decision = json.loads(ans.read_text(encoding="utf-8")).get("decision")
                except (OSError, ValueError):
                    decision = None  # half-written; try again
                if decision in ("push", "cancel"):
                    return decision
            time.sleep(poll)
        return "timeout"
    finally:
        for p in (req, ans):
            try:
                p.unlink()
            except OSError:
                pass


def ask_tty(prompt: str, timeout: float = ASK_TIMEOUT) -> str | None:
    """Ask y/N on the controlling terminal. None when there is no terminal."""
    import select

    try:
        fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        return None
    try:
        os.write(fd, prompt.encode())
        line = b""
        deadline = time.monotonic() + timeout
        while not line.endswith(b"\n"):
            left = deadline - time.monotonic()
            ready, _, _ = select.select([fd], [], [], max(left, 0))
            if not ready:
                os.write(fd, b"\n")
                return "timeout"
            chunk = os.read(fd, 256)
            if not chunk:
                break
            line += chunk
    except OSError:
        return None
    finally:
        os.close(fd)
    answer = line.decode(errors="replace").strip().lower()
    return "push" if answer in ("y", "yes") else "cancel"
