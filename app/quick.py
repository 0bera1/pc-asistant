"""Yalnızca tam eşleşen tek adımlı komutlar."""
import re
from urllib.parse import urlencode

from app.brain import Action
from app.file_commands import file_action
from app.research import query_for


APPS = {
    "calc": ("Hesap makinesi", ("hesap makinesi", "hesap makinesini")),
    "notepad": ("Not Defteri", ("defterin", "defteri", "not defterin", "not defteri", "not defterini", "notepad", "notepadi")),
    "mspaint": ("Paint", ("paint", "painti", "boyama", "boyamayı")),
    "explorer": ("Dosya Gezgini", ("dosya gezgini", "dosya gezginini")),
}
BROWSERS = {
    "chrome": ("chrome", "chromeu", "chromeı", "google chrome", "google chromeu"),
    "edge": ("edge", "edgei", "microsoft edge", "microsoft edgei"),
    "firefox": ("firefox", "firefoxu"),
}


def quick_action(task: str) -> Action | None:
    text = task.translate(str.maketrans("İI", "iı")).lower()
    text = " ".join(text.replace("’", "").replace("'", "").split()).rstrip(".!")
    text = text.removeprefix("lütfen ").removesuffix(" lütfen")
    text = text.removeprefix("şimdi ").rstrip("?")
    text = text.replace("i̇", "i")
    if re.fullmatch(r"indir(?:i)?lenler(?:i)?(?: klasörünü| klasörü)? (?:aç|göster)", text):
        return Action("open_folder", {"folder": "downloads"}, say="İndirilenler açıldı.")
    if re.fullmatch(r"masa ?üstü(?:ne gel|ne git|nü göster|ne dön)", text):
        return Action("show_desktop", say="Masaüstü gösterildi.")
    if re.fullmatch(r"masa ?üstü(?:nü| klasörünü)? aç", text):
        return Action("open_folder", {"folder": "desktop"}, say="Masaüstü klasörü açıldı.")
    if text in {"kendini reset at", "kendine reset at", "kendini sıfırla", "sohbeti sıfırla", "sohbeti temizle"}:
        return Action("reset_session")
    if re.search(r"\b(?:bilgisayarı|bilgisayarımı|sistemi) kapat", text):
        return Action("reply", say="Bilgisayarı kapatma yetkim yok. Bu komutla bilgisayara müdahale etmem.")
    if text in {"open kodachi", "open kod aç", "open code aç", "opencode aç", "opencodeu aç"}:
        return Action("open_app", {"app": "opencode"}, say="OpenCode başlatma isteği gönderildi.")
    if re.fullmatch(r"(?:görev çubuğundaki )?(?:windows )?terminali? (?:aç|başlat)", text):
        return Action("open_app", {"app": "terminal"}, say="Terminal başlatma isteği gönderildi.")
    if text in {"kitap sitesini aç", "kitap sitesine gir", "kitap aç"}:
        return Action("reply", say="GitHub'ı mı yoksa bir kitap sitesini mi kastettin? GitHub için ‘GitHub sitesini aç’ diyebilirsin.")
    if re.fullmatch(r"(?:benimle )?(?:konuş|sohbet et|konuşabilir misin|sohbet edebilir misin|konuşalım)", text):
        return Action("chat")
    search = re.fullmatch(r"googleda (.+) (?:ara|arat|aradı|araştır)", text)
    if search:
        url = "https://www.google.com/search?" + urlencode({"q": search[1]})
        return Action("open_browser", {"browser": "chrome", "url": url}, say="Arama açıldı.")
    weather = re.fullmatch(r"([\w -]{1,65}) hava durumunu (?:aç|göster|ara)", text)
    if weather:
        place = " ".join(weather[1].replace("-", " ").split())
        url = "https://www.google.com/search?" + urlencode({"q": place + " hava durumu"})
        return Action("open_browser", {"browser": "chrome", "url": url}, say="Hava durumu araması açıldı.")
    github = re.sub(r"\b(?:git ?hub|gitap|git hap|githup)\b", "github", text)
    profile = re.fullmatch(r"([a-z0-9ıüöçşğ -]+) github (?:hesabına gir|profilini aç|hesabını aç)", github)
    if profile:
        digits = dict(zip("sıfır bir iki üç dört beş altı yedi sekiz dokuz".split(), "0123456789"))
        handle = "".join(digits.get(w, w) for w in profile[1].split())
        if re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?", handle) and "--" not in handle:
            return Action("open_browser", {"browser": "chrome", "url": "https://github.com/" + handle},
                          say=f"{handle} GitHub profili tarayıcıya gönderildi.")
        return Action("reply", say="GitHub kullanıcı adını netleştiremedim. Lütfen metin kutusuna yaz.")
    if github in {"github hesabı aç", "yeni github hesabı aç", "github hesabı oluştur"}:
        return Action("open_browser", {"browser": "chrome", "url": "https://github.com/signup"},
                      say="GitHub kayıt sayfası açıldı. Hesap oluşturma adımları sana ait.")
    if github in {"github aç", "githubı aç", "github sitesini aç", "github hesabımı aç",
                  "github hesabıma gir", "github sitesine gir", "github profilimi aç"}:
        return Action("open_browser", {"browser": "chrome", "url": "https://github.com/"},
                      say="GitHub açıldı.")
    domain = re.fullmatch(r"((?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,24}) (?:aç|sitesini aç)", text)
    if domain:
        return Action("open_browser", {"browser": "chrome", "url": "https://" + domain[1]},
                      say="Adres tarayıcıya gönderildi.")
    if re.fullmatch(r".+ (?:sitesini aç|sitesine gir)", text):
        return Action("reply", say="Site adresini netleştirebilir misin? Örneğin ‘github.com aç’ yazabilirsin.")
    note = re.fullmatch(r"masa ?üstünde (?:yeni )?(?:bir )?(?:not|metin) dosyası oluştur ve (?:ismine|adına|ismini|adını) (.+) koy", text)
    if note:
        return Action("desktop_note", {"name": note[1]}, say="Not dosyası oluşturuldu.")
    if text in ("bu not dosyasını göremiyorum", "not dosyasını göremiyorum"):
        return Action("find_note")
    replace = re.fullmatch(r"not defterindeki (?:yazıları|metni|her şeyi) sil ve (.+) yaz[.!]?", task.strip(), re.I)
    if replace:
        return Action("replace_note", {"text": replace[1]}, say="Not Defteri metni değiştirildi.")
    if text.startswith("not defterindeki ") and ("sil" in text or text.endswith(" yaz")):
        return Action("clarify_note")
    if re.fullmatch(r"ekran(?:ım)?da (?:ne|neler) görüyorsun(?: söyle)?|ekran(?:ımı|ı) (?:anlat|açıkla)", text):
        return Action("describe_screen")
    opening = re.fullmatch(r"(.+) (?:aç|başlat)", text)
    if opening:
        target = opening[1]
        for app, (label, names) in APPS.items():
            if target in names:
                return Action("open_app", {"app": app}, say=f"{label} başlatıldı.")
        for browser, names in BROWSERS.items():
            if target in names:
                return Action("open_browser", {"browser": browser}, say="Tarayıcı başlatıldı.")
        target = target.removeprefix("görev çubuğundaki ").removesuffix(" uygulamasını")
        if not re.search(r"\b(?:ve|sonra|dosyası|klasörü|sayfası|penceresi|dosyasını|klasörünü|sayfasını|penceresini)\b", target):
            return Action("open_app", {"app": target}, say=f"{target} başlatma isteği gönderildi.")
    scroll = re.fullmatch(r"(?:(chat ?gpt) sayfasını |(?:sayfayı|ekranı) )?(aşağı|yukarı)(?:ya)? kaydır", text)
    if scroll:
        params = {"amount": -5 if scroll[2] == "aşağı" else 5}
        if scroll[1]:
            params["target"] = "chatgpt"
        return Action("scroll", params, say="Kaydırıldı.")
    return None


def route_task(task: str) -> Action | None:
    """Yalnız masaüstü eylemi isteyen komutları görsel ajana aktar."""
    topic = query_for(task)
    if topic is not None:
        if not topic:
            return Action("reply", say="Hangi konuyu araştırayım? Konuyu söyleyip sonuna araştır ekleyebilirsin.")
        return Action("research", {"query": topic})
    direct = quick_action(task)
    if direct:
        return direct
    text = task.strip().translate(str.maketrans("İI", "iı")).lower().rstrip(".!?")
    if task.strip().endswith("?") or re.search(
        r"\b(?:nasıl\w*|neden|niçin|nedir|kimdir|nerede|hangi|ne|mısın|misin|musun|müsün|mı|mi|mu|mü)\b", text
    ):
        return Action("conversation")
    file = file_action(task)
    if file:
        return file
    if re.search(r"\bsil$", text):
        return Action("reply", say="Silinecek dosyanın tam yolunu ya da masaüstündeki tam adını belirt.")
    chord = re.fullmatch(r"(ctrl|alt|shift)(?:\+| )([a-z0-9]+|f[0-9]+)(?: tuşlarına)? bas", text)
    if chord:
        return Action("hotkey", {"keys": list(chord.groups())}, say="Kısayol uygulandı.")
    key = re.fullmatch(r"(enter|delete|tab|esc|backspace)(?: tuşuna)? bas", text)
    if key:
        return Action("key", {"key": key[1]}, say="Tuşa basıldı.")
    if re.search(r"\b(?:aç|başlat|tıkla|kaydır|kapat|yaz|oku|sil|göster|sağla|getir|seç|taşı|yapıştır|kopyala|bas|"
                 r"oluştur|gir|git|bul|ara|değiştir|büyüt|küçült|kaydet|indir|sürükle|düzenle|"
                 r"open|click|type|press|scroll|move|copy|delete|read|close|search|launch)\b", text):
        return None
    return Action("conversation")
