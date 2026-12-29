"""Güvenlik katmanı: izin listesi, risk sınıflandırıcı, onay/engel kararları.

Model yalnızca öneri üretir; bir eylemin gerçekten çalışıp çalışmayacağına bu
katman karar verir. Kurallar config.yaml üzerinden yapılandırılır.
"""
from __future__ import annotations

import math
import sys
from typing import Callable, Literal

Decision = Literal["allow", "confirm", "block"]

ALLOWED_ACTION_NAMES = {
    "open_folder", "show_desktop", "desktop_note", "replace_note",
    "open_app",
    "open_browser",
    "click",
    "double_click",
    "right_click",
    "type",
    "key",
    "hotkey",
    "scroll",
    "wait",
    "copy_file",
    "move_file",
    "delete_file",
    "ocr_read",
    "done",
    "ask_user",
}

_KEY_SYNONYMS = {
    "return": "enter",
    "escape": "esc",
    "del": "delete",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "spacebar": "space",
}

_SINGLE_KEYS = {
    "enter", "tab", "esc", "backspace", "delete", "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown", "space", "capslock", "insert",
}
_SINGLE_KEYS.update("abcdefghijklmnopqrstuvwxyz")
_SINGLE_KEYS.update("0123456789")
_SINGLE_KEYS.update(f"f{i}" for i in range(1, 13))
_HOTKEY_KEYS = _SINGLE_KEYS | {"ctrl", "alt", "shift", "win"}

RISKY_HOTKEYS = {
    frozenset({"alt", "f4"}): "Pencere kapatma / veri kaybı riski",
    frozenset({"shift", "delete"}): "Silme etkisi riski",
    frozenset({"ctrl", "d"}): "Silme etkisi riski",
}
ALWAYS_BLOCKED_HOTKEYS = {
    frozenset({"ctrl", "shift", "esc"}): "Görev Yöneticisi kısayolu",
}
MAX_TYPE_BEFORE_CONFIRM = 1000


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _norm_key(value) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    return _KEY_SYNONYMS.get(key, key)


class Safety:
    def __init__(self, cfg):
        self.cfg = cfg
        self.allowed_apps = [str(a).strip().lower() for a in cfg.safety.allowed_apps]
        self.window_keywords = {
            str(k).strip().lower(): [str(x).strip().lower() for x in (v or [])]
            for k, v in (cfg.safety.window_keywords or {}).items()
        }
        self.confirm_timeout_s = float(cfg.safety.confirm_timeout_s)
        self.reset()

    def reset(self) -> None:
        self.recent_actions: list[dict] = []

    def is_allowed_app(self, app: str) -> bool:
        return bool(str(app).strip()) and ("*" in self.allowed_apps or str(app).strip().lower() in self.allowed_apps)

    def is_allowed_window(self, title: str | None) -> bool:
        if not title:
            return False
        tl = title.casefold()
        for app, keywords in self.window_keywords.items():
            if app in tl or any(k and k in tl for k in keywords):
                return self.is_allowed_app(app)
        return False

    def _blocked_action_reason(self, action_name: str) -> str:
        return f"İzin verilmeyen veya bilinmeyen eylem: {action_name}"

    def check(self, action: dict, context: dict | None = None) -> tuple[Decision, str]:
        """İzin/onay/engel kararı ve gerekçe döndürür."""
        context = context or {}
        name = str(action.get("action", "")).strip().lower()
        params = action.get("params") or {}
        if not isinstance(params, dict):
            params = {}

        if name not in ALLOWED_ACTION_NAMES:
            return "block", self._blocked_action_reason(name)

        active_window = context.get("active_window")

        if name in ("open_folder", "show_desktop"):
            if not (context.get("meta") or {}).get("direct") or not self.is_allowed_app("explorer"):
                return "block", "Dosya Gezgini izni gerekli."
            return "allow", "Windows klasör komutu"
        if name in ("desktop_note", "replace_note"):
            if not (context.get("meta") or {}).get("direct"):
                return "block", "Yalnızca doğrudan komut kabul edilir."
            if name == "replace_note":
                if not self.is_allowed_app("notepad"):
                    return "block", "Not Defteri izinli değil."
                return "confirm", "Seçili sekmedeki tüm metin değiştirilecek."
            return "confirm", "Masaüstünde yeni .txt dosyası oluşturulacak."

        # --- open_app ---
        if name == "open_app":
            app = str(params.get("app", "")).strip().lower()
            if not self.is_allowed_app(app):
                return "block", f"İzin listesindeki dışında uygulama: {app}"
            if app not in ("notepad", "explorer", "mspaint", "calc") and not (context.get("meta") or {}).get("direct"):
                return "confirm", "Modelin önerdiği uygulama"
            return "allow", "İzinli uygulama"

        if name == "open_browser":
            browser = str(params.get("browser", "")).strip().lower()
            if browser not in ("chrome", "edge", "firefox"):
                return "block", f"İzin verilmeyen tarayıcı: {browser}"
            return "confirm", "Tarayıcı açma (yüksek risk)"

        if name in ("copy_file", "move_file"):
            return "confirm", f"Dosya işlemi ({name}) onay gerektirir"

        if name == "delete_file":
            return "confirm", "Dosya silme (yüksek risk)"

        if name == "ocr_read":
            return "allow", "Ekran metni okuma (görüntü, yazma yok)"

        # --- fare / scroll ---
        if name in ("click", "double_click", "right_click", "scroll"):
            x = params.get("x")
            y = params.get("y")
            screen = context.get("screen")
            if name == "scroll":
                if not _is_number(params.get("amount")):
                    return "block", "scroll amount geçersiz"
                return "allow", "Sınırlar içinde işaretçi"
            if not _is_number(x) or not _is_number(y):
                return "block", "Koordinatlar sayı olmalı"
            if screen and isinstance(screen, (list, tuple)) and len(screen) == 2:
                sw, sh = int(screen[0]), int(screen[1])
                rx = round(float(x) * float((context.get("meta") or {}).get("scale", 1.0)))
                ry = round(float(y) * float((context.get("meta") or {}).get("scale", 1.0)))
                if not (0 <= rx < sw and 0 <= ry < sh):
                    return "block", f"Ekran dışı koordinat: ({rx}, {ry})"
            return "allow", "Sınırlar içinde işaretçi"

        # --- klavye / metin ---
        if name in ("type", "key", "hotkey"):
            if name == "type":
                text = params.get("text", "")
                if not isinstance(text, str) or text == "":
                    return "block", "type metni boş olamaz"
                if len(text) > 10000:
                    return "block", "Metin çok uzun"
                if len(text) > MAX_TYPE_BEFORE_CONFIRM:
                    return "confirm", f"Toplu yazma ({len(text)} chr)"
                if not self.is_allowed_window(active_window):
                    return "confirm", "Aktif pencere izinli değil / bilinmiyor"
                return "allow", "Güvenilir uygulamada giriş"

            if name == "key":
                key = _norm_key(params.get("key"))
                if key is None or key not in _SINGLE_KEYS:
                    return "block", f"İzin verilmeyen tuş: {params.get('key')!r}"
                if key == "delete":
                    return "confirm", "Silme etkisi riski"
                if not self.is_allowed_window(active_window):
                    return "confirm", "Aktif pencere izinli değil / bilinmiyor"
                return "allow", "İzinli tuş"

            # hotkey
            raw_keys = params.get("keys")
            if not isinstance(raw_keys, list) or not raw_keys or len(raw_keys) > 4:
                return "block", "hotkey keys 1-4 tuşluk liste olmalı"
            keys = []
            for raw in raw_keys:
                nk = _norm_key(raw)
                if nk is None or nk not in _HOTKEY_KEYS:
                    return "block", f"İzin verilmeyen tuş: {raw!r}"
                keys.append(nk)
            combo = frozenset(keys)
            if combo in ALWAYS_BLOCKED_HOTKEYS:
                return "block", ALWAYS_BLOCKED_HOTKEYS[combo]
            if "win" in combo:
                return "block", "Win tuşlu kısayol sistem düzeyinde engellendi"
            if combo in RISKY_HOTKEYS:
                return "confirm", RISKY_HOTKEYS[combo]
            if not self.is_allowed_window(active_window):
                return "confirm", "Aktif pencere izinli değil / bilinmiyor"
            return "allow", "İzinli kısayol"

        # --- diğeri (done, wait, ask_user) ---
        if name == "wait":
            if not _is_number(params.get("seconds", 0)) or not (0 <= float(params.get("seconds", 0)) <= 10):
                return "block", "wait seconds 0-10 arasında olmalı"
            return "allow", "Zararsız bekleme"
        if name == "done":
            return "allow", "Görev tamamlandı"
        if name == "ask_user":
            return "allow", "Kullanıcıya sorgu"

        return "block", self._blocked_action_reason(name)
