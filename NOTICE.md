# Üçüncü Taraf Bileşenler ve Lisanslar

Aşağıdaki tablo, PC Asistant projesinde kullanılan üçüncü taraf yazılımları, kütüphaneleri ve model ağırlıklarını listeler. Model ağırlıkları ve çalıştırılabilir dosyalar repoda dağıtılmaz; kullanıcı bunları resmi kaynaklardan indirir.

| Bileşen | Lisans | Kullanım | Not |
|---|---|---|---|
| Gemma 3 4B / 12B (model ağırlıkları) | Gemma Terms of Use | Yerel çıkarım | Google Gemma kullanım şartları ve kullanım politikası geçerli. Ollama ile indirilir, repoda tutulmaz. |
| Ollama | MIT | Model sunucusu | Ayrı kurulum; kaynak kodu repoda yok. |
| OpenAI Whisper (mimari) | MIT | Konuşma tanıma | Model ağırlıkları faster-whisper tarafından indirilir. |
| faster-whisper | MIT | STT motoru | CTranslate2 (MIT), tokenizers (Apache-2.0), huggingface-hub (Apache-2.0) bağımlılıklarıyla gelir. |
| PyAutoGUI | BSD-3-Clause | Fare/klavye kontrolü | PyGetWindow, PyScreeze vb. bağımlılıklar. |
| Pillow | MIT-CMU | Görüntü işleme | — |
| mss | MIT | Ekran görüntüsü | — |
| sounddevice | MIT | Mikrofon | PortAudio (MIT) içerir. |
| NumPy | BSD-3-Clause | Ses dizileri | — |
| customtkinter | MIT | Arayüz | Tkinter (Python PSF lisansı) kullanır. |
| requests | Apache-2.0 | Ollama HTTP istemcisi | — |
| PyYAML | MIT | Yapılandırma | — |
| pyperclip | BSD-3-Clause | Pano | — |
| keyboard | MIT | Kısayollar | — |
| pywinrt (winrt-*) | MIT | WinRT TTS erişimi | Python paketleri. |
| FFmpeg (opsiyonel) | LGPL / GPL (derlemeye göre) | Ses dönüştürme | Ayrı kurulum; repoda dağıtılmaz. |
| Microsoft Tolga sesi | Windows lisansı | Türkçe TTS | OneCore sesi olarak işletim sistemiyle gelir; yeniden dağıtılamaz, ayrı kurulum gerekmez. |
| Python 3.12 | PSF License | Çalışma ortamı | Ayrı kurulum. |

## Proje lisansı

PC Asistant kaynak kodu **MIT** lisansıyla lisanslanmıştır (`LICENSE`).
