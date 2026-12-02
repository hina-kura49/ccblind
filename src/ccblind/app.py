"""`ccblind app`: install, update or remove the CCBlindBar menu bar app from GitHub Releases."""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ccblind import __version__

LATEST_URL = "https://api.github.com/repos/hina-kura49/ccblind/releases/latest"
RELEASES_PAGE = "https://github.com/hina-kura49/ccblind/releases/latest"
APP_NAME = "CCBlindBar.app"
BUNDLE_ID = "io.github.hina-kura49.ccblind.bar"


class AppError(Exception):
    pass


def http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"ccblind/{__version__}"})
    if url.startswith("https://api.github.com/"):
        req.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def is_running() -> bool:
    return subprocess.run(["pgrep", "-x", "CCBlindBar"], check=False, capture_output=True).returncode == 0


def quit_app() -> bool:
    """Ask the app to quit and wait up to 10 seconds for it to go away."""
    subprocess.run(["osascript", "-e", f'quit app id "{BUNDLE_ID}"'], check=False, capture_output=True)
    for _ in range(20):
        if not is_running():
            return True
        time.sleep(0.5)
    return False


def ask(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def open_app(path: Path) -> None:
    subprocess.run(["open", str(path)], check=False)


@dataclass
class Env:
    """Everything that touches the network, processes or the user, so tests can replace it."""

    fetch: Callable[[str], bytes] = http_get
    running: Callable[[], bool] = is_running
    quit: Callable[[], bool] = quit_app
    ask: Callable[[str], bool] = ask
    open: Callable[[Path], None] = open_app
    dirs: list[Path] = field(default_factory=lambda: [Path("/Applications"), Path.home() / "Applications"])
    out: Callable[[str], None] = lambda s: print(s, file=sys.stderr)


def installed(env: Env) -> Path | None:
    for d in env.dirs:
        if (d / APP_NAME).exists():
            return d / APP_NAME
    return None


def app_version(app: Path) -> str | None:
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            return plistlib.load(f).get("CFBundleShortVersionString")
    except (OSError, plistlib.InvalidFileException):
        return None


def target_dir(env: Env) -> Path:
    """Where an existing copy lives, else the first writable directory (creating ~/Applications if needed)."""
    current = installed(env)
    if current:
        return current.parent
    for d in env.dirs:
        if d.is_dir() and os.access(d, os.W_OK):
            return d
    d = env.dirs[-1]
    d.mkdir(parents=True, exist_ok=True)
    return d


def stop_running(env: Env) -> bool:
    """True when the app isn't running (anymore). Never replaces or deletes a running app."""
    if not env.running():
        return True
    if not env.ask("ccblind: CCBlindBar is running. Quit it now?"):
        env.out("ccblind: quit CCBlindBar first (menu bar icon > Quit), then run this again")
        return False
    env.out("ccblind: quitting CCBlindBar")
    if env.quit():
        return True
    env.out("ccblind: CCBlindBar did not quit; quit it from the menu bar and run this again")
    return False


def pick_assets(release: dict) -> tuple[str, dict, dict]:
    assets = {a.get("name", ""): a for a in release.get("assets", [])}
    zips = [n for n in assets if n.startswith("CCBlindBar-") and n.endswith("-macOS.zip")]
    if not zips:
        raise AppError(f"the latest release has no CCBlindBar zip; download it from {RELEASES_PAGE}")
    name = zips[0]
    if name + ".sha256" not in assets:
        raise AppError(f"{name} has no .sha256 next to it in the release, refusing to install it")
    return name, assets[name], assets[name + ".sha256"]


def unzip(archive: Path, dest: Path) -> None:
    if shutil.which("ditto"):
        subprocess.run(["ditto", "-x", "-k", str(archive), str(dest)], check=True)
        return
    with zipfile.ZipFile(archive) as z:  # fallback, keeps the executable bit
        for info in z.infolist():
            path = Path(z.extract(info, dest))
            mode = info.external_attr >> 16
            if mode and not info.is_dir():
                path.chmod(mode & 0o777)


def install(env: Env) -> int:
    env.out(f"ccblind: looking up the latest release ({LATEST_URL})")
    try:
        release = json.loads(env.fetch(LATEST_URL))
    except (OSError, ValueError) as e:
        raise AppError(f"could not read the latest release: {e}") from e
    name, zip_asset, sum_asset = pick_assets(release)
    tag = release.get("tag_name", "?")
    latest = tag.removeprefix("v")

    current = installed(env)
    if current and app_version(current) == latest:
        env.out(f"ccblind: {current} is already {latest}, opening it")
        env.open(current)
        return 0
    if not stop_running(env):  # never replace a running copy, and don't start a second one
        return 1

    env.out(f"ccblind: downloading {name} ({tag})")
    try:
        data = env.fetch(zip_asset["browser_download_url"])
        want = env.fetch(sum_asset["browser_download_url"]).decode().split()[0].lower()
    except (OSError, KeyError, IndexError, UnicodeDecodeError) as e:
        raise AppError(f"download failed: {e}") from e
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise AppError(f"sha256 mismatch for {name} (expected {want}, got {got}), not installing")
    env.out(f"ccblind: sha256 ok ({got})")

    dest_dir = target_dir(env)
    dest = dest_dir / APP_NAME
    with tempfile.TemporaryDirectory(dir=dest_dir, prefix=".ccblind-") as tmp:
        archive = Path(tmp) / name
        archive.write_bytes(data)
        unpacked = Path(tmp) / "app"
        unpacked.mkdir()
        unzip(archive, unpacked)
        new = unpacked / APP_NAME
        if not (new / "Contents" / "Info.plist").exists():
            raise AppError(f"{name} does not contain {APP_NAME}")
        if dest.exists():
            env.out(f"ccblind: replacing {dest} ({app_version(dest) or 'unknown version'})")
            shutil.rmtree(dest)
        new.rename(dest)
    env.out(f"ccblind: installed {dest} ({latest})")
    env.out("ccblind: opening it. Turn on 'Open at Login' in its menu to keep it running.")
    env.open(dest)
    return 0


def uninstall(env: Env) -> int:
    found = [d / APP_NAME for d in env.dirs if (d / APP_NAME).exists()]
    if not found:
        env.out("ccblind: CCBlindBar.app is not installed in " + " or ".join(str(d) for d in env.dirs))
        return 0
    if not stop_running(env):
        return 1
    for app in found:
        shutil.rmtree(app)
        env.out(f"ccblind: removed {app}")
    env.out("ccblind: the push hooks stay; remove them with `ccblind uninstall --global`")
    return 0


def main(args: list[str], env: Env | None = None) -> int:
    if args not in ([], ["--uninstall"]):
        print("usage: ccblind app [--uninstall]", file=sys.stderr)
        return 2
    if env is None:
        if sys.platform != "darwin":
            print("ccblind: the menu bar app is for macOS only", file=sys.stderr)
            return 2
        env = Env()
    try:
        return uninstall(env) if args else install(env)
    except (AppError, OSError, subprocess.CalledProcessError) as e:
        print(f"ccblind: {e}", file=sys.stderr)
        return 2
