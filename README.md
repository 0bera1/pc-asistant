# PC Asistant

Tamamen yerel, Türkçe konuşan ve anlayan, ekranı gören ve güvenlik sınırları içinde masaüstünü yönetebilen bir masaüstü asistan prototipi.

## Özellikler

- **Sesli komut:** Mikrofon üzerinden Türkçe komut (faster-whisper `large-v3-turbo`, GPU).
- **Ekran görme:** 1920×1080 ekran görüntüsü, 100 px koordinat ızgarası, Gemma 3 4B (Ollama üzerinden).
- **Eylem kontrolü:** PyAutoGUI ile Not Defteri, Hesap Makinesi, Paint, Dosya Gezgini işlemleri; panoyla Türkçe karakterler.
- **Sesli yanıt:** Windows OneCore "Microsoft Tolga" Türkçe sesi (WinRT), durdurulabilir.
- **Güvenlik:** İzin listesi, risk sınıflandırıcı, onay penceresi, FAILSAFE, `Esc` durdurma, adım/süre sınırı.
- **Tamamen yerel:** Bulut API ücreti yok; model ve araçlar yerelde çalışır.

## Donanım gereksinimleri

Önerilen (bu makinede test edildi): RTX 4070 12 GB + 32 GB RAM + Ryzen 7 5700X.
Asgari: 8 GB VRAM veya 16 GB RAM + CPU (daha yavaş, 4B Q4).
Disk: ~10 GB boş yer (ilk kurulumda ~5–6 GB indirme).

## Kurulum

1. Python 3.12 kur: `winget install Python.Python.3.12`
2. Sanal ortam: `py -3.12 -m venv .venv`
3. Bağımlılıklar: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`
4. Ollama: `winget install Ollama.Ollama`, sonra `ollama pull gemma3:4b` (veya `gemma3:12b`)
5. `config.yaml`'daki modeli kontrol et; ilk çalıştırma: `.\.venv\Scripts\python.exe main.py`

## Kullanım

`.\.venv\Scripts\python.exe main.py` → "Konuş" düğmesine bas, komutu söyle. "Durdur" ile her zaman iptal edebilirsin.

Hata ayıklama (UI'sız): `.\.venv\Scripts\python.exe main.py --task "Not Defteri'ni aç."`

## Yapılandırma (`config.yaml`)

- `ollama.model`: `gemma3:4b` veya `gemma3:12b`
- `stt.device`: `cuda` (GPU) veya `cpu`
- `tts.voice`: `Tolga` (OneCore Türkçe)
- `safety.allowed_apps`: `notepad, calc, mspaint, explorer`

## Güvenlik

- Yalnızca izinli uygulamalar ve eylemler çalışır.
- Riskli eylemler (alt+f4, delete, win tuşu vb.) engellenir veya onay istenir.
- Ekran görüntüleri ve ses kayıtları varsayılan olarak diske yazılmaz.
- Hiçbir veri bilgisayardan çıkmaz.

## Proje yapısı

```
app/          config.py, stt.py, tts.py, vision.py, brain.py, actions.py, agent.py, safety.py, ui.py
main.py       Giriş noktası (--task, --debug, --no-tts, --config)
config.yaml   Yapılandırma
requirements.txt Bağımlılıklar
tests/        Modül testleri (config, vision, tts, stt, brain, actions, safety)
logs/         Ajan günlükleri (git'e girmez)
planlamalar/  6 faz planlama PDF'i
docs/         Test ve güvenlik raporları
```

## Lisans

Proje kodu: **MIT** (`LICENSE`).
Üçüncü taraf bileşenler: `NOTICE.md` dosyasında listelenmiştir. Gemma 3 model ağırlıkları Google Gemma Terms of Use kapsamındadır ve repoda dağıtılmaz.

## Planlama

`planlamalar/` klasöründe 6 PDF (genel plan + 5 faz) mevcuttur.
