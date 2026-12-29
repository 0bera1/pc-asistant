"""Yapılandırma yükleme, varsayılanlar ve doğrulama."""
from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

import yaml


def _app_root() -> Path:
    """Donmuş (PyInstaller) çalıştırmada exe klasörünü, değilse proje kökünü döndürür."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


REPO_ROOT = _app_root()
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", str(REPO_ROOT)))
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.yaml"
ENV_CONFIG_VAR = "PC_ASISTANT_CONFIG"


class ConfigError(ValueError):
    """Geçersiz veya eksik yapılandırma."""


class ConfigNode(dict):
    """Sözlük ile nokta erişimini birleştirir: cfg.ollama.model."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value

    def copy(self):
        return _to_node(copy.deepcopy(dict(self)))


DEFAULTS = {
    "ollama": {
        "url": "http://localhost:11434",
        "model": "gemma3:4b",
        "num_ctx": 8192,
        "temperature": 0.1,
        "timeout_s": 90,
        "keep_alive": "10m",
    },
    "stt": {
        "model": "large-v3-turbo",
        "device": "cuda",
        "compute_type": "float16",
        "language": "tr",
        "max_seconds": 30,
        "input_device": "",
        "auto_stop_silence_s": 0.9,
    },
    "tts": {
        "voice": "Tolga",
        "rate": 0,
        "enabled": True,
    },
    "vision": {
        "grid_px": 100,
        "jpeg_quality": 85,
        "max_width": 0,
        "save_debug": False,
    },
    "agent": {
        "max_steps": 12,
        "step_timeout_s": 30,
        "total_timeout_s": 120,
        "language": "tr",
    },
    "safety": {
        "auto_explicit": False,
        "allowed_apps": ["notepad", "calc", "mspaint", "explorer"],
        "confirm_timeout_s": 30,
        "keep_last_screenshots": 20,
        "window_keywords": {
            "notepad": ["notepad", "not defteri"],
            "calc": ["calculator", "hesap makinesi"],
            "mspaint": ["paint", "boyama"],
            "explorer": ["explorer", "dosya gezgini"],
        },
    },
    "logging": {
        "dir": "logs",
        "keep_screenshots": False,
    },
}


def _to_node(value):
    if isinstance(value, dict):
        return ConfigNode({k: _to_node(v) for k, v in value.items()})
    if isinstance(value, list):
        return list(value)
    return value


def _merge(defaults, override, prefix=""):
    """Varsayılanlarla yüklenen değerleri birleştirir; bilinmeyen anahtarları atar."""
    result = ConfigNode()
    for key, default in defaults.items():
        if isinstance(override, dict) and key in override and override[key] is not None:
            value = override[key]
            if isinstance(default, dict) and isinstance(value, dict):
                result[key] = _merge(default, value, f"{prefix}{key}.")
            else:
                result[key] = _to_node(copy.deepcopy(value))
        else:
            result[key] = _to_node(copy.deepcopy(default))
    return result


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate(cfg: ConfigNode) -> None:
    def fail(msg: str):
        raise ConfigError(f"Geçersiz yapılandırma: {msg}")

    ollama = cfg.ollama
    if not isinstance(ollama.url, str) or not (
        ollama.url.startswith("http://") or ollama.url.startswith("https://")
    ):
        fail("ollama.url 'http://' veya 'https://' ile başlamalı.")
    if not isinstance(ollama.model, str) or not ollama.model.strip():
        fail("ollama.model boş olamaz.")
    if not _is_int(ollama.num_ctx) or not (1024 <= ollama.num_ctx <= 131072):
        fail("ollama.num_ctx 1024-131072 arasında bir tam sayı olmalı.")
    if not _is_number(ollama.temperature) or not (0.0 <= float(ollama.temperature) <= 2.0):
        fail("ollama.temperature 0.0-2.0 arasında olmalı.")
    if not _is_number(ollama.timeout_s) or not (5 <= float(ollama.timeout_s) <= 600):
        fail("ollama.timeout_s 5-600 saniye arasında olmalı.")
    if not isinstance(ollama.keep_alive, (str, int)):
        fail("ollama.keep_alive metin veya sayı olmalı (örn. '10m').")

    stt = cfg.stt
    if not isinstance(stt.model, str) or not stt.model.strip():
        fail("stt.model boş olamaz.")
    if stt.device not in ("cuda", "cpu"):
        fail("stt.device 'cuda' veya 'cpu' olmalı.")
    if stt.compute_type not in ("float16", "int8", "int8_float16", "float32"):
        fail("stt.compute_type float16, int8, int8_float16 veya float32 olmalı.")
    if not isinstance(stt.language, str) or len(stt.language.strip()) != 2:
        fail("stt.language iki harfli dil kodu olmalı (örn. 'tr').")
    if not _is_number(stt.max_seconds) or not (1 <= float(stt.max_seconds) <= 120):
        fail("stt.max_seconds 1-120 saniye arasında olmalı.")
    if not isinstance(stt.input_device, (str, int)) or isinstance(stt.input_device, bool):
        fail("stt.input_device boş metin (varsayılan), aygıt indeksi veya ad parçası olmalı.")
    if not _is_number(stt.auto_stop_silence_s) or not (0 <= float(stt.auto_stop_silence_s) <= 10):
        fail("stt.auto_stop_silence_s 0-10 saniye arasında olmalı (0 = kapalı).")

    tts = cfg.tts
    if not isinstance(tts.voice, str) or not tts.voice.strip():
        fail("tts.voice boş olamaz.")
    if not _is_number(tts.rate) or not (tts.rate == 0 or 0.5 <= float(tts.rate) <= 3.0):
        fail("tts.rate 0 (normal) veya 0.5-3.0 arasında olmalı.")
    if not isinstance(tts.enabled, bool):
        fail("tts.enabled true/false olmalı.")

    vision = cfg.vision
    if not _is_int(vision.grid_px) or not (25 <= vision.grid_px <= 200):
        fail("vision.grid_px 25-200 piksel arasında bir tam sayı olmalı.")
    if not _is_int(vision.jpeg_quality) or not (30 <= vision.jpeg_quality <= 100):
        fail("vision.jpeg_quality 30-100 arasında bir tam sayı olmalı.")
    if not _is_int(vision.max_width) or vision.max_width < 0:
        fail("vision.max_width 0 (tam çözünürlük) veya pozitif bir tam sayı olmalı.")
    if not isinstance(vision.save_debug, bool):
        fail("vision.save_debug true/false olmalı.")

    agent = cfg.agent
    if not _is_int(agent.max_steps) or not (1 <= agent.max_steps <= 30):
        fail("agent.max_steps 1-30 arasında bir tam sayı olmalı.")
    if not _is_number(agent.step_timeout_s) or not (1 <= float(agent.step_timeout_s) <= 600):
        fail("agent.step_timeout_s 1-600 saniye arasında olmalı.")
    if not _is_number(agent.total_timeout_s) or not (5 <= float(agent.total_timeout_s) <= 3600):
        fail("agent.total_timeout_s 5-3600 saniye arasında olmalı.")
    lang = agent.language
    if not isinstance(lang, str) or lang not in ("tr", "en"):
        fail("agent.language 'tr' veya 'en' olmalı.")

    safety = cfg.safety
    if not isinstance(safety.auto_explicit, bool):
        fail("safety.auto_explicit true veya false olmalı.")
    apps = safety.allowed_apps
    if not isinstance(apps, list):
        fail("safety.allowed_apps bir liste olmalı.")
    normalized = []
    for app in apps:
        if not isinstance(app, str) or not app.strip():
            fail("safety.allowed_apps yalnızca boş olmayan metinler içermeli.")
        normalized.append(app.strip().lower())
    safety.allowed_apps = sorted(set(normalized))
    if not _is_number(safety.confirm_timeout_s) or not (3 <= float(safety.confirm_timeout_s) <= 300):
        fail("safety.confirm_timeout_s 3-300 saniye arasında olmalı.")
    if not _is_int(safety.keep_last_screenshots) or not (0 <= safety.keep_last_screenshots <= 200):
        fail("safety.keep_last_screenshots 0-200 arasında bir tam sayı olmalı.")
    keywords = safety.window_keywords
    if not isinstance(keywords, dict):
        fail("safety.window_keywords bir sözlük olmalı (uygulama -> anahtar kelimeler).")
    clean_keywords = ConfigNode()
    for app, words in keywords.items():
        if not isinstance(words, list):
            fail(f"safety.window_keywords.{app} bir liste olmalı.")
        clean_keywords[str(app).strip().lower()] = [str(w).strip().lower() for w in words if str(w).strip()]
    safety.window_keywords = clean_keywords

    logging_cfg = cfg.logging
    if not isinstance(logging_cfg.dir, str) or not logging_cfg.dir.strip():
        fail("logging.dir boş olamaz.")
    if not isinstance(logging_cfg.keep_screenshots, bool):
        fail("logging.keep_screenshots true/false olmalı.")


def resolve_path(path) -> Path:
    """Göreli yolları proje köküne göre mutlak yola çevirir."""
    p = Path(os.path.expandvars(os.path.expanduser(str(path))))
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p


def resolve_config_path(path=None) -> Path:
    if path:
        return resolve_path(path)
    env_value = os.environ.get(ENV_CONFIG_VAR)
    if env_value:
        return resolve_path(env_value)
    if not DEFAULT_CONFIG_PATH.exists():
        bundled = BUNDLE_ROOT / "config.yaml"
        if bundled.exists() and bundled != DEFAULT_CONFIG_PATH:
            try:
                DEFAULT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
                DEFAULT_CONFIG_PATH.write_bytes(bundled.read_bytes())
            except OSError:
                return bundled
    return DEFAULT_CONFIG_PATH


def load_config(path=None) -> ConfigNode:
    """config.yaml dosyasını okur, varsayılanları doldurur ve doğrular."""
    config_path = resolve_config_path(path)
    if not config_path.exists():
        raise ConfigError(
            f"Yapılandırma dosyası bulunamadı: {config_path}. "
            f"Proje kökünde config.yaml olduğundan emin olun veya {ENV_CONFIG_VAR} değişkenini ayarlayın."
        )
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"config.yaml okunamadı (YAML hatası): {exc}") from exc
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml kök seviyesinde bir sözlük olmalı.")
    cfg = _merge(DEFAULTS, raw)
    _validate(cfg)
    cfg["_path"] = str(config_path)
    return cfg
