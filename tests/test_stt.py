"""stt.py testi.

Varsayılan: 4 saniye mikrofon kaydı alır ve metne çevirir ("Merhaba, bu bir test." deyin).
--selftest: mikrofon kaydını ve TTS ile üretilmiş 5 Türkçe cümlenin tanınmasını otomatik doğrular.
"""
from __future__ import annotations

import difflib
import re
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np

from app.config import load_config
from app.stt import STTError, Recorder, Transcriber, duration_seconds, rms
from app.tts import Speaker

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


def load_wav_16k(path: str | Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"desteklenmeyen örnek genişliği: {sw}")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if sr != 16000 and len(data) > 1:
        new_len = max(1, int(round(len(data) * 16000 / sr)))
        data = np.interp(
            np.linspace(0, len(data) - 1, new_len), np.arange(len(data)), data
        ).astype(np.float32)
    return data.astype(np.float32)


def normalize(text: str) -> str:
    text = text.casefold().replace("i̇", "i")
    return " ".join(re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE).split())


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def selftest(cfg) -> int:
    print("-- selftest: TTS ile üretilen Türkçe cümlelerle STT doğrulaması --")
    transcriber = Transcriber(cfg)
    t0 = time.monotonic()
    transcriber.load()
    print(f"  model yüklendi: {transcriber.loaded_with} ({time.monotonic() - t0:.1f} sn)")
    check(not transcriber.fallback_used, f"GPU/float16 ile yüklendi: {transcriber.loaded_with}")

    # 1) Mikrofon kaydı duman testi (1 sn) + otomatik durma testi
    rec = Recorder(max_seconds=5.0)
    try:
        rec.start()
        time.sleep(1.0)
        audio = rec.stop()
        dur = duration_seconds(audio)
        print(f"  mikrofon kaydı: {dur:.2f} sn, RMS={rms(audio):.4f}, sessiz={transcriber.is_silent(audio)}")
        check(0.7 <= dur <= 1.6, f"mikrofondan ~1 sn kayıt alındı ({dur:.2f} sn)")
        check(rec.is_recording is False, "stop() sonrası kayıt durumu kapalı")
    except STTError as exc:
        check(False, f"mikrofon kaydı başlatılamadı: {exc}")
        audio = np.zeros(16000, dtype=np.float32)

    rec2 = Recorder(max_seconds=0.5)
    try:
        rec2.start()
        time.sleep(0.9)
        auto_audio = rec2.stop()
        check(rec2.auto_stopped, "max_seconds dolunca kayıt kendiliğinden durdu")
        check(0.3 <= duration_seconds(auto_audio) <= 0.9, f"otomatik duran kayıt süresi {duration_seconds(auto_audio):.2f} sn")
    except STTError as exc:
        check(False, f"otomatik durma testi için mikrofon açılamadı: {exc}")

    # 2) Sessiz dizi -> boş metin
    silence = np.zeros(16000, dtype=np.float32)
    check(transcriber.is_silent(silence), "sessiz dizi is_silent() ile yakalandı")
    check(transcriber.transcribe(silence) == "", "sessiz dizi boş metin döndürdü")

    # 3) TTS ile 5 Türkçe cümle üret, Whisper ile tanı
    speaker = Speaker(cfg)
    sentences = [
        "Merhaba, bu bir test.",
        "Not defterini aç.",
        "Bugün hava çok güzel.",
        "Seslendirme ve konuşma tanıma çalışıyor.",
        "Masaüstündeki pencereyi kapat.",
    ]
    good = 0
    latencies = []
    with tempfile.TemporaryDirectory() as td:
        for i, sentence in enumerate(sentences, start=1):
            wav_path = Path(td) / f"tts_{i}.wav"
            speaker.synthesize_wav(sentence, wav_path)
            audio = load_wav_16k(wav_path)
            t0 = time.monotonic()
            text = transcriber.transcribe(audio)
            latency = time.monotonic() - t0
            latencies.append(latency)
            sim = similarity(sentence, text)
            ok = sim >= 0.75
            good += 1 if ok else 0
            print(f"  {i}) beklenen: {sentence!r}")
            print(f"     duyulan : {text!r}  (benzerlik {sim:.2f}, {latency:.2f} sn)")
    check(good >= 4, f"5 cümlenin en az 4'ü doğru tanındı ({good}/5)")
    max_lat = max(latencies) if latencies else 0.0
    check(max_lat < 4.0, f"GPU gecikmesi < 4 sn (en yüksek {max_lat:.2f} sn)")
    speaker.cleanup()
    return 0


def main() -> int:
    print("== test_stt ==")
    cfg = load_config()
    if "--selftest" in sys.argv:
        selftest(cfg)
        print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
        return 0 if FAILED == 0 else 1

    print("  'Merhaba, bu bir test.' cümlesini söyleyin; 4 saniye kayıt başlıyor...")
    rec = Recorder(max_seconds=5.0)
    time.sleep(0.4)
    try:
        rec.start()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 4.0:
            time.sleep(0.05)
        audio = rec.stop()
    except STTError as exc:
        print(f"  [HATA] {exc}")
        return 1
    print(f"  kayıt: {duration_seconds(audio):.2f} sn, RMS={rms(audio):.4f}")
    transcriber = Transcriber(cfg)
    if transcriber.is_silent(audio):
        print("  [HATA] Kayıt sessiz görünüyor. Mikrofon aygıtını ve iznini kontrol edin.")
        return 1
    print("  model yükleniyor / transkripsiyon...")
    try:
        t0 = time.monotonic()
        transcriber.load()
        text = transcriber.transcribe(audio)
        elapsed = time.monotonic() - t0
    except STTError as exc:
        print(f"  [HATA] {exc}")
        return 1
    print(f"  duyulan metin: {text!r} ({elapsed:.2f} sn)")
    check(bool(text), "kayıttan metin üretildi")
    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_stt():
    assert main() == 0


def test_stt():
    sys.argv = ["test_stt.py", "--selftest"]
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
