"""Windows OneCore (WinRT) sesleriyle Türkçe seslendirme; durdurulabilir."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import threading
import wave
import winsound
from pathlib import Path

MAX_TEXT_CHARS = 500


class TTSError(RuntimeError):
    """Seslendirme hatası."""


def list_voices() -> list[tuple[str, str]]:
    """Kurulu WinRT seslerini (görünen ad, dil) listeler."""
    try:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer

        return [(v.display_name, v.language) for v in SpeechSynthesizer.all_voices]
    except Exception as exc:
        raise TTSError(f"WinRT sesleri listelenemedi: {exc}") from exc


class Speaker:
    """WinRT SpeechSynthesizer + winsound ile durdurulabilir konuşma."""

    def __init__(self, cfg=None):
        if cfg is not None:
            self.voice_name = str(cfg.tts.voice)
            raw_rate = float(cfg.tts.rate)
            self.enabled = bool(getattr(cfg.tts, "enabled", True))
            self.language = str(getattr(cfg.agent, "language", "tr"))
        else:
            self.voice_name = "Tolga"
            raw_rate = 0.0
            self.enabled = True
            self.language = "tr"
        # config: 0 = normal; aksi halde WinRT speaking_rate çarpanı (0.5-3.0)
        self.rate = 1.0 if raw_rate == 0 else max(0.5, min(3.0, raw_rate))
        self.last_error: str | None = None
        self._speaking = threading.Event()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._temp_dir = Path(tempfile.gettempdir()) / "pc-asistant-tts"
        self._seq = 0
        self._lock = threading.Lock()

    # ----- Sentez -----
    def _pick_voice(self):
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer

        voices = list(SpeechSynthesizer.all_voices)
        wanted = self.voice_name.strip().casefold()
        if wanted:
            for v in voices:
                if wanted in (v.display_name or "").casefold():
                    return v
        target_lang = "en" if self.language == "en" else "tr"
        for v in voices:
            if (v.language or "").casefold().startswith(target_lang):
                return v
        names = ", ".join(f"{v.display_name} ({v.language})" for v in voices) or "yok"
        dil_adi = "İngilizce" if self.language == "en" else "Türkçe"
        raise TTSError(
            f"{dil_adi} ses bulunamadı (tts.voice={self.voice_name!r}, dil={self.language}). Kurulu sesler: {names}. "
            "Ayarlar > Saat ve Dil > Konuşma > Sesler bölümünden ilgili dili ekleyin."
        )

    async def _synthesize_bytes(self, text: str) -> bytes:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        from winrt.windows.storage.streams import DataReader

        synth = SpeechSynthesizer()
        synth.voice = self._pick_voice()
        try:
            synth.options.speaking_rate = self.rate
        except Exception:
            pass
        stream = await synth.synthesize_text_to_stream_async(text)
        size = int(stream.size)
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        buf = bytearray(size)
        reader.read_bytes(buf)
        try:
            reader.close()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass
        return bytes(buf)

    def synthesize_wav(self, text: str, path: str | Path | None = None) -> str:
        """Metni WAV dosyasına sentezler (çalmaz) ve dosya yolunu döndürür."""
        clean = (text or "").strip()
        if not clean:
            raise TTSError("Seslendirilecek metin boş.")
        if len(clean) > MAX_TEXT_CHARS:
            clean = clean[:MAX_TEXT_CHARS]
        try:
            data = asyncio.run(self._synthesize_bytes(clean))
        except TTSError:
            raise
        except Exception as exc:
            raise TTSError(f"Seslendirme sentezi başarısız: {exc}") from exc
        if path is None:
            self._temp_dir.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self._seq += 1
                out = self._temp_dir / f"tts-{self._seq}.wav"
        else:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return str(out)

    # ----- Oynatma -----
    @staticmethod
    def _wav_duration(path: str) -> float:
        try:
            with wave.open(path, "rb") as w:
                rate = w.getframerate() or 16000
                return w.getnframes() / float(rate)
        except Exception:
            return 5.0

    def _worker(self, text: str, cancel: threading.Event) -> None:
        path = None
        try:
            path = self.synthesize_wav(text)
            duration = self._wav_duration(path)
            with self._lock:
                if cancel.is_set():
                    return
                # SND_ASYNC: çağrı hemen döner; stop() PlaySound(None, 0) ile anında keser.
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            # Doğal bitişi bekle; stop() gelirse cancel olayı beklemi anında uyandırır.
            cancel.wait(timeout=duration + 0.5)
            if not cancel.is_set():
                try:
                    winsound.PlaySound(None, 0)
                except Exception:
                    pass
        except Exception as exc:
            self.last_error = str(exc)
        finally:
            self._speaking.clear()
            if path:
                try:
                    Path(path).unlink(missing_ok=True)
                except Exception:
                    pass

    def speak(self, text: str) -> bool:
        """Metni arka plan iş parçacığında seslendirir; hemen döner."""
        clean = (text or "").strip()
        if not self.enabled or not clean:
            return False
        self.stop()
        self.last_error = None
        with self._lock:
            self._cancel = threading.Event()
            cancel = self._cancel
        self._speaking.set()
        self._thread = threading.Thread(
            target=self._worker, args=(clean, cancel), daemon=True, name="tts-worker"
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        """Çalmayı anında keser ve bekleyen sentezi iptal eder."""
        with self._lock:
            self._cancel.set()
            try:
                winsound.PlaySound(None, 0)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._speaking.clear()

    def is_speaking(self) -> bool:
        thread = self._thread
        return self._speaking.is_set() and (thread is not None and thread.is_alive())

    def wait(self, timeout: float | None = None) -> bool:
        """Konuşma bitene kadar bekler; bitmişse True döner."""
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout=timeout)
        return not thread.is_alive()

    def cleanup(self) -> None:
        self.stop()
        try:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
        except Exception:
            pass
