from unittest.mock import Mock
import pytest
from app import actions, vision
from app.agent import Agent
from app.config import load_config
from app.quick import route_task


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(vision, "capture", Mock(side_effect=AssertionError("screen")))
    monkeypatch.setattr(actions, "execute", Mock(side_effect=AssertionError("input")))
    monkeypatch.setattr(actions, "get_active_window_title", lambda: "test")
    brain = Mock()
    brain.converse.return_value = "Yanıt"
    return Agent(load_config(), brain, log_to_file=False)


@pytest.mark.parametrize("task", ["Nasılsın?", "Senin modelini değiştirmek bana ne katkı sağlar?",
                                  "Bugün çok yoruldum", "Nasıl dosya açabilirim?"])
def test_talk(client, task):
    assert client.run(task)["summary"] == "Yanıt"
    client.brain.converse.assert_called_once()
    vision.capture.assert_not_called()
    actions.execute.assert_not_called()


def test_memory(client):
    for _ in range(6):
        client.run("Merhaba")
    assert len(client.dialogue) == 8
    assert client.run("Kendini reset at.")["ok"]
    assert client.dialogue == []


@pytest.mark.parametrize("task", ["Kitap sitesini aç.", "Bilgisayarı kapatma etkinin var mı?",
                                  "Bilinmeyen sitesini aç."])
def test_no_click(client,task):
    assert client.run(task)["ok"]
    vision.capture.assert_not_called()
    actions.execute.assert_not_called()


@pytest.mark.parametrize("task,url", [
    ("Sıfır bera bir gitap hesabına gir.", "https://github.com/0bera1"),
    ("GitHub hesabı aç.", "https://github.com/signup"),
    ("GitHub sitesini aç.", "https://github.com/"),
    ("google.com aç", "https://google.com"),
    ("İzmir-Tire hava durumunu aç.", "https://www.google.com/search?q=izmir+tire+hava+durumu"),
    ("İzmir torbalı hava durumunu aç.", "https://www.google.com/search?q=izmir+torbal%C4%B1+hava+durumu"),
])
def test_browser(client,task,url):
    client.cfg.safety.auto_explicit = False
    assert route_task(task).params["url"] == url
    client.callbacks.on_confirm = Mock(return_value=False)
    assert client.run(task)["stopped"]
    client.callbacks.on_confirm.assert_called_once()
    actions.execute.assert_not_called()
    client.callbacks.on_confirm.return_value = True
    actions.execute.side_effect = None
    actions.execute.return_value = {"ok":True, "detail":"test"}
    assert client.run(task)["steps"] == 1
    actions.execute.assert_called_once()
    vision.capture.assert_not_called()
