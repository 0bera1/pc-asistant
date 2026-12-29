from unittest.mock import Mock
import pytest
from app import actions, vision
from app.agent import Agent
from app.config import load_config
from app.quick import quick_action
from app.brain import Action


@pytest.mark.parametrize("text, name", [
    ("Defterin aç", "open_app"),
    ("Not defterindeki yazıları sil ve örnek yaz.", "replace_note"),
    ("Google Chrome aç.", "open_browser"),
    ("Masa üstünde yeni bir not dosyası oluştur ve ismine yeni koy.", "desktop_note"),
    ("Bu not dosyasını göremiyorum.", "find_note"),
    ("Google'da İzmir hava durumunu aradı.", "open_browser"),
    ("Ekranımda ne görüyorsun söyle.", "describe_screen"),
    ("ChatGPT sayfasını aşağıya kaydır.", "scroll"),
    ("Şimdi yukarı kaydır.", "scroll"),
])
def test_routes(text, name):
    assert quick_action(text).action == name


def test_pointer(monkeypatch):
    pg, pointer = Mock(), Mock()
    monkeypatch.setattr(actions, "_pg", lambda: pg)
    monkeypatch.setattr(actions, "screen_size", lambda: (1920,1080))
    r = actions.execute(Action("click", {"x":90,"y":60}), {"scale":1.5,"pointer":pointer})
    assert r.ok
    pointer.assert_called_once_with("click",135,90)
    pg.click.assert_called_once_with(135,90)


def test_read_only(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(actions, "execute", fake)
    monkeypatch.setattr(vision,"capture",Mock(return_value=vision.CaptureResult(b"jpg", {})))
    brain = Mock()
    brain.describe_screen.return_value = "Test"
    agent = Agent(load_config(),brain,log_to_file=False)
    assert agent.run("Ekranımda ne görüyorsun söyle.")["summary"] == "Test"
    brain.next_action.assert_not_called()
    fake.assert_not_called()


def test_no_overwrite(tmp_path,monkeypatch):
    path = tmp_path / "yeni.txt"
    monkeypatch.setattr(actions.targets, "note_path", lambda name:path)
    monkeypatch.setattr(actions, "_pg", Mock())
    cmd = Action("desktop_note", {"name":"yeni"})
    assert not actions.execute(cmd, {"direct":True}).ok
    assert not path.exists()
    assert actions.execute(cmd, {"direct":True},confirmed=True).ok
    path.write_text("test")
    assert not actions.execute(cmd, {"direct":True},confirmed=True).ok
    assert path.read_text()=="test"


def test_scroll_limit(monkeypatch):
    pg = Mock()
    monkeypatch.setattr(actions,"_pg",lambda:pg)
    for n in (-1300, 700):
        actions.execute(Action("scroll", {"amount":n}))
    limit = 960 if actions.sys.platform == "win32" else 8
    assert [c.args[0] for c in pg.scroll.call_args_list] == [-limit, limit]


def test_preview_denied(monkeypatch):
    monkeypatch.setattr(actions.targets, "editor", lambda:(1,"test"))
    monkeypatch.setattr(actions, "get_active_window_title", lambda:"test")
    monkeypatch.setattr(actions, "execute", Mock())
    agent = Agent(load_config(),Mock(),log_to_file=False)
    agent.cfg.safety.auto_explicit = False
    agent.callbacks.on_confirm = Mock(return_value=False)
    assert agent.run("Not defterindeki yazıları sil ve örnek yaz.")["stopped"]
    agent.callbacks.on_confirm.assert_called_once()
    actions.execute.assert_not_called()


@pytest.mark.parametrize("text,name", [
    ("İndirlenler aç.", "open_folder"),
    ("İndirilenler klasörünü aç.", "open_folder"),
    ("Masa üstüne gel.", "show_desktop"),
    ("Benimle konuşabilir misin?", "chat"),
])
def test_new_commands(text, name, monkeypatch):
    assert quick_action(text).action == name
    monkeypatch.setattr(actions, "execute", Mock(return_value={"ok": True, "detail": "test"}))
    monkeypatch.setattr(actions, "get_active_window_title", lambda: "test")
    monkeypatch.setattr(vision, "capture", Mock(side_effect=AssertionError("unexpected capture")))
    brain = Mock()
    agent = Agent(load_config(), brain, log_to_file=False)
    assert agent.run(text)["ok"]
    assert not brain.mock_calls
    vision.capture.assert_not_called()
    assert actions.execute.call_count == (0 if name == "chat" else 1)


def test_folder_denied(monkeypatch):
    monkeypatch.setattr(actions, "get_active_window_title", lambda: "test")
    monkeypatch.setattr(actions, "execute", Mock())
    agent = Agent(load_config(), Mock(), log_to_file=False)
    agent.safety.allowed_apps = []
    assert agent.run("İndirilenler klasörünü aç")["stopped"]
    actions.execute.assert_not_called()


def test_ambiguous_replacement(monkeypatch):
    monkeypatch.setattr(actions, "execute", Mock())
    brain = Mock()
    agent = Agent(load_config(), brain, log_to_file=False)
    assert agent.run("Not Defterindeki Yazıları Silvana Berbera Yaz.")["stopped"]
    assert not brain.mock_calls
    actions.execute.assert_not_called()
