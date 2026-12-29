"""customtkinter arayüzü: Konuş / Durdur düğmeleri, durum, transkript, günlük."""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from app.agent import AgentCallbacks, STATE_IDLE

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


class PCAsistantUI(ctk.CTk, AgentCallbacks):
    def __init__(self, agent):
        super().__init__()
        self.agent = agent
        self.title("PC Asistant")
        self.geometry("440x620")
        self.resizable(False, False)
        self.attributes("-topmost", True)

        self.recording = False
        self._after_ids: list[str] = []

        # Başlık
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.pack(fill="x", padx=16, pady=(14, 6))
        self.lbl_title = ctk.CTkLabel(self.header, text="PC Asistant", font=ctk.CTkFont(weight="bold", size=20))
        self.lbl_title.pack(side="left")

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

        # Duyulan metin
        ctk.CTkLabel(self, text="Duyulan Komut", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=16, pady=(4, 0))
        self.txt_transcript = ctk.CTkTextbox(self, width=400, height=54, font=ctk.CTkFont(size=13), activate_scrollbars=True)
        self.txt_transcript.pack(padx=16, pady=(0, 10))

        # Günlük
        ctk.CTkLabel(self, text="Günlük", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=16, pady=(4, 0))
        self.txt_log = ctk.CTkTextbox(self, width=400, height=210, font=ctk.CTkFont(size=12), activate_scrollbars=True)
        self.txt_log.pack(padx=16, pady=(0, 14))

        self.log("Uygulama hazır. 'Konuş' düğmesine basarak komut verebilirsiniz.")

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

    def on_action(self, action: dict, result: dict) -> None:
        name = action.get("action", "?")
        params = action.get("params", {}) or {}
        detail = result.get("detail", "") if isinstance(result, dict) else str(result)
        ok = result.get("ok", False) if isinstance(result, dict) else False
        mark = "✓" if ok else "✗"
        line = f"{mark} {name}({params}) -> {detail}"
        self.log(line)

    def on_confirm(self, action: dict, reason: str) -> bool:
        # Modal pencere ana iş parçacığında açılır; agent iş parçacığı bekler.
        timeout_s = int(getattr(self.agent, "cfg", self.cfg).safety.confirm_timeout_s) if hasattr(self, "agent") else 30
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
        self.after(0, self._show_transcript, text if text else "")

    # ----- Kullanıcı eylemleri -----
    def log(self, text: str) -> None:
        self.txt_log.insert("end", text + "\n")
        self.txt_log.see("end")

    def _on_talk(self) -> None:
        if self.recording:
            # İkinci basış: kaydı bitir, görevi işle (agent.run çalıştırır)
            self.recording = False
            self.btn_talk.configure(text="Konuş", fg_color="#2ecc71", hover_color="#27ae60")
            self._status_ui("DİNLİYOR", "Kayıt bitti, işleniyor...")
            return
        self.recording = True
        self.btn_talk.configure(text="Durdur (kayıt)", fg_color="#f1c40f", hover_color="#d4ac0d")
        self.txt_transcript.delete("0.0", "end")
        self.txt_transcript.insert("0.0", "Kayıt başlıyor, konuşun...")
        self._status_ui("DİNLİYOR", "Mikrofon açık, konuşun...")
        # Gerçek kayıt+ajan burada agent.run ile başlatılır; main.py bunu bağlar.
        # UI sadece durum gösterir; iş akışı main.py üzerinden yürütülür.

    def _on_stop(self) -> None:
        self.recording = False
        self.btn_talk.configure(text="Konuş", fg_color="#2ecc71", hover_color="#27ae60")
        self.agent.stop()
        self._status_ui("DURDURULDU", "Kullanıcı durdurdu")
        self.log("Kullanıcı tarafından durduruldu.")

    def _status_ui(self, state: str, text: str = "") -> None:
        self.on_status(state, text)

    def destroy(self) -> None:
        for aid in self._after_ids:
            try:
                self.after_cancel(aid)
            except Exception:
                pass
        super().destroy()
