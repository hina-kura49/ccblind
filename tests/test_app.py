import hashlib
import io
import json
import plistlib
import zipfile

import pytest

from ccblind import app, cli

ZIP_URL = "https://example.test/CCBlindBar-9.9.9-macOS.zip"
SUM_URL = ZIP_URL + ".sha256"


def make_zip(version="9.9.9"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("CCBlindBar.app/Contents/Info.plist", plistlib.dumps({"CFBundleShortVersionString": version}))
        exe = zipfile.ZipInfo("CCBlindBar.app/Contents/MacOS/CCBlindBar")
        exe.external_attr = 0o100755 << 16
        z.writestr(exe, "#!/bin/sh\n")
    return buf.getvalue()


def release(tag="v9.9.9", with_sum=True):
    assets = [{"name": "CCBlindBar-9.9.9-macOS.zip", "browser_download_url": ZIP_URL}]
    if with_sum:
        assets.append({"name": "CCBlindBar-9.9.9-macOS.zip.sha256", "browser_download_url": SUM_URL})
    return {"tag_name": tag, "assets": assets}


class Fake:
    """A fake GitHub plus a fake user and process list."""

    def __init__(self, tmp_path, data=None, digest=None, rel=None, running=False, answer=False):
        data = make_zip() if data is None else data
        digest = digest or hashlib.sha256(data).hexdigest()
        self.urls = {
            app.LATEST_URL: json.dumps(rel or release()).encode(),
            ZIP_URL: data,
            SUM_URL: f"{digest}  CCBlindBar-9.9.9-macOS.zip\n".encode(),
        }
        self.fetched, self.opened, self.lines, self.asked = [], [], [], []
        self.is_running, self.answer, self.quit_calls = running, answer, 0
        self.system = tmp_path / "Applications"
        self.user = tmp_path / "home" / "Applications"
        self.system.mkdir()

    def fetch(self, url):
        self.fetched.append(url)
        return self.urls[url]

    def quit(self):
        self.quit_calls += 1
        self.is_running = False
        return True

    def ask(self, q):
        self.asked.append(q)
        return self.answer

    def env(self):
        return app.Env(
            fetch=self.fetch,
            running=lambda: self.is_running,
            quit=self.quit,
            ask=self.ask,
            open=self.opened.append,
            dirs=[self.system, self.user],
            out=self.lines.append,
        )


def test_installs_latest_into_applications_and_opens_it(tmp_path):
    f = Fake(tmp_path)
    assert app.main([], f.env()) == 0
    dest = f.system / "CCBlindBar.app"
    assert app.app_version(dest) == "9.9.9"
    assert (dest / "Contents/MacOS/CCBlindBar").stat().st_mode & 0o111
    assert f.opened == [dest]
    assert f.fetched == [app.LATEST_URL, ZIP_URL, SUM_URL]
    assert any("sha256 ok" in s for s in f.lines)
    assert [p.name for p in f.system.iterdir()] == ["CCBlindBar.app"]  # no temp dir left behind


def test_falls_back_to_user_applications_when_not_writable(tmp_path):
    f = Fake(tmp_path)
    f.system.chmod(0o555)
    try:
        assert app.main([], f.env()) == 0
    finally:
        f.system.chmod(0o755)
    assert (f.user / "CCBlindBar.app").exists()
    assert not (f.system / "CCBlindBar.app").exists()


def test_refuses_on_sha256_mismatch(tmp_path, capsys):
    f = Fake(tmp_path, digest="0" * 64)
    assert app.main([], f.env()) == 2
    assert "sha256 mismatch" in capsys.readouterr().err
    assert not (f.system / "CCBlindBar.app").exists()
    assert f.opened == []


def test_refuses_without_sha256_asset(tmp_path, capsys):
    f = Fake(tmp_path, rel=release(with_sum=False))
    assert app.main([], f.env()) == 2
    assert "no .sha256" in capsys.readouterr().err
    assert ZIP_URL not in f.fetched


def test_up_to_date_just_opens(tmp_path):
    f = Fake(tmp_path)
    app.main([], f.env())
    f.fetched.clear()
    f.opened.clear()
    assert app.main([], f.env()) == 0
    assert f.fetched == [app.LATEST_URL]
    assert f.opened == [f.system / "CCBlindBar.app"]


def install_old(f, version="0.0.1"):
    old = f.system / "CCBlindBar.app" / "Contents"
    old.mkdir(parents=True)
    (old / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))


def test_running_app_is_not_replaced_without_consent(tmp_path):
    f = Fake(tmp_path, running=True, answer=False)
    install_old(f)
    assert app.main([], f.env()) == 1
    assert f.asked and f.quit_calls == 0
    assert app.app_version(f.system / "CCBlindBar.app") == "0.0.1"
    assert ZIP_URL not in f.fetched
    assert any("quit CCBlindBar first" in s for s in f.lines)


def test_running_app_is_quit_then_updated(tmp_path):
    f = Fake(tmp_path, running=True, answer=True)
    install_old(f)
    assert app.main([], f.env()) == 0
    assert f.quit_calls == 1
    assert app.app_version(f.system / "CCBlindBar.app") == "9.9.9"


def test_uninstall(tmp_path):
    f = Fake(tmp_path)
    install_old(f)
    assert app.main(["--uninstall"], f.env()) == 0
    assert not (f.system / "CCBlindBar.app").exists()
    assert f.fetched == []


def test_uninstall_refuses_while_running(tmp_path):
    f = Fake(tmp_path, running=True, answer=False)
    install_old(f)
    assert app.main(["--uninstall"], f.env()) == 1
    assert (f.system / "CCBlindBar.app").exists()


def test_uninstall_when_missing(tmp_path):
    f = Fake(tmp_path)
    assert app.main(["--uninstall"], f.env()) == 0
    assert any("not installed" in s for s in f.lines)


def test_bad_args():
    assert app.main(["--nope"]) == 2


def test_cli_routes_app(monkeypatch):
    seen = []
    monkeypatch.setattr(app, "main", lambda args: seen.append(args) or 0)
    assert cli.main(["app", "--uninstall"]) == 0
    assert seen == [["--uninstall"]]


@pytest.mark.parametrize("bad", [b"not json", b"{}"])
def test_bad_release_metadata(tmp_path, bad, capsys):
    f = Fake(tmp_path)
    f.urls[app.LATEST_URL] = bad
    assert app.main([], f.env()) == 2
    assert "ccblind:" in capsys.readouterr().err
