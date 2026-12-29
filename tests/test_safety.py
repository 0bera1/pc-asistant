"""safety.py birim testleri: kural tablosu ve kararları."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from app.config import load_config
from app.safety import Safety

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


def main() -> int:
    print("== test_safety ==")
    cfg = load_config()
    cfg.safety.allowed_apps = ["notepad", "calc", "mspaint", "explorer"]
    safety = Safety(cfg)
    check(safety.is_allowed_app("notepad"), "notepad izinli")
    check(not safety.is_allowed_app("cmd"), "cmd izinli değil")
    check(not safety.is_allowed_app("powershell"), "powershell izinli değil")
    check(safety.is_allowed_window("deneme.txt, Not Defteri"), "Not Defteri penceresi izinli")
    check(not safety.is_allowed_window("C:\\Windows\\System32\\cmd.exe"), "cmd penceresi izinli değil")
    check(not safety.is_allowed_window(None), "pene yoksa izinli değil")

    cases = [
        ({"action": "open_app", "params": {"app": "notepad"}}, {}, "allow", "izinli uygulama açma"),
        ({"action": "open_app", "params": {"app": "cmd"}}, {}, "block", "cmd engellenir"),
        ({"action": "click", "params": {"x": 500, "y": 400}}, {"screen": [1920, 1080]}, "allow", "ekran içi tık"),
        ({"action": "click", "params": {"x": 5000, "y": 10}}, {"screen": [1920, 1080]}, "block", "ekran dışı tık"),
        ({"action": "type", "params": {"text": "merhaba"}}, {"active_window": "x.txt, Not Defteri"}, "allow", "Not Defteri yazma"),
        ({"action": "type", "params": {"text": "merhaba"}}, {"active_window": "cmd"}, "confirm", "diğer pencerede yazma onay"),
        ({"action": "key", "params": {"key": "enter"}}, {"active_window": "x.txt, Not Defteri"}, "allow", "enter tuşu"),
        ({"action": "key", "params": {"key": "delete"}}, {}, "confirm", "delete onay"),
        ({"action": "hotkey", "params": {"keys": ["ctrl", "s"]}}, {"active_window": "x.txt, Not Defteri"}, "allow", "ctrl+s"),
        ({"action": "hotkey", "params": {"keys": ["alt", "f4"]}}, {}, "confirm", "alt+f4 onay"),
        ({"action": "hotkey", "params": {"keys": ["win", "r"]}}, {}, "block", "win+r engellenir"),
        ({"action": "hotkey", "params": {"keys": ["ctrl", "shift", "esc"]}}, {}, "block", "ctrl+shift+esc engellenir"),
        ({"action": "wait", "params": {"seconds": 5}}, {}, "allow", "wait 5sn"),
        ({"action": "wait", "params": {"seconds": 99}}, {}, "block", "wait 99sn engellenir"),
        ({"action": "done", "params": {"summary": "bitti"}}, {}, "allow", "done"),
        ({"action": "ask_user", "params": {"question": "ne?"}}, {}, "allow", "ask_user"),
        ({"action": "run_shell", "params": {"cmd": "del *"}}, {}, "block", "run_shell engellenir"),
        ({"action": "type", "params": {"text": "x" * 2000}}, {}, "confirm", "uzun metin onay"),
        ({"action": "open_browser", "params": {"browser": "chrome"}}, {}, "confirm", "tarayıcı açma onay"),
        ({"action": "open_browser", "params": {"browser": "ie"}}, {}, "block", "izinli dışı tarayıcı engellenir"),
        ({"action": "copy_file", "params": {"src": "a.txt", "dst": "b.txt"}}, {}, "confirm", "dosya kopyalama onay"),
        ({"action": "move_file", "params": {"src": "a.txt", "dst": "b.txt"}}, {}, "confirm", "dosya taşıma onay"),
        ({"action": "delete_file", "params": {"path": "a.txt"}}, {}, "confirm", "dosya silme onay"),
        ({"action": "ocr_read", "params": {"lang": "tur"}}, {}, "allow", "ocr_read allow"),
    ]
    for action, ctx, expected, label in cases:
        decision, reason = safety.check(action, ctx)
        check(decision == expected, f"{label}: {decision} (beklenen {expected}, {reason})")

    safety.reset()
    check(len(safety.recent_actions) == 0, "reset sonrası geçmiş boş")

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_safety():
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
