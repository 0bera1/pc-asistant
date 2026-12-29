"""brain.py testi: metin sorusu, ekran görüntüsüyle eylem, bozuk JSON düzeltme yolu."""
from __future__ import annotations

import base64
import json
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

from app import vision
from app.brain import ALLOWED_ACTIONS, Brain, BrainError, parse_json_content, validate_action_obj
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


def main() -> int:
    print("== test_brain ==")
    cfg = load_config()
    brain = Brain(cfg)

    # --- Şema doğrulama birim kontrolleri ---
    ok, err, clean = validate_action_obj({"action": "run_shell", "params": {"cmd": "del *"}})
    check(not ok, f"şema dışı run_shell reddedildi ({err})")
    ok, err, _ = validate_action_obj({"action": "click", "params": {"x": "abc", "y": 10}})
    check(not ok, f"metin koordinat reddedildi ({err})")
    ok, err, clean = validate_action_obj(
        {"thought": "t", "action": "Click", "params": {"x": 10.4, "y": 20.6}, "say": "s"}
    )
    check(ok and clean["params"] == {"x": 10, "y": 21}, "geçerli tıklama normalize edildi")
    ok, err, _ = validate_action_obj({"action": "hotkey", "params": {"keys": ["ctrl"]}})
    check(not ok, f"tek tuşlu hotkey reddedildi ({err})")
    obj, perr = parse_json_content('```json\n{"action":"done","params":{"summary":"bitti"}}\n```')
    check(obj is not None and obj["action"] == "done", "markdown çitli JSON ayrıştırıldı")

    # --- Ollama + model kontrolü ---
    if not brain.check_ollama():
        print("  [HATA] Ollama çalışmıyor. 'ollama serve' başlatın.")
        return 1
    check(brain.check_model(), f"model mevcut: {cfg.ollama.model}")
    if not brain.check_model():
        print(f"  Çözüm: ollama pull {cfg.ollama.model}")
        return 1

    # --- (a) Metin sorusu -> geçerli JSON eylem ---
    t0 = time.monotonic()
    act_a = brain.next_action("Kısaca kendini tanıt; ekranda herhangi bir işlem yapma.", None, [])
    dur_a = time.monotonic() - t0
    print(f"  (a) {dur_a:.1f} sn -> action={act_a.action} params={act_a.params} say={act_a.say!r}")
    check(act_a.action in ALLOWED_ACTIONS, f"(a) geçerli eylem döndü: {act_a.action}")
    check(bool(brain.last_raw), "(a) ham yanıt kaydedildi")

    # --- (b) Ekran görüntüsüyle eylem ---
    shot = vision.capture(cfg)
    jpeg_b64 = base64.b64encode(shot.jpeg_bytes).decode("ascii")
    print(f"  ekran görüntüsü: {shot.meta['width']}x{shot.meta['height']}, {len(shot.jpeg_bytes)/1024:.0f} KB")
    t0 = time.monotonic()
    try:
        act_b = brain.next_action(
            "Ekran görüntüsüne bak. Masaüstünde Not Defteri simgesi varsa tıkla; yoksa done döndür.",
            jpeg_b64,
            [],
        )
    except BrainError as exc:
        check(False, f"(b) BrainError: {exc}")
        print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
        return 1
    dur_b = time.monotonic() - t0
    print(f"  (b) {dur_b:.1f} sn -> action={act_b.action} params={act_b.params} thought={act_b.thought[:80]!r}")
    check(act_b.action in ALLOWED_ACTIONS, f"(b) görüntüyle geçerli eylem: {act_b.action}")
    ok, err, _ = validate_action_obj(act_b.to_dict())
    check(ok, f"(b) eylem şeması geçerli ({err or 'sorun yok'})")

    # --- (c) Bozuk JSON (mock) -> düzeltme yolu ---
    responses = [
        "Elbette! İşte yanıt: {\"action\": \"done\", \"params\": bozuk",
        '```json\n{"thought":"Test tamam","action":"done","params":{"summary":"Tamamlandı"},"say":"Tamamlandı."}\n```',
    ]
    calls = []

    def fake_chat(messages):
        calls.append(messages)
        return responses[len(calls) - 1]

    b2 = Brain(cfg)
    b2._chat = fake_chat
    act_c = b2.next_action("test", None, [])
    check(len(calls) == 2, f"(c) düzeltme isteği yapıldı (çağrı sayısı {len(calls)})")
    check(act_c.action == "done" and act_c.params.get("summary") == "Tamamlandı", "(c) ikinci yanıt kabul edildi")

    # --- (c2) Hep bozuk yanıt -> güvenli ask_user ---
    calls2 = []

    def bad_chat(messages):
        calls2.append(messages)
        return '{"action":"run_shell","params":{"cmd":"del *"}}'

    b3 = Brain(cfg)
    b3._chat = bad_chat
    act_d = b3.next_action("test", None, [])
    check(len(calls2) == 3, f"şema dışı yanıt 3 denemede durdu (çağrı {len(calls2)})")
    check(act_d.action == "ask_user", "geçersiz yanıtlar sonunda güvenli ask_user döndü")

    # --- Hata yolu: bağlantı yok (mock) ---
    import requests

    class BoomSession:
        def post(self, *a, **k):
            raise requests.ConnectionError("bağlantı yok")

        def get(self, *a, **k):
            raise requests.ConnectionError("bağlantı yok")

    b4 = Brain(cfg, session=BoomSession())
    try:
        b4.next_action("test", None, [])
        check(False, "bağlantı hatası BrainError olmalıydı")
    except BrainError as exc:
        check(True, f"bağlantı hatası BrainError olarak iletildi ({str(exc)[:50]}...)")
    check(not b4.check_ollama(), "Ollama kapalıyken check_ollama False")

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_brain():
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
