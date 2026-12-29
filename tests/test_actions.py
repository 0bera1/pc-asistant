"""actions.py testi: Not Defteri'ni açar, ASCII + Türkçe karakterli metin yazar; engelleri doğrular.

Not: Not Defteri sekme oturumunu geri yükleyebildiği için test, açtığı boş yeni
sekmede (Ctrl+N) çalışır; kullanıcının mevcut sekmelerine dokunmaz ve sonunda
kendi sekmesini temizler.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import pyautogui
import pygetwindow as gw
import pyperclip

from app import actions
from app.config import load_config

PASSED = 0
FAILED = 0


def check(cond: bool, msg: str) -> None:
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  [OK] {msg}")
    else:
        FAILED += 1
        print(f"  [HATA] {msg}")


def is_notepad_title(title: str | None) -> bool:
    return bool(title) and any(k in title.casefold() for k in ("notepad", "not defteri"))


def notepad_pids() -> set[int]:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq notepad.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
        ).stdout
        pids: set[int] = set()
        for line in out.splitlines():
            parts = [p.strip().strip('"') for p in line.split('","')]
            if len(parts) >= 2 and parts[0].lower() == "notepad.exe":
                try:
                    pids.add(int(parts[1]))
                except ValueError:
                    pass
        return pids
    except Exception:
        return set()


def focus_notepad_window() -> str | None:
    """Not Defteri penceresini öne getirmeyi dener; etkin başlığı döndürür."""
    for _ in range(10):
        act = gw.getActiveWindow()
        title = act.title if act else None
        if is_notepad_title(title):
            return title
        wins = [w for w in gw.getAllWindows() if is_notepad_title(w.title)]
        if wins:
            w = wins[0]
            try:
                w.activate()
            except Exception:
                pass
            try:
                import ctypes

                ctypes.windll.user32.SetForegroundWindow(w._hWnd)
            except Exception:
                pass
            time.sleep(0.3)
            try:
                pyautogui.click(w.left + w.width // 2, w.top + 15)
            except Exception:
                pass
        time.sleep(0.3)
    act = gw.getActiveWindow()
    return act.title if act else None


def copy_all_text() -> str:
    pyperclip.copy("")
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.3)
    return pyperclip.paste()


def main() -> int:
    print("== test_actions ==")

    time.sleep(0.5)

    cfg = load_config()
    actions.init()
    sw, sh = actions.screen_size()
    print(f"  ekran: {sw}x{sh}")

    # --- Engellenen / doğrulanan eylemler (sistemde değişiklik yapmaz) ---
    cases = [
        ({"action": "open_app", "params": {"app": "cmd"}}, {}, "open_app cmd engellenir"),
        ({"action": "key", "params": {"key": "delete"}}, {}, "delete onaysız engellenir"),
        ({"action": "hotkey", "params": {"keys": ["win", "r"]}}, {}, "win+r engellenir"),
        ({"action": "hotkey", "params": {"keys": ["alt", "f4"]}}, {}, "alt+f4 onaysız engellenir"),
        ({"action": "hotkey", "params": {"keys": ["ctrl", "shift", "esc"]}}, {}, "ctrl+shift+esc engellenir"),
        ({"action": "click", "params": {"x": 5000, "y": 10}}, {}, "ekran dışı koordinat engellenir"),
        ({"action": "click", "params": {"x": 1500, "y": 10}}, {"scale": 1.5}, "ölçekli ekran dışı koordinat engellenir"),
        ({"action": "click", "params": {"x": "abc", "y": 10}}, {}, "metin koordinat engellenir"),
        ({"action": "run_shell", "params": {"cmd": "del *"}}, {}, "şema dışı eylem engellenir"),
        ({"action": "type", "params": {"text": "x" * 20000}}, {}, "aşırı uzun metin engellenir"),
    ]
    for action, meta, label in cases:
        res = actions.execute(action, meta or None)
        check(not res.ok, f"{label} ({res.detail})")

    res = actions.execute({"action": "wait", "params": {"seconds": 0.05}})
    check(res.ok, f"wait çalışır ({res.detail})")

    # --- Not Defteri testi (boş yeni sekmede) ---
    before = notepad_pids()
    old_clip = None
    try:
        old_clip = pyperclip.paste()
    except Exception:
        pass

    res = actions.execute({"action": "open_app", "params": {"app": "notepad"}})
    check(res.ok, f"Not Defteri açıldı ({res.detail})")
    time.sleep(1.2)
    title = focus_notepad_window()
    print(f"  etkin pencere: {title!r}")
    check(is_notepad_title(title), "Not Defteri önde")
    if not is_notepad_title(title):
        print("  [UYARI] Not Defteri önde değil; yanlış pencereye yazmamak için test durduruluyor.")
        print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
        return 1

    # Yeni boş sekme aç (kullanıcının mevcut sekmeleri korunur)
    pyautogui.hotkey("ctrl", "n")
    time.sleep(0.8)
    title2 = focus_notepad_window()
    existing = copy_all_text()
    print(f"  yeni sekme başlığı: {title2!r}, başlangıç içeriği: {existing[:40]!r}")
    check(is_notepad_title(title2) and existing == "", "boş yeni sekme açıldı")
    if existing != "":
        print("  [UYARI] Yeni sekme boş değil; kullanıcı içeriğini korumak için test durduruluyor.")
        print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
        return 1

    r1 = actions.execute({"action": "type", "params": {"text": "Merhaba dünya"}})
    r2 = actions.execute({"action": "key", "params": {"key": "enter"}})
    r3 = actions.execute({"action": "type", "params": {"text": "Türkçe: ışğüöçİ"}})
    check(r1.ok and r2.ok and r3.ok, f"ASCII + Türkçe metin yazıldı ({r1.detail}; {r3.detail})")
    time.sleep(0.4)

    actions.execute({"action": "hotkey", "params": {"keys": ["ctrl", "a"]}})
    actions.execute({"action": "hotkey", "params": {"keys": ["ctrl", "c"]}})
    time.sleep(0.4)
    clip = pyperclip.paste().replace("\r\n", "\n").strip()
    expected = "Merhaba dünya\nTürkçe: ışğüöçİ"
    print(f"  panodaki metin: {clip!r}")
    check(clip == expected, "Not Defteri'ndeki metin beklenenle aynı (Türkçe karakterler dahil)")

    # --- Temizlik: kendi açtığımız sekmeyi geri al ve kapat ---
    for _ in range(6):
        pyautogui.hotkey("ctrl", "z")
        time.sleep(0.15)
    pyautogui.hotkey("ctrl", "end")
    remaining = copy_all_text()
    if remaining == "":
        pyautogui.hotkey("ctrl", "w")
        time.sleep(0.4)
        act = gw.getActiveWindow()
        print(f"  temizlik: test sekmesi geri alınıp kapatıldı (etkin: {act.title if act else None!r})")
    else:
        print(f"  [UYARI] Test sekmesi boşaltılamadı ({remaining[:40]!r}); kapatılmadı.")

    # Açılan Not Defteri bu testte başlatıldıysa ve boş sekme kaldıysa pencereyi kapatmayı dene
    new_pids = notepad_pids() - before
    if new_pids:
        print(f"  not: bu testte başlatılan Not Defteri süreci açık bırakıldı (PID {sorted(new_pids)}); sekmeler otomatik geri yüklenir.")

    try:
        if old_clip is not None:
            pyperclip.copy(old_clip)
    except Exception:
        pass

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_actions(monkeypatch):
    from unittest.mock import Mock
    pg = Mock()
    monkeypatch.setattr(actions, "_pg", lambda: pg)
    monkeypatch.setattr(actions, "screen_size", lambda: (1920, 1080))
    assert actions.execute({"action":"click","params":{"x":100,"y":50}}, {"scale":1.5}).ok
    pg.click.assert_called_once_with(150, 75)
    assert not actions.execute({"action":"open_app","params":{"app":"cmd"}}).ok
    assert not actions.execute({"action":"hotkey","params":{"keys":["win","r"]}}).ok
    assert not actions.execute({"action":"delete_file","params":{"path":"test"}}).ok


if __name__ == "__main__":
    sys.exit(main())
