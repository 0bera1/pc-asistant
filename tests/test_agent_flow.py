from unittest.mock import Mock
import pytest
from app import actions, vision
from app.agent import Agent
from app.brain import Action
from app.config import load_config


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setattr(vision, "capture", Mock(return_value=vision.CaptureResult(b"jpg", {})))
    monkeypatch.setattr(actions, "execute", Mock(side_effect=AssertionError("unexpected input")))
    monkeypatch.setattr(actions, "get_active_window_title", lambda: "test")
    return Agent(load_config(), Mock(), speaker=Mock(), log_to_file=False)


def test_cancel_during_inference(agent):
    def decide(**kwargs):
        agent.stop()
        return Action("open_app", {"app": "calc"})
    agent.brain.next_action.side_effect = decide
    assert agent.run("Ekrandaki düğmeye tıkla")["stopped"]
    actions.execute.assert_not_called()


def test_deny(agent):
    agent.brain.next_action.return_value = Action("delete_file", {"path": "sample"})
    agent.callbacks.on_confirm = Mock(return_value=False)
    assert agent.run("Örnek dosyayı bul ve kaldır")["stopped"]
    agent.callbacks.on_confirm.assert_called_once()
    actions.execute.assert_not_called()
    agent.brain.next_action.assert_called_once()


def test_muted(agent):
    agent.callbacks.muted = True
    agent.callbacks.on_say = Mock()
    agent.brain.next_action.return_value = Action("done", say="Merhaba")
    assert agent.run("Not Defteri aç ve merhaba yaz")["ok"]
    agent.callbacks.on_say.assert_called_once_with("Merhaba")
    agent.speaker.speak.assert_not_called()


def test_browser_scheme():
    action = {"action": "open_browser", "params": {"browser": "edge", "url": "file:///example"}}
    assert not actions.execute(action, confirmed=True).ok


@pytest.mark.parametrize("task,params", [
    ("HESAP MAKİNESİNİ AÇ!", {"app": "calc"}),
    ("Lütfen Not Defteri’ni aç.", {"app": "notepad"}),
    ("Paint'i aç", {"app": "mspaint"}),
    ("Dosya gezginini başlat", {"app": "explorer"}),
    ("Sayfayı aşağı kaydır.", {"amount": -5}),
    ("Yukarı kaydır", {"amount": 5}),
])
def test_direct(agent, task, params):
    actions.execute.side_effect = None
    actions.execute.return_value = {"ok": True, "detail": "test"}
    result = agent.run(task)
    assert result["ok"] and result["steps"] == 1
    actions.execute.assert_called_once()
    assert actions.execute.call_args.args[0]["params"] == params
    assert not agent.brain.mock_calls
    vision.capture.assert_not_called()


def test_browser_still_requires_consent(agent):
    agent.cfg.safety.auto_explicit = False
    agent.callbacks.on_confirm = Mock(return_value=False)
    assert agent.run("Chrome’u aç")["stopped"]
    agent.callbacks.on_confirm.assert_called_once()
    actions.execute.assert_not_called()
    assert not agent.brain.mock_calls


def test_direct_allowlist(agent):
    agent.safety.allowed_apps = []
    assert agent.run("Hesap makinesini aç")["stopped"]
    actions.execute.assert_not_called()


@pytest.mark.parametrize("task", ["Not Defteri aç ve merhaba yaz", "Paint açma", "Dosyayı sil"])
def test_no_partial_match(task):
    from app.quick import quick_action
    assert quick_action(task) is None


def test_end_of_speech(monkeypatch):
    from app import stt
    rec = stt.Recorder(auto_stop_silence_s=load_config().stt.auto_stop_silence_s)
    rec._recording = True
    rec._last_voice_at = 1
    monkeypatch.setattr(stt.time, "monotonic", lambda: 2)
    assert not rec.should_auto_stop()
    rec._voice_seen = True
    assert rec.should_auto_stop()
    monkeypatch.setattr(stt.time, "monotonic", lambda: 1.85)
    assert not rec.should_auto_stop()
