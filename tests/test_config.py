"""config.py testleri: geçerli yükleme, varsayılanlar, doğrulama, ortam değişkeni."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from app.config import (
    ENV_CONFIG_VAR,
    REPO_ROOT,
    ConfigError,
    load_config,
    resolve_path,
)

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


def expect_error(fn, msg: str) -> None:
    global PASSED, FAILED
    try:
        fn()
    except ConfigError as exc:
        PASSED += 1
        print(f"  [OK] {msg} -> {exc}")
    except Exception as exc:  # noqa: BLE001
        FAILED += 1
        print(f"  [HATA] {msg} -> beklenmeyen istisna: {type(exc).__name__}: {exc}")
    else:
        FAILED += 1
        print(f"  [HATA] {msg} -> hata beklendi ama kabul edildi")


def main() -> int:
    print("== test_config ==")
    cfg = load_config()
    print(f"  yüklenen dosya: {cfg.get('_path')}")
    check(str(cfg.ollama.model) == "gemma3:4b", "varsayılan model gemma3:4b")
    check(cfg.ollama.num_ctx == 8192, "ollama.num_ctx = 8192")
    check(cfg.ollama.temperature == 0.1, "ollama.temperature = 0.1")
    check(cfg.ollama.keep_alive == "10m", "varsayılan keep_alive = 10m")
    check(cfg.stt.model == "large-v3-turbo" and cfg.stt.device == "cuda", "stt varsayılanları")
    check(cfg.stt.input_device == "", "stt.input_device varsayılanı boş (sistem varsayılanı)")
    check(cfg.stt.auto_stop_silence_s == 0.9, "stt.auto_stop_silence_s = 0.9")
    check(cfg.tts.voice == "Tolga" and cfg.tts.rate == 0, "tts varsayılanları")
    check(cfg.vision.grid_px == 50 and cfg.vision.jpeg_quality == 85, "vision varsayılanları")
    check(cfg.agent.max_steps == 12, "agent.max_steps = 12")
    check(cfg.agent.language == "tr", "agent.language = tr")
    check(
        cfg.safety.allowed_apps == ["*"] and cfg.safety.auto_explicit is True,
        "kayıtlı uygulamalar ve doğrudan komutlar etkin",
    )
    check(cfg.safety.confirm_timeout_s == 30, "onay zaman aşımı 30 sn")
    check(cfg.logging.keep_screenshots is False, "keep_screenshots varsayılan false")
    check(resolve_path("logs") == REPO_ROOT / "logs", "göreli yollar REPO_ROOT'a çözülür")
    check(REPO_ROOT == ROOT, "REPO_ROOT proje kökü")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        bad = tmp / "bad_steps.yaml"
        bad.write_text("agent:\n  max_steps: 50\n", encoding="utf-8")
        expect_error(lambda: load_config(bad), "max_steps=50 reddedilir")

        bad2 = tmp / "bad_grid.yaml"
        bad2.write_text("vision:\n  grid_px: 10\n", encoding="utf-8")
        expect_error(lambda: load_config(bad2), "grid_px=10 reddedilir")

        bad3 = tmp / "bad_url.yaml"
        bad3.write_text("ollama:\n  url: ftp://localhost\n", encoding="utf-8")
        expect_error(lambda: load_config(bad3), "http olmayan url reddedilir")

        bad4 = tmp / "bad_steps_type.yaml"
        bad4.write_text("agent:\n  max_steps: 'oniki'\n", encoding="utf-8")
        expect_error(lambda: load_config(bad4), "metin max_steps reddedilir")

        expect_error(lambda: load_config(tmp / "yok.yaml"), "olmayan dosya anlaşılır hata verir")

        bad5 = tmp / "bad_silence.yaml"
        bad5.write_text("stt:\n  auto_stop_silence_s: 99\n", encoding="utf-8")
        expect_error(lambda: load_config(bad5), "auto_stop_silence_s=99 reddedilir")

        partial = tmp / "partial.yaml"
        partial.write_text(
            "ollama:\n  model: gemma3:12b\nbilinmeyen_bolum:\n  x: 1\nagent:\n  max_steps: 5\n",
            encoding="utf-8",
        )
        pcfg = load_config(partial)
        check(pcfg.ollama.model == "gemma3:12b", "özel model okunur")
        check(pcfg.ollama.num_ctx == 8192, "eksik alan varsayılanla dolar")
        check(pcfg.agent.max_steps == 5, "özel max_steps okunur")
        check(pcfg.stt.model == "large-v3-turbo", "eksik bölüm varsayılanla dolar")
        check("bilinmeyen_bolum" not in pcfg, "bilinmeyen bölüm yok sayılır")
        check("bilinmeyen_bolum" not in dict(pcfg), "bilinmeyen anahtar yok sayılır")

        env_cfg = tmp / "env.yaml"
        env_cfg.write_text("tts:\n  voice: Emel\nagent:\n  max_steps: 7\n", encoding="utf-8")
        old = os.environ.get(ENV_CONFIG_VAR)
        os.environ[ENV_CONFIG_VAR] = str(env_cfg)
        try:
            ecfg = load_config()
            check(ecfg.tts.voice == "Emel" and ecfg.agent.max_steps == 7, "PC_ASISTANT_CONFIG ortam değişkeni")
        finally:
            if old is None:
                os.environ.pop(ENV_CONFIG_VAR, None)
            else:
                os.environ[ENV_CONFIG_VAR] = old

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_config():
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
