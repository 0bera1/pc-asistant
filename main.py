"""PC Asistant giriş noktası.

Kullanım:
    python main.py                 # Normal arayüzlü çalıştırma
    python main.py --task "..."    # Mikrofon/UI'sız metin görevi (hata ayıklama)
    python main.py --debug         # Konsola ayrıntılı log
    python main.py --no-tts        # Seslendirmeyi devre dışı bırak
    python main.py --config yol    # Özel config dosyası
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import actions
from app.agent import Agent
from app.brain import Brain
from app.config import load_config, resolve_path, ConfigError
from app.stt import Recorder, Transcriber, STTError, duration_seconds
from app.tts import Speaker
from app.ui import PCAsistantUI, ConfirmDialog

LOCK_FILE = resolve_path("logs") / "app.lock"


def set_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_instance_handle = None


def single_instance() -> bool:
    """Windows işlem kapanınca kilidi otomatik bırakır. Eski PID'ler yok sayılır."""
    import msvcrt
    global _instance_handle
    if _instance_handle is not None:
        return False
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    stream = LOCK_FILE.open("a+b")
    try:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        stream.close()
        return False
    _instance_handle = stream
    stream.truncate(0)
    stream.write(str(os.getpid()).encode("ascii"))
    stream.flush()
    return True


def release_lock() -> None:
    global _instance_handle
    if _instance_handle is not None:
        _instance_handle.close()
        _instance_handle = None


class GuiController:
    """UI + STT + TTS + Agent'i bağlar."""

    def __init__(self, app: PCAsistantUI, cfg, brain: Brain, stt: Transcriber, speaker: Speaker | None):
        self.app = app
        self.cfg = cfg
        self.brain = brain
        self.stt = stt
        self.speaker = speaker
        self.agent = Agent(cfg, brain, speaker=speaker, log_to_file=True)
        self.agent.callbacks = app
        self.recorder: Recorder | None = None
        self.busy = False
        self.cancelled = threading.Event()
        self._record_stop = threading.Event()

    def start_recording(self) -> None:
        if self.recorder is not None:
            return
        self.cancelled.clear()
        if self.speaker:
            self.speaker.stop()
        self.app.txt_transcript.delete("0.0", "end")
        self.app.txt_transcript.insert("0.0", "Kayıt başlıyor, konuşun...")
        self.app.on_status("DİNLİYOR", "Mikrofon açık, konuşun...")
        rec = Recorder(
            max_seconds=float(self.cfg.stt.max_seconds),
            device=getattr(self.cfg.stt, "input_device", ""),
            auto_stop_silence_s=float(getattr(self.cfg.stt, "auto_stop_silence_s", 0.0)),
        )
        self._record_stop.clear()
        try:
            rec.start()
        except STTError as exc:
            self.app.log(f"Mikrofon hatası: {exc}")
            self.app.on_status("HATA", str(exc))
            self.app.after(0, self.app.reset_talk_button)
            return
        self.busy = True
        self.recorder = rec
        threading.Thread(target=self._record_loop, args=(rec,), daemon=True, name="stt-record").start()

    def _record_loop(self, rec: Recorder) -> None:
        # Kullanıcı durdurana, sessizlik eşiği veya max_seconds dolana kadar bekle.
        while rec.is_recording and self.recorder is rec and not self._record_stop.is_set():
            if rec.should_auto_stop():
                break
            time.sleep(0.05)
        try:
            audio = rec.stop()
        except Exception as exc:
            self.app.after(0, self.app.log, str(exc))
            self.recorder = None
            self.busy = False
            self.app.after(0, self.app.reset_talk_button)
            return
        if self.recorder is not rec:
            self.busy = False
            return  # stop_all() ile iptal edildi
        self.recorder = None
        self.app.after(0, self.app.reset_talk_button)
        try:
            if not self.cancelled.is_set():
                self._transcribe_audio(audio)
        finally:
            self.busy = False

    def stop_recording(self) -> None:
        if self.recorder is not None:
            self._record_stop.set()

    def _transcribe_audio(self, audio) -> None:
        dur = duration_seconds(audio)
        if dur < 0.3:
            self.app.after(0, self.app.on_status, "BOŞTA", "Kayıt çok kısa — tekrar deneyin.")
            self.app.after(0, self.app.log, "Kayıt çok kısa olduğu için işlenmedi.")
            self.app.after(0, self.app._show_transcript, "(kayıt çok kısa)")
            return
        if self.stt.is_silent(audio):
            self.app.after(0, self.app.on_status, "HATA", "Ses algılanmadı — mikrofon sessiz veya kapalı")
            self.app.after(
                0,
                self.app.log,
                "Ses algılanmadı. Mikrofonun açık olduğundan emin olun; giriş aygıtını Ayarlar > "
                "stt.input_device veya 'python main.py --list-mics' ile seçebilirsiniz.",
            )
            self.app.after(0, self.app._show_transcript, "(ses algılanmadı)")
            return
        self.app.after(0, self.app.on_status, "DÜŞÜNÜYOR", "Konuşma tanınıyor...")
        self.app.after(0, self.app.log, f"Kayıt bitti ({dur:.1f} sn). Transkripsiyon...")
        try:
            text = self.stt.transcribe(audio)
        except STTError as exc:
            self.app.after(0, self.app.log, f"STT hatası: {exc}")
            self.app.after(0, self.app.on_status, "HATA", str(exc))
            return
        if not text:
            self.app.after(0, self.app._show_transcript, "(anlaşılmadı)")
            self.app.after(0, self.app.on_status, "BOŞTA", "Anlaşılmadı, tekrar deneyin.")
            self.app.after(0, self.app.log, "Konuşma anlaşılamadı (boş transkript).")
            return
        self.app.after(0, self.app._show_transcript, text)
        self.app.after(0, self.app.log, f"Komut: {text}")
        if not self.cancelled.is_set():
            self._run_agent(text)

    def submit_text(self, text: str) -> None:
        if self.busy or not text.strip():
            return
        self.busy = True
        self.cancelled.clear()
        self.app.log(f"Yazılı komut: {text}")

        def worker():
            try:
                self._run_agent(text.strip())
            finally:
                self.busy = False

        threading.Thread(target=worker, daemon=True, name="typed-command").start()

    def _run_agent(self, text: str) -> None:
        try:
            summary = self.agent.run(text, cancelled=self.cancelled)
            if not summary.get("ok") and not summary.get("stopped"):
                self.app.after(0, self.app.log, f"Görev tamamlanamadı: {summary.get('summary', '')}")
        except Exception as exc:  # noqa: BLE001
            self.app.after(0, self.app.log, f"Ajan hatası: {exc}")
            self.app.after(0, self.app.on_status, "HATA", str(exc))

    def stop_all(self) -> None:
        self.cancelled.set()
        rec = self.recorder
        self.recorder = None
        self._record_stop.set()
        if rec is not None:
            try:
                rec.cancel()
            except Exception:
                pass
        self.agent.stop()
        if self.speaker:
            self.speaker.stop()

    def cleanup(self) -> None:
        self.stop_all()
        if self.speaker:
            self.speaker.cleanup()


def run_cli_task(cfg, task: str, debug: bool, no_tts: bool) -> int:
    """UI'sız tek metin görevi çalıştırır."""
    brain = Brain(cfg)
    speaker = None if no_tts else Speaker(cfg)
    agent = Agent(cfg, brain, speaker=speaker, log_to_file=True)

    class Callbacks:
        def on_status(self, state, text): print(f"[{state}] {text}")
        def on_transcript(self, text): print(f"Duyulan: {text}")
        def on_action(self, action, result): print(f"Eylem: {action.get('action')} {action.get('params')} -> {result}")
        def on_confirm(self, action, reason):
            print(f"ONAY İSTENİYOR: {action.get('action')} {action.get('params')} — {reason}")
            if not sys.stdin or not sys.stdin.isatty():
                return False
            try:
                return input("Onay için EVET yazın: ").strip() == "EVET"
            except (EOFError, KeyboardInterrupt):
                return False
        def on_say(self, text): print(f"Asistan: {text}")

    agent.callbacks = Callbacks()
    print(f"Görev: {task}")
    summary = agent.run(task)
    print(f"Sonuç: {'tamamlandı' if summary['ok'] else 'durduruldu/başarısız'} | "
          f"adım={summary['steps']} | süre={summary['duration_ms']:.0f} ms | {summary['summary']}")
    if speaker:
        speaker.wait(timeout=60)
        speaker.cleanup()
    return 0 if summary["ok"] else 1


def list_mics(probe_seconds: float = 1.0) -> int:
    """Giriş aygıtlarını listeler ve kısa bir test kaydıyla ses seviyesini ölçer."""
    import numpy as np
    import sounddevice as sd

    from app.stt import VOICE_RMS_THRESHOLD, rms as _rms

    print("Giriş aygıtları (her biri ~1 sn test edilir):")
    try:
        default_in = int(sd.default.device[0])
    except Exception:
        default_in = -1
    for idx, dev in enumerate(sd.query_devices()):
        if int(dev.get("max_input_channels", 0)) <= 0:
            continue
        api = sd.query_hostapis(dev["hostapi"])["name"]
        mark = " (varsayılan)" if idx == default_in else ""
        name = str(dev["name"]).strip()
        frames: list[np.ndarray] = []

        def cb(indata, n, t, s, _frames=frames):
            _frames.append(indata.astype(np.float32) / 32768.0)

        try:
            native = int(round(float(dev.get("default_samplerate") or 16000)))
            ch = min(2, int(dev["max_input_channels"]))
            stream = None
            try:
                stream = sd.InputStream(samplerate=16000, channels=1, dtype="int16", device=idx, callback=cb)
                stream.start()
            except Exception:
                stream = None
                frames.clear()
                stream = sd.InputStream(samplerate=native, channels=ch, dtype="int16", device=idx, callback=cb)
                stream.start()
            time.sleep(probe_seconds)
            stream.stop()
            stream.close()
            audio = np.concatenate(frames) if frames else np.zeros(1, dtype=np.float32)
            level = _rms(audio.reshape(-1))
            verdict = "SES VAR" if level >= VOICE_RMS_THRESHOLD else "sessiz"
            status = f"RMS={level:.5f} [{verdict}]"
        except Exception as exc:  # noqa: BLE001
            status = f"AÇILAMADI ({type(exc).__name__})"
        print(f"  [{idx:>2}] {name} — {api} | {status}{mark}")
    print("İpucu: config.yaml içinde stt.input_device değerine çalışan aygıtın indeksini veya ad parçasını yazın.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PC Asistant — yerel masaüstü asistanı")
    parser.add_argument("--task", help="Mikrofon/UI'sız metin görevi (hata ayıklama)")
    parser.add_argument("--debug", action="store_true", help="Ayrıntılı konsol logu")
    parser.add_argument("--no-tts", action="store_true", help="Seslendirmeyi devre dışı bırak")
    parser.add_argument("--config", help="Özel config.yaml yolu")
    parser.add_argument("--language", choices=["tr", "en"], help="Ajan dili (config.yaml'dan override)")
    parser.add_argument("--list-mics", action="store_true", help="Giriş aygıtlarını test edip listeler")
    args = parser.parse_args()

    if args.list_mics:
        return list_mics()

    actions.set_dpi_awareness()

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Yapılandırma hatası: {exc}")
        return 1

    if args.language:
        cfg.agent.language = args.language
        cfg.stt.language = args.language

    resolve_path(cfg.logging.dir).mkdir(parents=True, exist_ok=True)

    if args.task:
        return run_cli_task(cfg, args.task, args.debug, args.no_tts)

    if not single_instance():
        return 1

    try:
        ready_event = threading.Event()
        error_holder: dict = {}

        def preload():
            try:
                brain = Brain(cfg)
                stt = Transcriber(cfg)
                stt.load(log=print)
                speaker = None
                if not args.no_tts:
                    speaker = Speaker(cfg)
                    try:
                        probe = resolve_path("logs") / "_tts_probe.wav"
                        speaker.synthesize_wav("Hazır", path=str(probe))
                        probe.unlink(missing_ok=True)
                    except Exception as exc:  # noqa: BLE001
                        print(f"TTS önyükleme uyarısı: {exc}")
                error_holder["brain"] = brain
                error_holder["stt"] = stt
                error_holder["speaker"] = speaker
            except Exception as exc:  # noqa: BLE001
                error_holder["msg"] = f"Ön yükleme hatası: {exc}"
            finally:
                ready_event.set()

        threading.Thread(target=preload, daemon=True, name="preload").start()

        app = PCAsistantUI(Agent(cfg, None))  # başlangıçta boş agent; gerçek controller atanacak
        app.on_status("DÜŞÜNÜYOR", "Sistem hazırlanıyor (model yükleniyor)...")

        def check_ready():
            if ready_event.is_set():
                if "msg" in error_holder:
                    msg = error_holder["msg"]
                    print(f"Hata: {msg}")
                    try:
                        from tkinter import messagebox

                        messagebox.showerror("PC Asistant — Başlatma Hatası", msg)
                    except Exception:
                        pass
                    app.destroy()
                    release_lock()
                    sys.exit(1)
                brain = error_holder["brain"]
                stt = error_holder["stt"]
                speaker = error_holder["speaker"]
                ctrl = GuiController(app, cfg, brain, stt, speaker)
                app.controller = ctrl
                app.agent = ctrl.agent
                brain.model = app.cmb_profile.get()
                app.recording = False
                app.title("PC Asistant — Hazır")
                app.on_status("BOŞTA", "Hazır")
                app.log("Hazır. 'Konuş' düğmesine basıp konuşun; sustuğunuzda kayıt kendiliğinden biter.")
                app.log("Canlı web araştırması için örnek komut → Kapadokya’yı araştır")
                if args.debug:
                    app.log(f"Model: {cfg.ollama.model} | STT: {stt.loaded_with}")
                return
            app.after(300, check_ready)

        app.after(300, check_ready)

        # Sistem tepsisi (opsiyonel; pystray kuruluysa)
        def setup_tray():
            try:
                import pystray
                from PIL import Image

                def show(icon, item):
                    app.after(0, app.deiconify)

                def exit_app(icon, item):
                    if hasattr(app, "controller") and app.controller:
                        app.controller.stop_all()
                    app.after(0, app.destroy)

                image = Image.new("RGB", (64, 64), color=(46, 204, 113))
                menu = pystray.Menu(
                    pystray.MenuItem("Göster", show),
                    pystray.MenuItem("Çıkış", exit_app),
                )
                icon = pystray.Icon("PC Asistant", image, "PC Asistant", menu)
                threading.Thread(target=icon.run, daemon=True, name="tray").start()
                return icon
            except ImportError:
                return None

        app._tray_icon = setup_tray()
        # Pencere kapatma tuşuna basılınca tepsiye al (tepsi yoksa kapanır)
        if app._tray_icon is not None:
            app.protocol("WM_DELETE_WINDOW", lambda: app.withdraw())

        app.mainloop()
        if hasattr(app, "controller"):
            app.controller.cleanup()
        return 0
    finally:
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
