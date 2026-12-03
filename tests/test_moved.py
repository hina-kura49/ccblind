from ccblind import cli


def test_moved_hint_once_on_stderr(monkeypatch, capsys):
    monkeypatch.delenv("CCBLIND_NO_MOVED_HINT")
    monkeypatch.setattr(cli.app, "main", lambda rest: 0)
    assert cli.main(["app"]) == 0
    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("agent-door") >= 1
    assert err.strip() == cli.MOVED_HINT
    assert err.count("\n") == 1


def test_moved_hint_can_be_hidden(monkeypatch, capsys):
    monkeypatch.setattr(cli.app, "main", lambda rest: 0)
    assert cli.main(["app"]) == 0
    assert capsys.readouterr().err == ""
