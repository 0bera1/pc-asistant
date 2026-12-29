"""customtkinter arayüzü: Konuş / Durdur düğmeleri, durum, transkript, günlük, ayarlar."""
from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from app.agent import AgentCallbacks
from app.pointer import Pointer, LABELS
from app.config import load_config, resolve_path

STATUS_COLORS = {
    "BOŞTA": ("#2ecc71", "Boşta"),
    "DİNLİYOR": ("#f1c40f", "Dinliyorum..."),
    "DÜŞÜNÜYOR": ("#3498db", "Düşünüyorum..."),
    "UYGULUYOR": ("#9b59b6", "Uygulanıyor..."),
    "ONAY_BEKLEME": ("#e67e22", "Güvenlik onayı bekleniyor..."),
    "KONUŞUYOR": ("#1abc9c", "Konuşuyorum..."),
    "DURDURULDU": ("#e74c3c", "Durduruldu"),
    "HATA": ("#c0392b", "Hata"),
}


class ConfirmDialog:
    """Modal onay penceresi. Evet/Hayır, 30 sn geri sayım."""

    def __init__(self, parent: ctk.CTk, action: dict, reason: str, timeout_s: int = 30):
        self.result = False
        self._timeout_s = int(timeout_s)
        self._remaining = self._timeout_s
        self._after_id: str | None = None

        self.dlg = ctk.CTkToplevel(parent)
        self.dlg.title("Güvenlik Onayı")
        self.dlg.geometry("460x260")
        self.dlg.resizable(False, False)
        self.dlg.transient(parent)
        self.dlg.grab_set()
        self.dlg.attributes("-topmost", True)

        ctk.CTkLabel(self.dlg, text="Güvenlik Onayı", font=ctk.CTkFont(weight="bold", size=16)).pack(pady=(14, 4))

        name = action.get("action", "?")
        params = action.get("params", {}) or {}
        summary = f"{name}"
        if isinstance(params, dict) and params:
            summary += "(" + ", ".join(f"{k}={v}" for k, v in list(params.items())[:4]) + ")"
        ctk.CTkLabel(self.dlg, text=f"Eylem: {summary}", wraplength=420, justify="left").pack(pady=(2, 2), padx=16, anchor="w")
        ctk.CTkLabel(self.dlg, text=f"Neden: {reason}", wraplength=420, justify="left", text_color="#e67e22").pack(pady=(2, 6), padx=16, anchor="w")

        self.timer_label = ctk.CTkLabel(self.dlg, text=f"Otomatik iptal: {self._remaining}s", text_color="#c0392b")
        self.timer_label.pack(pady=(4, 2))

        btn_frame = ctk.CTkFrame(self.dlg, fg_color="transparent")
        btn_frame.pack(pady=14)
        self.btn_yes = ctk.CTkButton(btn_frame, text="Evet, devam et", width=130, command=self._yes, fg_color="#e74c3c", hover_color="#c0392b")
        self.btn_yes.pack(side="left", padx=8)
        self.btn_no = ctk.CTkButton(btn_frame, text="Hayır, iptal", width=130, command=self._no, fg_color="#95a5a6", hover_color="#7f8c8d")
        self.btn_no.pack(side="left", padx=8)

        self._tick()
        self.dlg.bind("<Return>", lambda e: self._no())
        self.dlg.bind("<Escape>", lambda e: self._no())
        self.dlg.protocol("WM_DELETE_WINDOW", self._no)
        self.dlg.wait_window()

    def _tick(self) -> None:
        if self._remaining <= 0:
            self._close(False)
            return
        self.timer_label.configure(text=f"Otomatik iptal: {self._remaining}s")
        self._remaining -= 1
        self._after_id = self.dlg.after(1000, self._tick)

    def _yes(self) -> None:
        self._stop_timer()
        self.result = True
        self.dlg.destroy()

    def _no(self) -> None:
        self._stop_timer()
        self.result = False
        self.dlg.destroy()

    def _stop_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.dlg.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None


class SettingsDialog:
    """config.yaml üzerinden yapılandırma düzenleme penceresi."""

    def __init__(self, parent: ctk.CTk, cfg):
        self.cfg = cfg
        self.changed = False

        self.dlg = ctk.CTkToplevel(parent)
        self.dlg.title("Ayarlar")
        self.dlg.geometry("520x520")
        self.dlg.resizable(False, False)
        self.dlg.transient(parent)
        self.dlg.grab_set()
        self.dlg.attributes("-topmost", True)

        ctk.CTkLabel(self.dlg, text="Yapılandırma", font=ctk.CTkFont(weight="bold", size=16)).pack(pady=(14, 6))

        scroll = ctk.CTkScrollableFrame(self.dlg, width=480, height=360)
        scroll.pack(padx=16, pady=(0, 10), fill="both", expand=True)

        self.entries: dict[str, ctk.CTkEntry] = {}

        def add_row(label_text: str, key_path: str, value) -> None:
            frame = ctk.CTkFrame(scroll, fg_color="transparent")
            frame.pack(fill="x", pady=3)
            ctk.CTkLabel(frame, text=label_text, width=150, anchor="w").pack(side="left")
            entry = ctk.CTkEntry(frame, width=260)
            entry.insert(0, str(value))
            entry.pack(side="left", padx=(8, 0))
            self.entries[key_path] = entry

        add_row("Model (ollama.model)", "ollama.model", cfg.ollama.model)
        add_row("Mikrofon (stt.input_device)", "stt.input_device", cfg.stt.input_device)
        add_row("Sessizlik oto-durdurma sn (stt.auto_stop_silence_s)", "stt.auto_stop_silence_s", cfg.stt.auto_stop_silence_s)
        add_row("STT cihazı (stt.device)", "stt.device", cfg.stt.device)
        add_row("TTS sesi (tts.voice)", "tts.voice", cfg.tts.voice)
        add_row("Izgara (vision.grid_px)", "vision.grid_px", cfg.vision.grid_px)
        add_row("Maks. genişlik (vision.max_width)", "vision.max_width", cfg.vision.max_width)
        add_row("Maks. adım (agent.max_steps)", "agent.max_steps", cfg.agent.max_steps)
        add_row("Açık komutlar onaysız (evet/hayır)", "safety.auto_explicit", "evet" if cfg.safety.auto_explicit else "hayır")
        add_row("İzinli uygulamalar (* = tümü)", "safety.allowed_apps", ", ".join(cfg.safety.allowed_apps))

        btn_frame = ctk.CTkFrame(self.dlg, fg_color="transparent")
        btn_frame.pack(pady=12)
        ctk.CTkButton(btn_frame, text="Kaydet", width=100, command=self._save, fg_color="#2ecc71", hover_color="#27ae60").pack(side="left", padx=8)
        ctk.CTkButton(btn_frame, text="İptal", width=100, command=self._cancel, fg_color="#95a5a6", hover_color="#7f8c8d").pack(side="left", padx=8)

        self.dlg.protocol("WM_DELETE_WINDOW", self._cancel)
        self.dlg.wait_window()

    def _save(self) -> None:
        try:
            path = resolve_path(self.cfg["_path"])
            raw = path.read_text(encoding="utf-8")
            import yaml

            data = yaml.safe_load(raw) or {}
            for key_path, entry in self.entries.items():
                parts = key_path.split(".")
                value = entry.get().strip()
                target = data
                for part in parts[:-1]:
                    target = target.setdefault(part, {})
                last = parts[-1]
                if last in ("allowed_apps",):
                    target[last] = [v.strip() for v in value.split(",") if v.strip()]
                elif last in ("grid_px", "jpeg_quality", "max_width", "max_steps", "confirm_timeout_s", "keep_last_screenshots", "num_ctx", "timeout_s", "max_seconds"):
                    try:
                        target[last] = int(value)
                    except ValueError:
                        target[last] = float(value)
                elif last in ("temperature", "rate", "step_timeout_s", "total_timeout_s", "auto_stop_silence_s"):
                    try:
                        target[last] = float(value)
                    except ValueError:
                        target[last] = value
                elif last in ("keep_screenshots", "save_debug", "enabled", "auto_explicit"):
                    target[last] = value.lower() in ("true", "1", "evet", "yes")
                else:
                    target[last] = value
            from tempfile import NamedTemporaryFile
            from pathlib import Path
            with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                candidate = Path(tmp.name)
            try:
                candidate.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
                load_config(candidate)
                candidate.replace(path)
            finally:
                candidate.unlink(missing_ok=True)
            self.changed = True
            self.dlg.destroy()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Hata", f"Ayarlar kaydedilemedi: {exc}")

    def _cancel(self) -> None:
        self.dlg.destroy()


class PCAsistantUI(ctk.CTk, AgentCallbacks):
    def __init__(self, agent):
        super().__init__()
        self.agent = agent
        self.title("PC Asistant")
        self.geometry("480x700+16+48")
        self.resizable(False, False)
        self.attributes("-topmost", True)

        self.recording = False
        self.muted = False
        self._after_ids: list[str] = []

        # Başlık
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.pack(fill="x", padx=16, pady=(14, 6))
        self.lbl_title = ctk.CTkLabel(self.header, text="PC Asistant · Serbest", font=ctk.CTkFont(weight="bold", size=20))
        self.lbl_title.pack(side="left")
        self.btn_settings = ctk.CTkButton(self.header, text="Ayarlar", width=80, command=self._open_settings, fg_color="#34495e", hover_color="#2c3e50")
        self.btn_settings.pack(side="right")

        # Profil ve sessiz mod
        opt_frame = ctk.CTkFrame(self, fg_color="transparent")
        opt_frame.pack(fill="x", padx=16, pady=(0, 8))
        self.cmb_profile = ctk.CTkOptionMenu(opt_frame, values=["gemma3:4b", "gemma3:12b"], width=130, command=self._on_profile)
        self.cmb_profile.set(str(getattr(self.agent.cfg.ollama, "model", "gemma3:4b")))
        self.cmb_profile.pack(side="left", padx=(0, 10))
        self.chk_mute = ctk.CTkSwitch(opt_frame, text="Sessiz mod", command=self._toggle_mute)
        self.chk_mute.pack(side="left")

        # Durum
        self.status_frame = ctk.CTkFrame(self, fg_color="#2b2b2b", corner_radius=8)
        self.status_frame.pack(fill="x", padx=16, pady=(0, 10))
        self.status_dot = ctk.CTkLabel(self.status_frame, text="●", text_color="#2ecc71", font=ctk.CTkFont(size=18))
        self.status_dot.pack(side="left", padx=(10, 6), pady=8)
        self.status_text = ctk.CTkLabel(self.status_frame, text="Boşta", font=ctk.CTkFont(size=13))
        self.status_text.pack(side="left", padx=(0, 10), pady=8)

        # Düğmeler
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=16, pady=(0, 10))
        self.btn_talk = ctk.CTkButton(btn_frame, text="Konuş", width=150, height=44, font=ctk.CTkFont(weight="bold", size=15),
                                      command=self._on_talk, fg_color="#2ecc71", hover_color="#27ae60")
        self.btn_talk.pack(side="left", padx=(0, 8))
        self.btn_stop = ctk.CTkButton(btn_frame, text="Durdur", width=150, height=44, font=ctk.CTkFont(weight="bold", size=15),
                                      command=self._on_stop, fg_color="#e74c3c", hover_color="#c0392b")
        self.btn_stop.pack(side="left")
        self.btn_run = ctk.CTkButton(btn_frame, text="Metni çalıştır", width=120,
                                     height=44, command=self._on_text)
        self.btn_run.pack(side="right")

        # Duyulan metin
        ctk.CTkLabel(self, text="Komut · Buradan yazabilir veya düzeltebilirsiniz", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=16, pady=(4, 0))
        self.txt_transcript = ctk.CTkTextbox(self, width=440, height=54, font=ctk.CTkFont(size=13), activate_scrollbars=True)
        self.txt_transcript.pack(padx=16, pady=(0, 10))

        # Günlük
        ctk.CTkLabel(self, text="Günlük", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=16, pady=(4, 0))
        self.txt_log = ctk.CTkTextbox(self, width=440, height=250, font=ctk.CTkFont(size=12), activate_scrollbars=True)
        self.txt_log.pack(padx=16, pady=(0, 14))

        self.log("Başlatılıyor... model ve mikrofon hazırlanıyor, lütfen bekleyin.")

    def __hash__(self) -> int:
        return id(self)

    def __eq__(self, other) -> bool:
        return self is other

    # ----- AgentCallbacks -----
    def on_status(self, state: str, text: str) -> None:
        color, label = STATUS_COLORS.get(state, ("#95a5a6", state))
        self.after(0, self._set_status, color, label, text)

    def _set_status(self, color, label, text) -> None:
        self.status_dot.configure(text_color=color)
        self.status_text.configure(text=(label + (" — " + text if text else "")))

    def on_transcript(self, text: str) -> None:
        self.after(0, self._show_transcript, text)

    def _show_transcript(self, text: str) -> None:
        self.txt_transcript.delete("0.0", "end")
        self.txt_transcript.insert("0.0", text)

    def _indicator(self, label, point, ok):
        try:
            if not hasattr(self, "_pointer"):
                self._pointer = Pointer(self)
            self._pointer.show(label, point, ok)
        except Exception as exc:
            self.log(f"Gösterge açılamadı: {exc}")

    def on_research_token(self, token):
        def append():
            self.txt_log.insert("end", token)
            self.txt_log.see("end")
        self.after(0, append)

    def on_pointer(self, name, x, y):
        self._target = (x, y)
        self.after(0, self._indicator, LABELS.get(name, name), self._target, None)

    def on_action(self, action: dict, result: dict) -> None:
        name = action.get("action", "?")
        params = action.get("params", {}) or {}
        detail = result.get("detail", "") if isinstance(result, dict) else str(result)
        ok = result.get("ok", False) if isinstance(result, dict) else False
        if name == "research":
            stage = params["stage"]
            self.after(0, self._indicator, stage, None, None)
            self.after(0, self.log, f"• {stage} — {detail}")
            if stage == "Özet hazırlanıyor":
                self.on_research_token("Asistan: ")
            return
        mark = "✓" if ok else "✗"
        point = getattr(self, "_target", None)
        self._target = None
        if name in LABELS:
            suffix = str(params.get("app") or params.get("browser") or params.get("key") or "")
            if name == "scroll":
                suffix = "↑" if params.get("amount", 0) > 0 else "↓"
            self.after(0, self._indicator, f"{mark} {LABELS[name]} {suffix}", point, ok)
        line = f"{mark} {name}({params}) -> {detail}"
        self.after(0, self.log, line)

    def on_confirm(self, action: dict, reason: str) -> bool:
        timeout_s = int(self.agent.cfg.safety.confirm_timeout_s)
        holder = {"result": False, "event": threading.Event()}

        def show():
            try:
                dlg = ConfirmDialog(self, action, reason, timeout_s=timeout_s)
                holder["result"] = bool(dlg.result)
            except Exception:
                holder["result"] = False
            finally:
                holder["event"].set()

        self.after(0, show)
        holder["event"].wait()
        return holder["result"]

    def on_say(self, text: str) -> None:
        if text:
            self.after(0, self.log, f"Asistan: {text}")

    # ----- Kullanıcı eylemleri -----
    def log(self, text: str) -> None:
        self.txt_log.insert("end", text + "\n")
        self.txt_log.see("end")

    def reset_talk_button(self) -> None:
        """Kayıt bitince Konuş düğmesini başlangıç durumuna döndürür."""
        self.recording = False
        self.btn_talk.configure(text="Konuş", fg_color="#2ecc71", hover_color="#27ae60")

    def _open_settings(self) -> None:
        if not getattr(self, "controller", None) or self.controller.busy:
            self.log("Ayarlar için sistemin hazır olmasını bekleyin.")
            return
        dlg = SettingsDialog(self, self.agent.cfg)
        if dlg.changed:
            self._apply_reloaded_config()
            self.log("Ayarlar güncellendi.")

    def _apply_reloaded_config(self) -> None:
        """config.yaml'dan okunan yeni değerleri çalışan nesnelere uygular."""
        try:
            new_cfg = load_config(self.agent.cfg["_path"])
        except Exception as exc:  # noqa: BLE001
            self.log(f"Ayarlar yeniden yüklenemedi: {exc}")
            return
        cfg = self.agent.cfg
        if cfg.stt.device != new_cfg.stt.device:
            self.log("STT cihaz değişikliği yeniden başlatınca uygulanır.")
        cfg.clear()
        cfg.update(new_cfg)
        ctrl = getattr(self, "controller", None)
        if ctrl is not None:
            from app.safety import Safety

            self.cmb_profile.set(cfg.ollama.model)
            if ctrl.speaker:
                ctrl.speaker.voice_name = cfg.tts.voice
            ctrl.cfg = cfg
            ctrl.brain.url = str(cfg.ollama.url).rstrip("/")
            ctrl.brain.model = str(cfg.ollama.model)
            ctrl.brain.timeout = float(cfg.ollama.timeout_s)
            ctrl.brain.language = str(cfg.agent.language)
            agent = ctrl.agent
            agent.cfg = cfg
            agent.safety = Safety(cfg)
            agent.max_steps = int(cfg.agent.max_steps)
            agent.step_timeout_s = float(cfg.agent.step_timeout_s)
            agent.total_timeout_s = float(cfg.agent.total_timeout_s)
            agent.allowed_apps = list(cfg.safety.allowed_apps)

    def _on_profile(self, value: str) -> None:
        self.log(f"Model profili seçildi: {value}")
        if self.agent.brain is not None:
            self.agent.brain.model = value

    def _toggle_mute(self) -> None:
        self.muted = not self.muted
        if self.muted and self.agent.speaker:
            self.agent.speaker.stop()
        self.log("Sessiz mod " + ("açıldı" if self.muted else "kapatıldı."))

    def _on_text(self) -> None:
        ctrl = getattr(self, "controller", None)
        if not ctrl or ctrl.busy or self.recording:
            self.log("Sistemin hazır olmasını bekleyin.")
            return
        text = self.txt_transcript.get("1.0", "end").strip()
        if not text or text in {"(ses algılanmadı)", "(anlaşılmadı)", "(kayıt çok kısa)"}:
            self.log("Önce bir komut yazın.")
            return
        ctrl.submit_text(text)

    def _on_talk(self) -> None:
        controller = getattr(self, "controller", None)
        if self.recording:
            self.reset_talk_button()
            if controller is not None:
                controller.stop_recording()
        else:
            if controller is None:
                self.recording = False
                self.log("Sistem henüz hazır değil (model yükleniyor), lütfen bekleyin...")
                self._set_status("#f1c40f", "Hazırlanıyor", "Model yükleniyor, lütfen bekleyin")
                return
            if controller.busy:
                self.log("Önceki işlem hâlâ sürüyor.")
                return
            self.recording = True
            self.btn_talk.configure(text="Durdur (kayıt)", fg_color="#f1c40f", hover_color="#d4ac0d")
            controller.start_recording()

    def _on_stop(self) -> None:
        self.reset_talk_button()
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.stop_all()
        self._set_status("#e74c3c", "Durduruldu", "Kullanıcı durdurdu")
        self.log("Kullanıcı tarafından durduruldu.")

    def destroy(self) -> None:
        for aid in self._after_ids:
            try:
                self.after_cancel(aid)
            except Exception:
                pass
        super().destroy()
