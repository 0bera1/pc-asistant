"""tts.py testi: Tolga sesiyle cümleleri okur, stop() ile anında keser."""
from __future__ import annotations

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

from app.config import load_config
from app.tts import Speaker, TTSError, list_voices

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
    print("== test_tts ==")
    cfg = load_config()
    try:
        voices = list_voices()
    except TTSError as exc:
        print(f"  [HATA] sesler listelenemedi: {exc}")
        return 1
    print(f"  WinRT sesleri: {voices}")
    check(any("Tolga" in name for name, _ in voices), "Microsoft Tolga listede")

    speaker = Speaker(cfg)
    print(f"  seçilen ses: {cfg.tts.voice!r}, motor hızı: {speaker.rate}")
    try:
        wav = speaker.synthesize_wav("Merhaba, ben PC Asistant.")
        size = Path(wav).stat().st_size
        print(f"  sentez WAV: {wav} ({size/1024:.1f} KB)")
        check(size > 1000, "WAV sentezi üretildi")
    except TTSError as exc:
        print(f"  [HATA] sentez başarısız: {exc}")
        return 1

    print("  1) 'Merhaba, ben PC Asistant.' okunuyor...")
    ok = speaker.speak("Merhaba, ben PC Asistant.")
    check(ok, "speak() başlatıldı")
    finished = speaker.wait(timeout=15)
    check(finished, "ilk cümle tamamlandı")
    check(not speaker.is_speaking(), "konuşma durumu temizlendi")

    print("  2) 'Seslendirme testi başarılı.' okunuyor...")
    speaker.speak("Seslendirme testi başarılı.")
    finished = speaker.wait(timeout=15)
    check(finished, "ikinci cümle tamamlandı")

    print("  3) Uzun cümle başlatılıp 0,5 sn sonra kesiliyor...")
    long_text = (
        "Bu cümle yarıda kesilecek. Bu cümle uzun olduğu için ortasında duracak. "
        "Devamı gelmemeli ve ses hemen kesilmeli."
    )
    speaker.speak(long_text)
    time.sleep(0.5)
    speaking_before = speaker.is_speaking()
    check(speaking_before, "uzun cümle kesilmeden önce hâlâ konuşuyor")
    t0 = time.monotonic()
    speaker.stop()
    elapsed = time.monotonic() - t0
    check(not speaker.is_speaking(), "stop() sonrası konuşma durdu")
    check(elapsed < 1.0, f"stop() etkisi < 1 sn ({elapsed:.3f} sn)")
    speaker.cleanup()

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_tts():
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
