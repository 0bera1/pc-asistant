"""Ajan döngüsü: görev -> ekran görüntüsü -> Gemma -> güvenlik -> PyAutoGUI eylemi."""
from __future__ import annotations

import base64
import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from app import actions, vision, research
from app.brain import BrainError
from app.config import resolve_path
from app.safety import Safety
from app.quick import route_task

STATE_IDLE = "BOŞTA"
STATE_THINKING = "DÜŞÜNÜYOR"
STATE_CONFIRM = "ONAY_BEKLEME"
STATE_EXECUTING = "UYGULUYOR"
STATE_SPEAKING = "KONUŞUYOR"
STATE_STOPPED = "DURDURULDU"
STATE_ERROR = "HATA"


def format_action_result(action: dict, result: dict) -> str:
    name = action.get("action", "?")
    params = action.get("params", {}) or {}
    try:
        ptext = json.dumps(params, ensure_ascii=False)
    except Exception:
        ptext = str(params)
    if len(ptext) > 90:
        ptext = ptext[:87] + "..."
    ok = "başarılı" if result.get("ok") else "başarısız"
    detail = str(result.get("detail", ""))
    if len(detail) > 140:
        detail = detail[:137] + "..."
    return f"{name}({ptext}) -> {ok}: {detail}"


@dataclass
class AgentCallbacks:
    on_status: Callable[[str, str], None] | None = None
    on_transcript: Callable[[str], None] | None = None
    on_action: Callable[[dict, dict], None] | None = None
    on_confirm: Callable[[dict, str], bool] | None = None
    on_say: Callable[[str], None] | None = None


@dataclass
class AgentLogEntry:
    ts: str
    task: str
    step: int
    model: str
    raw_response: str
    action: dict | None
    decision: str | None
    reason: str | None
    confirmed: bool | None
    result: dict | None
    duration_ms: float

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "task": self.task,
            "step": self.step,
            "model": self.model,
            "raw_response": self.raw_response,
            "action": self.action,
            "decision": self.decision,
            "reason": self.reason,
            "confirmed": self.confirmed,
            "result": self.result,
            "duration_ms": self.duration_ms,
        }


class Agent:
    """Görev döngüsünü yönetir; UI/CLI ile geri çağrılar üzerinden konuşur."""

    def __init__(
        self,
        cfg,
        brain,
        speaker=None,
        callbacks: AgentCallbacks | None = None,
        log_to_file: bool = True,
    ):
        self.cfg = cfg
        self.brain = brain
        self.speaker = speaker
        self.callbacks = callbacks or AgentCallbacks()
        self.safety = Safety(cfg)
        self.allowed_apps = list(cfg.safety.allowed_apps)

        self.max_steps = int(cfg.agent.max_steps)
        self.step_timeout_s = float(cfg.agent.step_timeout_s)
        self.total_timeout_s = float(cfg.agent.total_timeout_s)

        self.stop_event = threading.Event()
        self.state = STATE_IDLE
        self.current_task = ""
        self.last_note = None
        self.dialogue = []
        self.step = 0
        self.start_time: float | None = None
        self.history: list[dict] = []
        self.log_path: Path | None = None
        self._log_lock = threading.Lock()
        self.log_to_file = log_to_file

    # ----- Durum Bildirimleri -----
    def _status(self, state: str, text: str = "") -> None:
        self.state = state
        cb = self.callbacks.on_status
        if cb:
            try:
                cb(state, text)
            except Exception:
                pass

    def _say(self, text: str) -> None:
        cb = self.callbacks.on_say
        if cb:
            try:
                cb(text)
            except Exception:
                pass
        if self.speaker and not getattr(self.callbacks, "muted", False):
            self.speaker.speak(text)

    def _action(self, action: dict, result: dict) -> None:
        cb = self.callbacks.on_action
        if cb:
            try:
                cb(action, result)
            except Exception:
                pass

    def _confirm(self, action: dict, reason: str) -> bool:
        cb = self.callbacks.on_confirm
        if not cb:
            return False
        try:
            return bool(cb(action, reason))
        except Exception:
            return False

    # ----- Günlükleme -----
    def _ensure_log(self) -> None:
        if not self.log_to_file:
            return
        if self.log_path is None:
            log_dir = resolve_path(self.cfg.logging.dir)
            log_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d")
            self.log_path = log_dir / f"agent-{stamp}.jsonl"

    def _log(self, task: str, step: int, raw: str, action: dict | None,
             decision: str | None, reason: str | None, confirmed: bool | None,
             result: dict | None, duration_ms: float) -> None:
        self._ensure_log()
        entry = AgentLogEntry(
            ts=datetime.now().isoformat(timespec="milliseconds"),
            task=task,
            step=step,
            model="yerel" if raw == "[yerel]" else str(self.brain.model),
            raw_response=raw,
            action=action,
            decision=decision,
            reason=reason,
            confirmed=confirmed,
            result=result,
            duration_ms=duration_ms,
        )
        line = json.dumps(entry.to_dict(), ensure_ascii=False)
        if self.log_to_file and self.log_path is not None:
            with self._log_lock:
                try:
                    with self.log_path.open("a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except Exception:
                    pass

    # ----- Döngü -----
    def _research(self, query):
        def report(stage, detail):
            if self.stop_event.is_set():
                return
            self._status(STATE_THINKING, stage)
            self._action({"action":"research", "params":{"stage":stage}},
                         {"ok":True, "detail":detail})

        def show(url):
            act = {"action":"open_browser", "params":{"browser":"chrome", "url":url}}
            decision, reason = self.safety.check(act, {})
            if decision == "block" or (decision == "confirm" and not self.cfg.safety.auto_explicit
                                      and not self._confirm(act, reason)):
                raise InterruptedError("Web adresi açılmadı.")
            if self.stop_event.is_set():
                raise InterruptedError()
            result = actions.execute(act, {"direct":True}, confirmed=True)
            if not result.ok:
                raise RuntimeError(result.detail)
            self.step += 1

        def summarize(topic, pages):
            callback = getattr(self.callbacks, "on_research_token", None)
            def emit(token):
                if self.stop_event.is_set():
                    raise InterruptedError()
                if callback:
                    callback(token)
            return self.brain.summarize_sources(topic, pages, emit=emit)

        answer, sources = research.run(query, show, report, summarize,
                                       self.stop_event, self.start_time + self.total_timeout_s)
        self.dialogue.extend([{"role":"user","content":query},{"role":"assistant","content":answer}])
        self.dialogue = self.dialogue[-8:]
        return answer, sources

    def run(self, task: str, *, cancelled=None) -> dict:
        """Tek bir görevi çalıştırır; sonuç özetini döndürür."""
        if cancelled is None:
            self.stop_event.clear()
        else:
            self.stop_event = cancelled
        self.state = STATE_IDLE
        self.current_task = task
        self.step = 0
        self.history = []
        self.start_time = time.monotonic()
        self._status(STATE_IDLE, "Hazır")

        result_summary = {
            "task": task,
            "ok": False,
            "steps": 0,
            "duration_ms": 0.0,
            "summary": "",
            "stopped": False,
        }

        try:
            direct = route_task(task)
            if direct and direct.action == "research":
                try:
                    answer, sources = self._research(direct.params["query"])
                except InterruptedError:
                    self._status(STATE_STOPPED, "Araştırma durduruldu")
                    result_summary.update(stopped=True, summary="Araştırma durduruldu")
                    return result_summary
                if not self.stop_event.is_set():
                    if getattr(self.callbacks, "on_research_token", None):
                        self.callbacks.on_research_token("\n")
                        if self.speaker and not getattr(self.callbacks, "muted", False):
                            self.speaker.speak(answer)
                    else:
                        self._say(answer)
                    self._status(STATE_IDLE, "Araştırma tamamlandı")
                    result_summary.update(ok=True, summary=answer, sources=[s["url"] for s in sources])
                return result_summary
            if direct and direct.action in ("describe_screen", "find_note", "chat", "clarify_note", "reply", "conversation", "reset_session"):
                if self.stop_event.is_set():
                    return result_summary
                if direct.action == "clarify_note":
                    note = "Metin değişikliği anlaşılmadı. Komutu düzeltip Metni çalıştır düğmesine basın."
                    self._status(STATE_STOPPED, note)
                    self._say(note)
                    result_summary.update(stopped=True, summary=note)
                    return result_summary
                if direct.action == "reset_session":
                    self.dialogue.clear()
                    self.last_note = None
                    self.safety.reset()
                    answer = "Sohbet hafızamı sıfırladım. Dosyaların ve ayarların değişmedi."
                elif direct.action == "reply":
                    answer = direct.say
                elif direct.action == "conversation":
                    self._status(STATE_THINKING, "Yanıt hazırlanıyor...")
                    answer = self.brain.converse(task, self.dialogue)
                    if not self.stop_event.is_set():
                        self.dialogue.extend([{"role": "user", "content": task},
                                              {"role": "assistant", "content": answer}])
                        self.dialogue = self.dialogue[-8:]
                elif direct.action == "chat":
                    answer = "Tabii, konuşabiliriz. Bugün nelerden bahsetmek istersin?"
                elif direct.action == "describe_screen":
                    self._status(STATE_THINKING, "Ekran inceleniyor...")
                    answer = self.brain.describe_screen(vision.capture(self.cfg, grid=False).jpeg_bytes)
                else:
                    answer = (f"Son oluşturduğum not: {self.last_note}" if self.last_note and Path(self.last_note).is_file()
                              else "Bu oturumda oluşturduğum bir not bulamadım.")
                if not self.stop_event.is_set():
                    self._say(answer)
                    self._status(STATE_IDLE, "Hazır")
                    result_summary.update(ok=True, summary=answer)
                return result_summary
            if direct is None and not self.brain.check_ollama():
                self._status(STATE_ERROR, "Ollama çalışmıyor")
                self._say("Ollama çalışmıyor. Lütfen Ollama uygulamasını açın.")
                return result_summary
            if direct is None and not self.brain.check_model():
                self._status(STATE_ERROR, "Model bulunamadı")
                self._say(f"Model bulunamadı: ollama pull {self.cfg.ollama.model}")
                return result_summary

            while not self.stop_event.is_set():
                # Sınır kontrolleri
                if self.step >= self.max_steps:
                    self._status(STATE_STOPPED, "Adım sınırına ulaşıldı")
                    self._say("Adım sınırına ulaşıldı, görev durduruldu.")
                    result_summary["stopped"] = True
                    result_summary["summary"] = "Adım sınırına ulaşıldı"
                    break
                if self.start_time is not None:
                    elapsed = time.monotonic() - self.start_time
                    if elapsed > self.total_timeout_s:
                        self._status(STATE_STOPPED, "Toplam süre sınırına ulaşıldı")
                        self._say("Toplam süre sınırına ulaşıldı, görev durduruldu.")
                        result_summary["stopped"] = True
                        result_summary["summary"] = "Toplam süre sınırına ulaşıldı"
                        break

                if direct is not None:
                    t_dec = time.monotonic()
                    action = direct
                    action.raw = "[yerel]"
                    meta = {"direct": True}
                else:
                    # Gözlem
                    try:
                        cap = vision.capture(self.cfg)
                    except Exception as exc:
                        self._status(STATE_ERROR, f"Ekran görüntüsü hatası: {exc}")
                        self._say("Ekran görüntüsü alınamadı.")
                        break
                    meta = cap.meta
                    if self.cfg.logging.keep_screenshots:
                        try:
                            log_dir = resolve_path(self.cfg.logging.dir)
                            log_dir.mkdir(parents=True, exist_ok=True)
                            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
                            (log_dir / f"step-{self.step:02d}-{stamp}.jpg").write_bytes(cap.jpeg_bytes)
                        except Exception:
                            pass

                    self._status(STATE_THINKING, "Gemma'ye soruluyor...")
                    t_dec = time.monotonic()

                    try:
                        action = self.brain.next_action(
                            task=self.current_task,
                            jpeg_b64=base64.b64encode(cap.jpeg_bytes).decode("ascii"),
                            history=self.history,
                        )
                    except BrainError as exc:
                        self._status(STATE_ERROR, str(exc))
                        self._say(str(exc))
                        break

                duration_ms = (time.monotonic() - t_dec) * 1000

                if self.stop_event.is_set():
                    break
                if (duration_ms > self.step_timeout_s * 1000 or
                        time.monotonic() - self.start_time > self.total_timeout_s):
                    result_summary.update(stopped=True, summary="Süre sınırı aşıldı")
                    self._status(STATE_STOPPED, result_summary["summary"])
                    break
                # done / ask_user
                if action.action == "done":
                    self._log(task, self.step, action.raw, action.to_dict(), "allow", "done", None,
                              {"ok": True, "detail": action.say}, duration_ms)
                    self._status(STATE_SPEAKING, action.say or "Görev tamamlandı.")
                    self._say(action.say or "Görev tamamlandı.")
                    result_summary["ok"] = True
                    result_summary["summary"] = action.say or "Görev tamamlandı."
                    break
                if action.action == "ask_user":
                    self._log(task, self.step, action.raw, action.to_dict(), "allow", "ask_user", None,
                              {"ok": True, "detail": action.say}, duration_ms)
                    self._status(STATE_SPEAKING, action.say or "Komutu anlayamadım.")
                    self._say(action.say or "Komutu anlayamadım, farklı bir şekilde söyler misiniz?")
                    break

                if direct is None:
                    repeated = any(h["action"] == action.action and h["params"] == action.params for h in self.history)
                    if (repeated and action.action not in ("wait", "key")) or (
                        action.action in ("scroll", "ocr_read") and any(h["action"] == action.action for h in self.history)
                    ):
                        result_summary.update(stopped=True, summary="Tekrar eden işlem durduruldu.")
                        self._status(STATE_STOPPED, result_summary["summary"])
                        self._say(result_summary["summary"])
                        break
                if action.action == "scroll":
                    action.params["amount"] = max(-8, min(8, int(action.params["amount"])))
                meta["pointer"] = getattr(self.callbacks, "on_pointer", None)
                meta["cancel"] = self.stop_event
                # Güvenlik kontrolü
                context = {
                    "active_window": actions.get_active_window_title(),
                    "allowed_apps": self.allowed_apps,
                    "screen": [meta.get("orig_width", 0), meta.get("orig_height", 0)],
                    "meta": meta,
                    "history": self.history,
                }
                decision, reason = self.safety.check(action.to_dict(), context)
                if action.action == "open_app" and decision != "block":
                    meta["registered_app"] = str(action.params["app"]).strip().lower()
                if decision == "confirm" and action.action == "replace_note":
                    meta["editor"] = actions.targets.editor()
                    reason += " Hedef: " + meta["editor"][1]
                if decision == "allow" and action.action == "type" and action.params["text"].casefold() not in task.casefold():
                    decision, reason = "confirm", "Asistanın ürettiği metin yazılacak."
                confirmed = None
                exec_result: dict | None = None

                if action.action == "ocr_read" and decision == "allow":
                    cap = vision.capture(self.cfg, grid=False)
                    try:
                        import pytesseract

                        text = pytesseract.image_to_string(
                            cap.image, lang=action.params.get("lang", "tur")
                        )
                    except Exception as exc:  # noqa: BLE001
                        try:
                            text = self.brain.read_screen(cap.jpeg_bytes)
                        except Exception as fallback:
                            result_summary.update(stopped=True, summary=f"OCR hatası: {exc} / {fallback}")
                            self._status(STATE_ERROR, result_summary["summary"])
                            break
                    exec_result = {"ok": True, "detail": text[:500]}
                    self.step += 1
                    result_summary["steps"] = self.step
                    hist_item = {
                        "action": action.action,
                        "params": action.params,
                        "result": exec_result.get("detail", ""),
                        "decision": "allow",
                        "confirmed": None,
                    }
                    self.history.append(hist_item)
                    self._action(action.to_dict(), exec_result)
                    self._log(task, self.step, action.raw, action.to_dict(), "allow", "ocr_read", None, exec_result, 0)
                    self._status(STATE_IDLE, f"Adım {self.step} tamamlandı")
                    if not self.stop_event.wait(0.8):
                        continue
                    break

                def _as_dict_result(res) -> dict:
                    if isinstance(res, dict):
                        return res
                    try:
                        return {"ok": bool(res.ok), "detail": str(res.detail)}
                    except Exception:
                        return {"ok": False, "detail": str(res)}

                if decision == "block":
                    self._status(STATE_STOPPED, f"Engellendi: {reason}")
                    exec_result = {"ok": False, "detail": f"Güvenlik: {reason}"}
                elif decision == "confirm":
                    explicit = direct is not None or (
                        action.action == "type" and action.params.get("text") and
                        action.params["text"] in task and "yaz" in task.lower()
                    )
                    if self.cfg.safety.auto_explicit and explicit:
                        confirmed = True
                        decision = "auto_explicit"  # Ayar ile yetkilendirildi, diyalog açılmadı.
                        reason = "Kullanıcının açık komutu"
                    else:
                        self._status(STATE_CONFIRM, f"Onay bekleniyor: {reason}")
                        confirmed = self._confirm(action.to_dict(), reason)
                    if self.stop_event.is_set():
                        break
                    if confirmed and time.monotonic() - self.start_time > self.total_timeout_s:
                        result_summary.update(stopped=True, summary="Toplam süre sınırına ulaşıldı")
                        self._status(STATE_STOPPED, result_summary["summary"])
                        break
                    if confirmed:
                        self._status(STATE_EXECUTING, "Eylem uygulanıyor...")
                        if self.stop_event.is_set():
                            break
                        if action.action in ("key", "hotkey", "type") and actions.get_active_window_title() != context["active_window"]:
                            result_summary.update(stopped=True, summary="Hedef pencere değişti")
                            self._status(STATE_STOPPED, result_summary["summary"])
                            break
                        exec_result = _as_dict_result(actions.execute(action.to_dict(), meta, confirmed=True))
                    else:
                        self._status(STATE_STOPPED, "Kullanıcı reddetti veya zaman aşımına uğradı")
                        exec_result = {"ok": False, "detail": "Kullanıcı reddetti veya zaman aşımı"}
                else:  # allow
                    self._status(STATE_EXECUTING, "Eylem uygulanıyor...")
                    if self.stop_event.is_set():
                        break
                    exec_result = _as_dict_result(actions.execute(action.to_dict(), meta, confirmed=False))

                self.step += 1
                result_summary["steps"] = self.step

                hist_item = {
                    "action": action.action,
                    "params": action.params,
                    "result": exec_result.get("detail", "") if exec_result else "",
                    "decision": decision,
                    "confirmed": confirmed,
                }
                self.history.append(hist_item)
                self._action(action.to_dict(), exec_result or {})

                # Aynı eylemi 3 kez tekrar etmiyor mu? (--task modunda model takılıp kalabilir)
                if len(self.history) >= 3:
                    last3 = self.history[-3:]
                    if all(
                        h.get("action") == action.action and h.get("params") == action.params
                        for h in last3
                    ):
                        self._status(STATE_STOPPED, "Aynı eylem tekrarlandı, görev durduruluyor")
                        result_summary["stopped"] = True
                        result_summary["summary"] = "Aynı eylem tekrarlandı, durduruldu"
                        break

                self._log(task, self.step, action.raw, action.to_dict(), decision, reason, confirmed,
                          exec_result or {}, duration_ms)

                if exec_result and exec_result.get("ok"):
                    self._status(STATE_IDLE, f"Adım {self.step} tamamlandı")
                else:
                    self._status(STATE_STOPPED, f"Adım başarısız: {exec_result.get('detail', '') if exec_result else ''}")

                if not exec_result["ok"]:
                    if direct:
                        self._say(exec_result["detail"])
                    result_summary.update(stopped=True, summary=exec_result["detail"])
                    break
                if direct is not None:
                    if not self.stop_event.is_set():
                        if action.action == "desktop_note":
                            self.last_note = exec_result["detail"]
                        result_summary.update(ok=True, summary=action.say)
                        self._status(STATE_IDLE, action.say)
                        self._say(action.say)
                    break
                # Kısa bekleme ve döngüye dön
                if not self.stop_event.wait(0.8):
                    continue
                break

        except Exception as exc:  # noqa: BLE001
            self._status(STATE_ERROR, f"Beklenmeyen hata: {exc}")
            if not self.stop_event.is_set():
                self._say(f"İşlem tamamlanamadı. {exc}")
        finally:
            duration_ms = (time.monotonic() - self.start_time) * 1000 if self.start_time else 0.0
            if self.stop_event.is_set():
                result_summary.update(ok=False, stopped=True, summary="Durduruldu")
            result_summary["duration_ms"] = duration_ms
            result_summary["steps"] = self.step
            if not result_summary["ok"] and not result_summary["stopped"]:
                result_summary["summary"] = self.state

        return result_summary

    def stop(self) -> None:
        self.stop_event.set()
        self.state = STATE_STOPPED
        if self.speaker:
            self.speaker.stop()
        self._status(STATE_STOPPED, "Kullanıcı durdurdu")
