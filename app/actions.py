"""PyAutoGUI ile eylem uygulayıcı.

Model yalnızca öneri üretir; bu modül izin verilen eylemleri güvenli sınırlar
içinde uygular. Onay gerektiren riskli eylemler (delete, alt+f4 vb.) yalnızca
`confirmed=True` ile çalıştırılır; güvenlik kararını ajan katmanı verir.
"""
from __future__ import annotations

import ctypes
from app import windows_targets as targets, installed
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

APP_COMMANDS = {
    "notepad": "notepad.exe",
    "calc": "calc.exe",
    "mspaint": "mspaint.exe",
    "explorer": "explorer.exe",
}

BROWSER_COMMANDS = {
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
}

# Sistem dizinleri: dosya işlemlerinde bu klasörlerin altında işlem block edilir.
SYSTEM_DIRS = (
    r"C:\Windows",
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\ProgramData",
)

def _is_system_path(path: str) -> bool:
    try:
        p = os.path.normcase(os.path.realpath(path))
        return any(p.startswith(os.path.normcase(d)) for d in SYSTEM_DIRS)
    except Exception:
        return True

# pyautogui tuş adlarına eşleme
KEY_MAP = {
    "enter": "enter",
    "return": "enter",
    "tab": "tab",
    "esc": "esc",
    "escape": "esc",
    "backspace": "backspace",
    "delete": "delete",
    "del": "delete",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "space": "space",
    "ctrl": "ctrl",
    "alt": "alt",
    "shift": "shift",
    "win": "win",
    "capslock": "capslock",
    "insert": "insert",
}
for _letter in "abcdefghijklmnopqrstuvwxyz":
    KEY_MAP[_letter] = _letter
for _digit in "0123456789":
    KEY_MAP[_digit] = _digit
for _n in range(1, 13):
    KEY_MAP[f"f{_n}"] = f"f{_n}"
for _sym, _name in [
    ("+", "add"), ("-", "subtract"), ("*", "multiply"), ("/", "divide"),
    (".", "decimal"), ("=", "equals"), (";", "semicolon"), (",", "comma"),
]:
    KEY_MAP[_sym] = _name

MAX_TYPE_TEXT = 10000
# confirmed=True olmadan engellenen riskli kısayollar (güvenlik katmanı onay verirse çalışır)
RISKY_HOTKEYS = {frozenset({"alt", "f4"}), frozenset({"shift", "delete"}), frozenset({"ctrl", "d"})}
ALWAYS_BLOCKED_HOTKEYS = {frozenset({"ctrl", "shift", "esc"})}
RISKY_SINGLE_KEYS = {"delete"}

_initialized = False
_pyautogui = None


class FailsafeTriggered(RuntimeError):
    """PyAutoGUI FAILSAFE devreye girdi."""


@dataclass
class ActionResult:
    ok: bool
    detail: str


def set_dpi_awareness() -> None:
    """Ekran görüntüsü pikselleri ile fare koordinatlarının aynı ölçekte olmasını sağlar."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def init() -> None:
    """DPI farkındalığı ve PyAutoGUI güvenlik/Pause ayarlarını yapar."""
    global _initialized, _pyautogui
    if _initialized:
        return
    set_dpi_awareness()
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.1
    _pyautogui = pyautogui
    _initialized = True


def _pg():
    if not _initialized:
        init()
    return _pyautogui


def _as_dict(action) -> dict:
    if isinstance(action, dict):
        return action
    if hasattr(action, "to_dict"):
        return action.to_dict()
    if hasattr(action, "action"):
        return {"action": action.action, "params": getattr(action, "params", {}) or {}}
    raise TypeError("Eylem bir sözlük veya Action nesnesi olmalı.")


def _norm_key(name) -> str | None:
    if not isinstance(name, str):
        return None
    return KEY_MAP.get(name.strip().lower())


def get_active_window_title() -> str | None:
    """Etkin pencerenin başlığını döndürür (bulunamazsa None)."""
    try:
        import pygetwindow as gw

        win = gw.getActiveWindow()
        if win is not None:
            return win.title or None
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if hwnd:
                length = user32.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                return title or None
        except Exception:
            pass
    return None


def screen_size() -> tuple[int, int]:
    pg = _pg()
    size = pg.size()
    return int(size.width), int(size.height)


def _to_real_coord(x, y, meta: dict | None) -> tuple[int | None, int | None, str]:
    if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None, None, "Koordinatlar sayı olmalı."
    scale = float((meta or {}).get("scale", 1.0) or 1.0)
    rx, ry = round(float(x) * scale), round(float(y) * scale)
    sw, sh = screen_size()
    if not (0 <= rx < sw and 0 <= ry < sh):
        return None, None, f"Koordinat ekran dışında: ({rx}, {ry}); ekran {sw}x{sh}."
    return rx, ry, ""


def _write_ascii(text: str) -> None:
    pg = _pg()
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line:
            pg.write(line, interval=0.015)
        if i < len(lines) - 1:
            pg.press("enter")


def _type_text(text: str, clipboard: bool = True) -> str:
    pg = _pg()
    if text.isascii():
        _write_ascii(text)
        return "metin yazıldı"
    if clipboard:
        import pyperclip

        old = None
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        try:
            pyperclip.copy(text)
            pg.hotkey("ctrl", "v")
            time.sleep(0.2)
        except Exception:
            # Pano erişimi başarısız: ASCII karakterlerle sınırlı yazma yoluna düş
            _write_ascii(text)
            return "metin yazıldı (pano erişilemedi; Unicode karakterler eksik olabilir)"
        finally:
            if old is not None:
                try:
                    time.sleep(0.15)
                    pyperclip.copy(old)
                except Exception:
                    pass
        return "metin panoyla yapıştırıldı"
    _write_ascii(text)
    return "metin yazıldı (ASCII)"


def execute(action, meta: dict | None = None, confirmed: bool = False) -> ActionResult:
    """Eylemi uygular; tüm istisnaları yakalayıp ActionResult döndürür."""
    try:
        data = _as_dict(action)
        name = str(data.get("action", "")).strip().lower()
        params = data.get("params") or {}
        if not isinstance(params, dict):
            return ActionResult(False, "params bir sözlük olmalı.")
        pg = _pg()

        if name in ("open_folder", "show_desktop"):
            if not (meta or {}).get("direct"):
                return ActionResult(False, "Doğrudan komut gerekli.")
            if name == "show_desktop":
                user = ctypes.windll.user32
                tray = user.FindWindowW("Shell_TrayWnd", None)
                if not tray or not user.PostMessageW(tray, 0x111, 419, 0):
                    return ActionResult(False, "Masaüstü gösterilemedi.")
                return ActionResult(True, "Masaüstü")
            folder = {"downloads": "shell:Downloads", "desktop": "shell:Desktop"}.get(params.get("folder"))
            if not folder:
                return ActionResult(False, "Geçersiz klasör.")
            subprocess.Popen([os.path.join(os.environ["SystemRoot"], "explorer.exe"), folder])
            return ActionResult(True, folder)
        if name in ("desktop_note", "replace_note"):
            if not confirmed or not (meta or {}).get("direct"):
                return ActionResult(False, "Açık onay gerekli.")
            if name == "desktop_note":
                path = targets.note_path(params["name"])
                try:
                    with path.open("x", encoding="utf8"):
                        pass
                except FileExistsError:
                    return ActionResult(False, f"Dosya zaten var: {path}")
                return ActionResult(True, str(path))
            targets.replace_note(meta.get("editor"), params["text"])
            return ActionResult(True, "Metin değiştirildi, dosya kaydedilmedi.")

        if name == "open_app":
            app = str(params.get("app", "")).strip().lower()
            if app not in APP_COMMANDS:
                if (meta or {}).get("registered_app") == app:
                    label = installed.launch(app)
                    return ActionResult(True, f"{label} başlatma isteği gönderildi.")
                return ActionResult(False, f"İzin verilmeyen uygulama: {app!r}")
            subprocess.Popen([APP_COMMANDS[app]], shell=False)
            if not (meta or {}).get("direct"):
                time.sleep(0.8)
            return ActionResult(True, f"{app} açıldı")

        if name in ("click", "double_click", "right_click"):
            rx, ry, err = _to_real_coord(params.get("x"), params.get("y"), meta)
            if err:
                return ActionResult(False, err)
            if (meta or {}).get("pointer"):
                meta["pointer"](name, rx, ry)
            pg.moveTo(rx, ry, duration=0.22)
            if (meta or {}).get("cancel") and meta["cancel"].is_set():
                return ActionResult(False, "Durduruldu")
            if name == "click":
                pg.click(rx, ry)
            elif name == "double_click":
                pg.doubleClick(rx, ry, interval=0.12)
            else:
                pg.rightClick(rx, ry)
            return ActionResult(True, f"{name} ({rx}, {ry})")

        if name == "type":
            text = params.get("text")
            if not isinstance(text, str):
                return ActionResult(False, "type için 'text' metin olmalı.")
            if len(text) > MAX_TYPE_TEXT:
                return ActionResult(False, f"Metin çok uzun ({len(text)} > {MAX_TYPE_TEXT}).")
            detail = _type_text(text, clipboard=bool(params.get("clipboard", True)))
            return ActionResult(True, detail)

        if name == "key":
            raw = str(params.get("key", "")).strip().lower()
            key = _norm_key(raw)
            if key is None:
                return ActionResult(False, f"İzin verilmeyen tuş: {raw!r}")
            if key in RISKY_SINGLE_KEYS and not confirmed:
                return ActionResult(False, f"{key} tuşu onay gerektirir (güvenlik).")
            pg.press(key)
            return ActionResult(True, f"{key} basıldı")

        if name == "hotkey":
            raw_keys = params.get("keys")
            if not isinstance(raw_keys, list) or not raw_keys:
                return ActionResult(False, "hotkey için 'keys' boş olmayan liste olmalı.")
            keys = []
            for k in raw_keys:
                nk = _norm_key(k)
                if nk is None:
                    return ActionResult(False, f"İzin verilmeyen tuş: {k!r}")
                keys.append(nk)
            combo = frozenset(keys)
            if "win" in combo:
                return ActionResult(False, "Win tuşlu kısayollar güvenlik nedeniyle engellendi.")
            if combo in ALWAYS_BLOCKED_HOTKEYS:
                return ActionResult(False, "Görev Yöneticisi kısayolu güvenlik nedeniyle engellendi.")
            if combo in RISKY_HOTKEYS and not confirmed:
                return ActionResult(False, f"{'+'.join(keys)} kısayolu onay gerektirir (güvenlik).")
            pg.hotkey(*keys)
            return ActionResult(True, f"{'+'.join(keys)} basıldı")

        if name == "scroll":
            amount = params.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)):
                return ActionResult(False, "scroll için 'amount' sayı olmalı.")
            if params.get("target") == "chatgpt":
                import pygetwindow as gw
                windows = [w for w in gw.getAllWindows() if "chatgpt" in w.title.lower()
                           and not w.isMinimized and "pc asistant" not in w.title.lower()]
                if not windows:
                    return ActionResult(False, "ChatGPT penceresini görünür hale getirin.")
                # Ön sıradaki hedefi kullan. Asistan paneli merkezdeyse yanları dene.
                w = windows[0]
                y = w.top + w.height // 2
                for part in (0.5, 0.65, 0.35):
                    x = w.left + round(w.width * part)
                    hits = gw.getWindowsAt(x, y)
                    if pg.onScreen(x, y) and hits and hits[0]._hWnd == w._hWnd:
                        break
                else:
                    return ActionResult(False, "ChatGPT penceresinin önü kapalı.")
                pg.moveTo(x, y, duration=0.18)
            if (meta or {}).get("pointer"):
                meta["pointer"](name, *pg.position())
            if (meta or {}).get("cancel") and meta["cancel"].is_set():
                return ActionResult(False, "Durduruldu")
            # Windows arka ucu değeri doğrudan wheel delta olarak gönderir.
            steps = max(-8, min(8, int(amount)))
            pg.scroll(steps * 120 if sys.platform == "win32" else steps)
            return ActionResult(True, f"kaydırma {steps}")

        if name == "wait":
            seconds = params.get("seconds", 0)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                return ActionResult(False, "wait için 'seconds' sayı olmalı.")
            seconds = max(0.0, min(float(seconds), 10.0))
            time.sleep(seconds)
            return ActionResult(True, f"{seconds:g} sn beklendi")

        if name == "open_browser":
            browser = str(params.get("browser", "")).strip().lower()
            url = str(params.get("url", "")).strip()
            if browser not in BROWSER_COMMANDS:
                return ActionResult(False, f"İzin verilmeyen tarayıcı: {browser}")
            if not confirmed:
                return ActionResult(False, "Tarayıcı açma onay gerektirir (güvenlik).")
            cmd = [targets.browser_path(BROWSER_COMMANDS[browser])]
            if url:
                from urllib.parse import urlsplit
                parsed = urlsplit(url)
                if parsed.scheme not in ("http", "https") or not parsed.hostname or not url.lower().startswith(("http://","https://")):
                    return ActionResult(False, "Yalnız HTTP/HTTPS adresleri kabul edilir.")
                cmd.append(url)
            subprocess.Popen(cmd, shell=False)
            if not (meta or {}).get("direct"):
                time.sleep(1.0)
            return ActionResult(True, f"{browser} açıldı{(' url=' + url) if url else ''}")

        if name == "copy_file":
            src = params.get("src")
            dst = params.get("dst")
            if not isinstance(src, str) or not isinstance(dst, str):
                return ActionResult(False, "copy_file için src ve dst metin olmalı.")
            if not confirmed:
                return ActionResult(False, "Dosya kopyalama onay gerektirir (güvenlik).")
            if _is_system_path(src) or _is_system_path(dst):
                return ActionResult(False, "Sistem dizininde dosya işlemi engellendi.")
            shutil.copy2(src, dst)
            return ActionResult(True, f"kopyalandı: {src} -> {dst}")

        if name == "move_file":
            src = params.get("src")
            dst = params.get("dst")
            if not isinstance(src, str) or not isinstance(dst, str):
                return ActionResult(False, "move_file için src ve dst metin olmalı.")
            if not confirmed:
                return ActionResult(False, "Dosya taşıma onay gerektirir (güvenlik).")
            if _is_system_path(src) or _is_system_path(dst):
                return ActionResult(False, "Sistem dizininde dosya işlemi engellendi.")
            shutil.move(src, dst)
            return ActionResult(True, f"taşındı: {src} -> {dst}")

        if name == "delete_file":
            path = params.get("path")
            if not isinstance(path, str) or not path:
                return ActionResult(False, "delete_file için path metin olmalı.")
            if not confirmed:
                return ActionResult(False, "Dosya silme onay gerektirir (güvenlik).")
            if _is_system_path(path):
                return ActionResult(False, "Sistem dizininde dosya silme engellendi.")
            os.remove(path)
            return ActionResult(True, f"silindi: {path}")

        if name == "done":
            return ActionResult(True, "görev tamamlandı (uygulanacak eylem yok)")

        if name == "ask_user":
            return ActionResult(True, "kullanıcıya soruldu (uygulanacak eylem yok)")

        return ActionResult(False, f"Bilinmeyen eylem: {name!r}")

    except Exception as exc:  # pyautogui.FailSafeException dahil
        exc_name = type(exc).__name__
        if exc_name == "FailSafeException":
            return ActionResult(False, "FAILSAFE: fare sol üst köşede; otomasyon durduruldu.")
        return ActionResult(False, f"Eylem hatası: {exc}")
