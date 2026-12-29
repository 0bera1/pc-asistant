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
from app.stt import Recorder, Transcriber, STTError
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


def single_instance() -> bool:
    """İkinci kopyanın açılmasını engeller."""
    log_dir = resolve_path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    try:
        if LOCK_FILE.exists():
            try:
                pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
                if ctypes.windll.kernel32.OpenProcess(1, False, pid):
                    print(f"Bir kopyası zaten çalışıyor (PID {pid}).")
                    return False
            except (ValueError, OSError):
                pass
        LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


def release_lock() -> None:
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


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

    def start_recording(self) -> None:
        self.app.txt_transcript.delete("0.0", "end")
        self.app.txt_transcript.insert("0.0", "Kayıt başlıyor, konuşun...")
        self.app._set_status("DİNLİYOR", "Mikrofon açık, konuşun...")
        self.recorder = Recorder(max_seconds=float(self.cfg.stt.max_seconds))
        try:
            self.recorder.start()
        except STTError as exc:
            self.app.log(f"Mikrofon hatası: {exc}")
            self.app.on_status("HATA", str(exc))
            self.recorder = None
            return
        threading.Thread(target=self._record_loop, daemon=True, name="stt-record").start()

    def _record_loop(self) -> None:
        # Kullanıcı stop_recording'u çağırana kadar bekle.
        while self.recorder is not None and self.recorder.is_recording:
            time.sleep(0.1)
        if self.recorder is None:
            return
        audio = self.recorder.stop()
        self.recorder = None
        self.app.after(0, self.app.on_status, "DÜŞÜNÜYOR", "Konuşma tanınıyor...")
        self.app.after(0, self.app.log, "Kayıt bitti. Transkripsiyon...")
        threading.Thread(target=self._transcribe_audio, args=(audio,), daemon=True, name="stt-transcribe").start()

    def stop_recording(self) -> None:
        if self.recorder is not None:
            self.recorder = None  # _record_loop bunu görüp stop() çağırır

    def _transcribe_audio(self, audio) -> None:
        try:
            text = self.stt.transcribe(audio)
        except STTError as exc:
            self.app.after(0, self.app.log, f"STT hatası: {exc}")
            self.app.after(0, self.app._set_status, "HATA", str(exc))
            return
        if not text:
            self.app.after(0, self.app.txt_transcript.delete, "0.0", "end")
            self.app.after(0, self.app.txt_transcript.insert, "0.0", "(anlaşılmadı)")
            self.app.after(0, self.app.on_status, "BOŞTA", "Anlaşılmadı, tekrar deneyin.")
            return
        self.app.after(0, self.app.txt_transcript.delete, "0.0", "end")
        self.app.after(0, self.app.txt_transcript.insert, "0.0", text)
        self.app.after(0, self.app.log, f"Komut: {text}")
        threading.Thread(target=self.agent.run, args=(text,), daemon=True, name="agent").start()

    def stop_all(self) -> None:
        if self.recorder is not None:
            try:
                self.recorder.cancel()
            except Exception:
                pass
            self.recorder = None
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
    if not brain.check_ollama():
        print("Hata: Ollama çalışmıyor.")
        return 1
    if not brain.check_model():
        print(f"Hata: model bulunamadı: {cfg.ollama.model}")
        return 1
    speaker = None if no_tts else Speaker(cfg)
    agent = Agent(cfg, brain, speaker=speaker, log_to_file=True)

    class Callbacks:
        def on_status(self, state, text): print(f"[{state}] {text}")
        def on_transcript(self, text): print(f"Duyulan: {text}")
        def on_action(self, action, result): print(f"Eylem: {action.get('action')} {action.get('params')} -> {result}")
        def on_confirm(self, action, reason):
            print(f"ONAY İSTENİYOR (otomatik onay): {action.get('action')} {action.get('params')} — {reason}")
            return True
        def on_say(self, text): print(f"Asistan: {text}")

    agent.callbacks = Callbacks()
    print(f"Görev: {task}")
    summary = agent.run(task)
    print(f"Sonuç: {'tamamlandı' if summary['ok'] else 'durduruldu/başarısız'} | "
          f"adım={summary['steps']} | süre={summary['duration_ms']:.0f} ms | {summary['summary']}")
    if speaker:
        speaker.cleanup()
    return 0 if summary["ok"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="PC Asistant — yerel masaüstü asistanı")
    parser.add_argument("--task", help="Mikrofon/UI'sız metin görevi (hata ayıklama)")
    parser.add_argument("--debug", action="store_true", help="Ayrıntılı konsol logu")
    parser.add_argument("--no-tts", action="store_true", help="Seslendirmeyi devre dışı bırak")
    parser.add_argument("--config", help="Özel config.yaml yolu")
    parser.add_argument("--language", choices=["tr", "en"], help="Ajan dili (config.yaml'dan override)")
    args = parser.parse_args()

    actions.set_dpi_awareness()

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Yapılandırma hatası: {exc}")
        return 1

    if args.language:
        cfg.agent.language = args.language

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
                if not brain.check_ollama():
                    error_holder["msg"] = "Ollama çalışmıyor. Ollama uygulamasını açın veya 'ollama serve' çalıştırın."
                    ready_event.set()
                    return
                if not brain.check_model():
                    error_holder["msg"] = f"Model bulunamadı: {cfg.ollama.model}. 'ollama pull {cfg.ollama.model}' çalıştırın."
                    ready_event.set()
                    return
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

        def check_ready():
            if ready_event.is_set():
                if "msg" in error_holder:
                    app.destroy()
                    print(f"Hata: {error_holder['msg']}")
                    release_lock()
                    sys.exit(1)
                brain = error_holder["brain"]
                stt = error_holder["stt"]
                speaker = error_holder["speaker"]
                ctrl = GuiController(app, cfg, brain, stt, speaker)
                app.controller = ctrl

                def on_talk():
                    if app.recording:
                        app.recording = False
                        app.btn_talk.configure(text="Konuş", fg_color="#2ecc71", hover_color="#27ae60")
                        ctrl.stop_recording()
                    else:
                        app.recording = True
                        app.btn_talk.configure(text="Durdur (kayıt)", fg_color="#f1c40f", hover_color="#d4ac0d")
                        ctrl.start_recording()

                def on_stop():
                    app.recording = False
                    app.btn_talk.configure(text="Konuş", fg_color="#2ecc71", hover_color="#27ae60")
                    ctrl.stop_all()
                    app._set_status("DURDURULDU", "Kullanıcı durdurdu")
                    app.log("Kullanıcı tarafından durduruldu.")

                app.btn_talk.configure(command=on_talk)
                app.btn_stop.configure(command=on_stop)
                app.title("PC Asistant — Hazır")
                app.log("Hazır. 'Konuş' düğmesine basarak komut verebilirsiniz.")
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
