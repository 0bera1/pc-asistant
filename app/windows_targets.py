"""Windows hedeflerini pencere başlığına veya PATH'e bağımlı olmadan çöz."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import winreg


def browser_path(exe):
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, "Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe) as key:
                path = Path(os.path.expandvars(winreg.QueryValueEx(key, "")[0].strip('"')))
                if path.is_absolute() and path.name.lower() == exe and path.is_file():
                    return str(path)
        except OSError:
            pass
    folder = {"chrome.exe": "Google/Chrome/Application", "msedge.exe": "Microsoft/Edge/Application",
              "firefox.exe": "Mozilla Firefox"}[exe]
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        root = os.environ.get(name)
        if root and (path := Path(root, folder, exe)).is_file():
            return str(path)
    raise FileNotFoundError(f"{exe} bulunamadı. Tarayıcının kurulumunu kontrol edin.")


def note_path(name):
    if not re.fullmatch(r"[\w -]{1,80}", name) or not name.strip() or re.fullmatch(
            r"con|prn|aux|nul|com\d|lpt\d", name.strip(), re.I):
        raise ValueError("Geçersiz not adı")
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 16, None, 0, buf) != 0 or not buf.value:
        raise OSError("Masaüstü bulunamadı")
    return Path(buf.value) / (name.strip() + ".txt")


def editor():
    import pygetwindow as gw
    user = ctypes.windll.user32
    def class_name(hwnd):
        buf = ctypes.create_unicode_buffer(256)
        user.GetClassNameW(hwnd, buf, len(buf))
        return buf.value.lower()

    windows = [w for w in gw.getAllWindows() if not w.isMinimized and class_name(w._hWnd) == "notepad"]
    if not windows:
        raise ValueError("Not Defteri penceresini görünür yapın ve hedef sekmeyi seçin.")
    # EnumWindows sırası önden arkaya. Onayda aynı hedef yeniden doğrulanır.
    window = windows[0]
    children = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user.IsWindowVisible(hwnd) and class_name(hwnd) in ("edit", "richeditd2dpt", "richedit50w"):
            children.append(hwnd)
        return True
    user.EnumChildWindows(window._hWnd, visit, 0)
    if len(children) != 1 or not window.title:
        raise ValueError("Etkin Not Defteri sekmesi belirlenemedi.")
    return children[0], window.title


def replace_note(target, text):
    if not target or editor() != target:
        raise ValueError("Not Defteri sekmesi değişti, işlem iptal edildi.")
    user = ctypes.windll.user32
    def send(msg, arg, value):
        result = ctypes.c_size_t()
        if not user.SendMessageTimeoutW(target[0], msg, arg, value, 2, 1500, ctypes.byref(result)):
            raise OSError("Not Defteri yanıt vermedi.")
        return result.value
    send(0xB1, 0, -1)  # EM_SETSEL
    send(0xC2, 1, ctypes.c_wchar_p(text))  # EM_REPLACESEL, geri alınabilir
    buf = ctypes.create_unicode_buffer(len(text) + 2)
    send(0xD, len(buf), buf)
    if buf.value != text:
        raise ValueError("Değişiklik doğrulanamadı. Not Defteri'ni kontrol edin.")
