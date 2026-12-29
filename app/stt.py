"""Mikrofon kaydı (sounddevice) ve faster-whisper ile Türkçe konuşma tanıma."""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
SILENCE_RMS_THRESHOLD = 0.005
VOICE_RMS_THRESHOLD = 0.008
_DLL_HANDLES: list = []
_DLL_DIRS_ADDED = False


def _add_nvidia_dll_dirs() -> None:
    """pip ile kurulan nvidia-cublas-cu12 / nvidia-cudnn-cu12 DLL klasörlerini ekler."""
    global _DLL_DIRS_ADDED
    if _DLL_DIRS_ADDED or sys.platform != "win32":
        return
    _DLL_DIRS_ADDED = True
    try:
        import importlib.util

        spec = importlib.util.find_spec("nvidia")
        if spec is None or not spec.submodule_search_locations:
            return
        root = Path(next(iter(spec.submodule_search_locations)))
        for sub in ("cublas", "cudnn", "cuda_nvrtc"):
            bin_dir = root / sub / "bin"
            if not bin_dir.is_dir():
                continue
            try:
                _DLL_HANDLES.append(os.add_dll_directory(str(bin_dir)))
            except Exception:
                pass
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


class STTError(RuntimeError):
    """Konuşma tanıma / kayıt hatası."""


def rms(audio: np.ndarray) -> float:
    if audio is None or len(audio) == 0:
        return 0.0
    data = np.asarray(audio, dtype=np.float32)
    return float(np.sqrt(np.mean(np.square(data))))


def duration_seconds(audio: np.ndarray, samplerate: int = SAMPLE_RATE) -> float:
    if audio is None or len(audio) == 0:
        return 0.0
    return float(len(audio)) / float(samplerate)


def list_input_devices() -> list[tuple[int, str, int]]:
    """Giriş kanalı olan ses aygıtlarını listeler."""
    try:
        import sounddevice as sd

        result = []
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) > 0:
                result.append((idx, str(dev.get("name", "")), int(dev["max_input_channels"])))
        return result
    except Exception as exc:
        raise STTError(f"Ses aygıtları listelenemedi: {exc}") from exc


class Recorder:
    """Bas-aç/kapa mikrofon kaydı; max_seconds veya sessizlik dolunca kendiliğinden durur.

    device: None/"" = sistem varsayılanı; int veya rakam = aygıt indeksi; metin = ad parçası.
    16 kHz desteklenmezse aygıtın doğal örnekleme hızıyla kaydedip yazılımla 16 kHz'e çevirir.
    """

    def __init__(
        self,
        max_seconds: float = 30.0,
        samplerate: int = SAMPLE_RATE,
        device=None,
        auto_stop_silence_s: float = 0.0,
    ):
        self.max_seconds = float(max_seconds)
        self.samplerate = int(samplerate)
        self.device = device
        self.auto_stop_silence_s = float(auto_stop_silence_s or 0.0)
        self._stream = None
        self._frames: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._recording = False
        self._auto_stopped = False
        self._timer: threading.Timer | None = None
        self._result: np.ndarray | None = None
        self._started_at = 0.0
        self._capture_samplerate = int(samplerate)
        self._device_used: int | None = None
        self._voice_seen = False
        self._last_voice_at = 0.0

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def auto_stopped(self) -> bool:
        return self._auto_stopped

    @property
    def device_used(self) -> int | None:
        return self._device_used

    @property
    def capture_samplerate(self) -> int:
        return self._capture_samplerate

    def elapsed(self) -> float:
        if not self._recording:
            return 0.0
        return max(0.0, time.monotonic() - self._started_at)

    def _resolve_device(self, sd):
        dev = self.device
        if dev is None or (isinstance(dev, str) and not dev.strip()):
            return None
        if isinstance(dev, bool):
            return None
        if isinstance(dev, int):
            return dev
        text = str(dev).strip()
        if text.casefold() in ("default", "varsayılan", "varsayılan aygıt"):
            return None
        if text.isdigit():
            return int(text)
        target = text.casefold()
        for idx, dev_info in enumerate(sd.query_devices()):
            if int(dev_info.get("max_input_channels", 0)) > 0 and target in str(dev_info.get("name", "")).casefold():
                return idx
        raise STTError(
            f"Mikrofon bulunamadı: {dev!r}. 'main.py --list-mics' ile aygıtları listeleyebilirsiniz."
        )

    def start(self) -> None:
        if self._recording:
            raise STTError("Kayıt zaten sürüyor.")
        import sounddevice as sd

        device_index = self._resolve_device(sd)
        native_sr = self.samplerate
        max_ch = 1
        try:
            if device_index is None:
                info = sd.query_devices(kind="input")
            else:
                info = sd.query_devices(device_index, "input")
            native_sr = int(round(float(info.get("default_samplerate") or self.samplerate)))
            max_ch = max(1, int(info.get("max_input_channels", 1)))
        except Exception:
            pass

        attempts: list[tuple[int, int]] = [(self.samplerate, 1)]
        if native_sr != self.samplerate:
            if max_ch >= 2:
                attempts.append((native_sr, 2))
            attempts.append((native_sr, 1))
        elif max_ch >= 2:
            attempts.append((self.samplerate, 2))

        with self._lock:
            self._frames = []
            self._result = None
            self._auto_stopped = False
            self._voice_seen = False
            self._last_voice_at = 0.0
            self._recording = True
            self._started_at = time.monotonic()

        stream = None
        last_exc: Exception | None = None
        used_sr = self.samplerate
        for sr, ch in attempts:
            try:
                stream = sd.InputStream(
                    samplerate=sr,
                    channels=ch,
                    dtype="int16",
                    device=device_index,
                    callback=self._callback,
                )
                stream.start()
                used_sr = sr
                break
            except Exception as exc:
                last_exc = exc
                stream = None
        if stream is None:
            with self._lock:
                self._recording = False
                self._stream = None
            raise STTError(
                f"Mikrofon başlatılamadı: {last_exc}. Varsayılan giriş aygıtını ve mikrofon iznini kontrol edin."
            )

        with self._lock:
            self._stream = stream
            self._capture_samplerate = used_sr
            self._device_used = device_index
        self._timer = threading.Timer(self.max_seconds, self._on_timer)
        self._timer.daemon = True
        self._timer.start()

    def _callback(self, indata, frames, time_info, status) -> None:
        chunk = indata.astype(np.float32) / 32768.0
        if chunk.ndim > 1:
            chunk = chunk.mean(axis=1)
        now = time.monotonic()
        with self._lock:
            if not self._recording:
                return
            # int16 akış, bazı Windows sürücülerindeki float32 dönüşüm hatasını önler.
            self._frames.append(chunk)
            if self.auto_stop_silence_s > 0 and len(chunk) > 0:
                level = float(np.sqrt(np.mean(np.square(chunk))))
                if level >= VOICE_RMS_THRESHOLD:
                    self._voice_seen = True
                    self._last_voice_at = now

    def should_auto_stop(self) -> bool:
        """Konuşma duyulduktan sonra auto_stop_silence_s kadar sessizlik olduysa True."""
        if self.auto_stop_silence_s <= 0:
            return False
        with self._lock:
            if not self._recording or not self._voice_seen:
                return False
            return (time.monotonic() - self._last_voice_at) >= self.auto_stop_silence_s

    def _on_timer(self) -> None:
        with self._lock:
            if not self._recording:
                return
            self._auto_stopped = True
        self._finish()

    def _concat_and_resample(self, frames: list[np.ndarray]) -> np.ndarray:
        if not frames:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate(frames).astype(np.float32)
        capture_sr = self._capture_samplerate
        if capture_sr != SAMPLE_RATE and len(audio) > 1:
            new_len = max(1, int(round(len(audio) * SAMPLE_RATE / capture_sr)))
            audio = np.interp(
                np.linspace(0, len(audio) - 1, new_len), np.arange(len(audio)), audio
            ).astype(np.float32)
        return audio

    def _finish(self) -> np.ndarray:
        stream = None
        timer = None
        with self._lock:
            if not self._recording and self._result is not None:
                return self._result
            was_recording = self._recording
            self._recording = False
            stream = self._stream
            self._stream = None
            frames = self._frames
            self._frames = []
            timer = self._timer
            self._timer = None
            if was_recording or self._result is None:
                self._result = self._concat_and_resample(frames)
            result = self._result
        if timer is not None:
            timer.cancel()
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        return result if result is not None else np.zeros(0, dtype=np.float32)

    def stop(self) -> np.ndarray:
        """Kaydı bitirir ve 16 kHz float32 mono diziyi döndürür."""
        with self._lock:
            recording = self._recording
            has_result = self._result is not None
        if not recording and not has_result:
            return np.zeros(0, dtype=np.float32)
        if not recording and has_result:
            return self._result
        return self._finish()

    def cancel(self) -> None:
        """Kaydı atar; kaydedilen sesi döndürmez."""
        with self._lock:
            timer = self._timer
            self._timer = None
            self._recording = False
            stream = self._stream
            self._stream = None
            self._frames = []
            self._result = np.zeros(0, dtype=np.float32)
        if timer is not None:
            timer.cancel()
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass


class Transcriber:
    """faster-whisper modelini bir kez yükler ve Türkçe transkripsiyon yapar."""

    def __init__(self, cfg=None):
        if cfg is not None:
            self.model_name = str(cfg.stt.model)
            self.device = str(cfg.stt.device)
            self.compute_type = str(cfg.stt.compute_type)
            self.language = str(cfg.stt.language)
        else:
            self.model_name = "large-v3-turbo"
            self.device = "cuda"
            self.compute_type = "float16"
            self.language = "tr"
        self._model = None
        self._lock = threading.RLock()
        self.loaded_with: tuple[str, str, str] | None = None
        self.fallback_used = False
        self.last_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self, log=print) -> None:
        with self._lock:
            if self._model is not None:
                return
            _add_nvidia_dll_dirs()
            from faster_whisper import WhisperModel

            try:
                self._model = WhisperModel(
                    self.model_name, device=self.device, compute_type=self.compute_type
                )
                self.loaded_with = (self.model_name, self.device, self.compute_type)
            except Exception as exc:
                if self.device != "cuda":
                    raise STTError(
                        f"Konuşma tanıma modeli yüklenemedi ({self.model_name}): {exc}"
                    ) from exc
                log(
                    "Uyarı: CUDA ile Whisper yüklenemedi "
                    f"({type(exc).__name__}: {exc}); CPU int8 + small modeline geçiliyor."
                )
                try:
                    self._model = WhisperModel("small", device="cpu", compute_type="int8")
                except Exception as exc2:
                    raise STTError(f"Konuşma tanıma modeli yüklenemedi: {exc2}") from exc2
                self.loaded_with = ("small", "cpu", "int8")
                self.fallback_used = True
            self._warmup()

    def _warmup(self) -> None:
        try:
            audio = np.zeros(int(SAMPLE_RATE * 0.5), dtype=np.float32)
            segments, _info = self._model.transcribe(
                audio, language=self.language, beam_size=1, vad_filter=True, condition_on_previous_text=False
            )
            for _ in segments:
                pass
        except Exception:
            pass

    def is_silent(self, audio: np.ndarray) -> bool:
        if rms(audio) >= SILENCE_RMS_THRESHOLD:
            return False
        # Uzun sessizlik kısa bir sözcüğün ortalama seviyesini düşürebilir.
        if audio is None:
            return True
        n = SAMPLE_RATE // 20
        samples = np.asarray(audio, dtype=np.float32).ravel()
        blocks = samples[:len(samples) // n * n].reshape(-1, n)
        levels = np.sqrt(np.mean(blocks ** 2, axis=1))
        return np.count_nonzero(levels >= VOICE_RMS_THRESHOLD) < 3

    def transcribe(self, audio: np.ndarray) -> str:
        """16 kHz float32 mono diziyi Türkçe metne çevirir."""
        if audio is None or len(audio) == 0:
            return ""
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if duration_seconds(data) < 0.2:
            return ""
        if self.is_silent(data):
            return ""
        if self._model is None:
            self.load()
        try:
            with self._lock:
                segments, _info = self._model.transcribe(
                    data,
                    language=self.language,
                    initial_prompt=("Google Chrome aç. ChatGPT sayfasını aşağıya kaydır. "
                                    "Not Defteri, Dosya Gezgini, Paint. İndirilenler klasörünü aç."
                                    if self.language == "tr" else None),
                    beam_size=5,
                    vad_filter=True,
                    condition_on_previous_text=False,
                )
                text = "".join(segment.text for segment in segments)
            return " ".join(text.split()).strip()
        except Exception as exc:
            self.last_error = str(exc)
            raise STTError(f"Konuşma tanıma başarısız: {exc}") from exc
