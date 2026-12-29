# PC Asistant

Yerel modelle Türkçe konuşan ve anlayan, ekranı gören ve güvenlik sınırları içinde masaüstünü yönetebilen bir masaüstü asistan prototipi.

## Özellikler

- **Sesli komut:** Mikrofon üzerinden Türkçe komut (faster-whisper `large-v3-turbo`, GPU).
- **Ekran görme:** 1920×1080 ekran görüntüsü, 100 px koordinat ızgarası, Gemma 3 4B (Ollama üzerinden).
- **Eylem kontrolü:** PyAutoGUI ile Not Defteri, Hesap Makinesi, Paint, Dosya Gezgini işlemleri; panoyla Türkçe karakterler.
- **Sesli yanıt:** Windows OneCore "Microsoft Tolga" Türkçe sesi (WinRT), durdurulabilir.
- **Güvenlik:** İzin listesi, risk sınıflandırıcı, onay penceresi, FAILSAFE, `Esc` durdurma, adım/süre sınırı.
- **Canlı web araştırması** — “Kapadokya’yı araştır” veya “Şunu araştır: güneş enerjisi” deyin. Chrome aramayı ve okunabilen iki ayrı alan adından kaynakları gösterir. Asistan günlüğünde her sayfanın bağlantısı ve yerel Gemma modelinin Türkçe özeti görünür.
- Arama Bing üzerinden yapılır. Arama sonuçları alınamazsa Türkçe Vikipedi denenir. Araştırma internet gerektirir ve sorgu dış hizmete gönderilir. Model yalnızca seçilmiş paragrafları okur. Güncel veya önemli ayrıntıları bağlantılardan kontrol edin.
- Durdur düğmesi sonraki sayfaların açılmasını engeller. Açılan sekmeler tarayıcıda kalır.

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
- `safety.allowed_apps: ["*"]` ile Başlat menüsündeki uygulamalar adlarıyla açılır. Örneğin “Terminali aç” ve “OpenCode aç”. İzinleri daraltmak için Ayarlar'da yıldız yerine uygulama adlarını virgülle ayırın.
- `safety.auto_explicit: true` açık komutları yeniden sormadan uygular. Ayarlar'dan “Açık komutlar onaysız” değerini “hayır” yaparak önceki onay akışına dönebilirsiniz.

## Güvenlik

- “Masaüstündeki deneme.txt dosyasını sil” veya “C:\Test\deneme.txt sil” komutu dosyayı onaysız, Geri Dönüşüm Kutusu'na göndermeden kalıcı olarak siler. Ses tanıma hata yapabilir.
- Kopyalama ve taşıma için iki tam yol kullanın. Örnek komut `"C:\Test\a.txt" "C:\Test\b.txt" kopyala`. Mevcut hedefin üzerine yazılabilir.
- Modelin kendi seçtiği riskli hedefler için onay denetimi sürer. Sistem dizinlerine uygulanan dosya kısıtları, engellenen sistem kısayolları ve durdurma düğmesi korunur.
- Uygulama açma işlemi yönetici yetkisi vermez. Başlat menüsüne komut satırı parametresi gönderilmez.
- Ekran ve ses yerel olarak işlenir. Tarayıcı aramaları ve web adresleri ilgili hizmetlere iletilir. Görev günlükleri komutları ve hedef yollarını içerebilir.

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

## Testler

Tüm 7 pytest testi geçiyor:

- `test_config` — yapılandırma yükleme ve doğrulama
- `test_vision` — ekran görüntüsü + ızgara
- `test_tts` — Tolga sesiyle okuma ve `stop()` ile kesme
- `test_stt` — faster-whisper `large-v3-turbo` GPU transkripsiyonu (5/5 Türkçe cümle doğru)
- `test_actions` — Not Defteri + Türkçe karakterler, engellenen eylemler
- `test_brain` — Gemma JSON eylem üretimi, bozuk JSON düzeltme
- `test_safety` — izin listesi, onay/engel kuralları (31 test)

Çalıştır: `.\.venv\Scripts\python.exe -m pytest tests/`

## Sürümler

- **v1.9**: `ui.py` `__hash__`/`__eq__` konum düzeltmesi — arayüz bileşenleri oluşuyor, `btn_talk` hatası giderildi
- **v1.8**: customtkinter pencere hash hatası düzeltildi (`ui.py` `__hash__`/`__eq__`)
- **v1.7**: `--language` CLI flag'i (tr/en override), İngilizce çalışma testi başarılı
- **v1.6**: `test_actions` Notepad izolasyon düzeltmesi, full pytest suite 7/7 geçiyor
- **v1.5**: `test_ui.py` kaldırıldı, İngilizce dil desteği ve test eşik düzeltmeleri
- **v1.4**: İngilizce dil desteği (`agent.language: tr|en`), dilden bağımsız sistem istemi, TTS ses seçimi, test eşik ayarları
- **v1.3**: `test_actions` pytest uyumlu, tüm 7 test geçiyor
- **v1.2**: Aynı eylem 3 kez tekrar edildiğinde görev durdurma (`agent.py`), `--task` modunda donma engeli
- **v1.1**: pytest uyumluluğu tamamlandı, tüm testler geçiyor
- **v1.0**: pytest uyumluluğu, `config.yaml` grid/model değerleri güncellendi
- **v0.5**: Sistem tepsisi (`pystray`), PyInstaller `build.bat`
- **v0.4**: OCR ekran metni okuma (`ocr_read`), `pytesseract` + `pyinstaller`
- **v0.3**: Dosya işlemleri (`copy_file`, `move_file`, `delete_file`), tarayıcı otomasyonu (`open_browser`), güvenlik kuralları
- **v0.2**: Izgara 50 px, `max_width: 1280`, few-shot prompt, ayar penceresi, sessiz mod
- **v0.1.0**: İlk sürüm — 6 modül, agent, safety, ui, main, testler, dokümantasyon

## Planlama

`planlamalar/` klasöründe 6 PDF (genel plan + 5 faz) mevcuttur.
