from unittest.mock import Mock
import pytest
from app import actions, installed, vision
from app.agent import Agent
from app.config import load_config
from app.quick import route_task


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(actions, "_pg", Mock())
    monkeypatch.setattr(actions, "get_active_window_title", lambda: "test")
    monkeypatch.setattr(vision, "capture", Mock(side_effect=AssertionError("screen")))
    agent = Agent(load_config(), Mock(), log_to_file=False)
    agent.callbacks.on_confirm = Mock(return_value=False)
    return agent


@pytest.mark.parametrize("command,name", [
    ("Görev çubuğundaki terminali aç.", "terminal"),
    ("Open Kodachi.", "opencode"),
    ("OpenCode'u aç", "opencode"),
    ("Spotify uygulamasını aç", "spotify"),
    ("Visual Studio Code aç", "visual studio code"),
])
def test_app(app,command,name,monkeypatch):
    launch = Mock(return_value=name)
    monkeypatch.setattr(installed,"launch",launch)
    assert app.run(command)["ok"]
    launch.assert_called_once_with(name)
    app.callbacks.on_confirm.assert_not_called()
    vision.capture.assert_not_called()


def test_unknown(app,monkeypatch):
    monkeypatch.setattr(installed,"catalog",lambda:[("Terminal","TerminalID")])
    assert not app.run("Olmayan uygulama aç")["ok"]
    vision.capture.assert_not_called()


def test_files(app,tmp_path):
    src, dst, end = (tmp_path / n for n in ["örnek 1.txt","örnek 2.txt","örnek 3.txt"])
    src.write_text("test")
    assert app.run(f'"{src}" "{dst}" kopyala')["ok"] and dst.read_text()=="test"
    assert app.run(f'"{dst}" "{end}" taşı')["ok"] and not dst.exists()
    assert app.run(f'"{end}" dosyasını sil')["ok"] and not end.exists()
    assert src.read_text()=="test"
    app.callbacks.on_confirm.assert_not_called()


def test_no_guess(app,monkeypatch):
    monkeypatch.setattr(actions,"execute",Mock())
    for invalid in ("bunu sil", "şu dosyayı sil", r"C:\test\*.txt sil",r"C:\a\..\b sil"):
        assert route_task(invalid).action == "reply"
        app.run(invalid)
    actions.execute.assert_not_called()


def test_browser_auto(app,monkeypatch):
    monkeypatch.setattr(actions,"execute",Mock(return_value={"ok":True,"detail":"test"}))
    assert app.run("Chrome aç")["ok"]
    assert actions.execute.call_args.kwargs["confirmed"]
    app.callbacks.on_confirm.assert_not_called()


def test_disabled(app,tmp_path):
    p = tmp_path / "keep.txt"
    p.write_text("test")
    app.cfg.safety.auto_explicit = False
    assert not app.run(f'"{p}" sil')["ok"]
    assert p.exists()
    app.callbacks.on_confirm.assert_called_once()


def test_hotkey():
    assert route_task("Ctrl+S bas").params == {"keys":["ctrl","s"]}


def test_desktop_file():
    from app.windows_targets import note_path
    task = route_task("Masaüstündeki deneme.txt dosyasını sil")
    assert task.action == "delete_file"
    assert task.params["path"] == str(note_path("deneme"))
