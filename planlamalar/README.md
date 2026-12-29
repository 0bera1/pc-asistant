# PC Asistant | Orkestratör mimarisi
**Karar aşaması · Uygulama onayı bekleniyor**
Bu dizindeki altı PDF bu planın baskı sürümüdür. İlk sürümler arşivde saklanır.


---

[00-genel-plan.pdf](00-genel-plan.pdf)

## Bir istek nasıl işe dönüşür?
Asistan Türkçe isteği okur, hangi işlerin gerektiğini belirler ve her işi uygun ajana verir. Kullanıcı tek ekranda adımları, kanıtları ve sonucu izler.

~~~mermaid
flowchart TD
  I[Ses veya yazı] --> O[Orkestratör]
  O --> D[Masaüstü]
  O --> R[Araştırma]
  O --> C[Kod]
  O --> S[Sohbet]
  C --> T[Test ve sürüm]
  D & R & S & T --> V[Sonuç ve canlı günlük]
~~~

### Bugün çalışan düzen
main.py ses ve yazı girişini alıyor. app/quick.py doğrudan komutları ayırıyor. app/agent.py araştırmayı, sohbeti ve masaüstü döngüsünü birlikte yönetiyor. Kod için ayrı çalışma alanı ve otomatik geri alma henüz yok.

### Önerilen değişiklik
Bu işlevler bağımsız görevler olarak çağrılacak. Test ve sürüm ajanı kodun doğru çalıştığını ayrı bir süreçte kontrol edecek. Birden çok ajan aynı anda birden çok model yüklemek zorunda kalmayacak.

**Karar ölçütü**  
Önce mimari ve izin sınırları onaylanır. Bu plan hiçbir modeli indirmez, çalışan EXE’yi veya Git geçmişini değiştirmez.

## Örnek görevler ve kanıtları
Her senaryoda görev sırası, kullanıcıya gösterilen çıktı ve başarısızlık davranışı önceden belirlenir.

**Akış**  
İsteği anla → İşleri sırala → Ajanı seç → Sonucu denetle

### 01   “Terminali aç, sonra OpenCode’u aç.”
Orkestratör iki masaüstü adımı oluşturur. İlk pencerenin göründüğü doğrulanınca ikinci adım başlar. Açık pencere öne getirilir. Uygulama bulunamazsa hata adıyla gösterilir. Terminale ek komut gönderilmez.

### 02   “Python’da bir yapılacaklar uygulaması yaz.”
Kod ajanı seçili projeyi inceler, veri saklama ve arayüz için bir taslak çıkarır. Hedef belirsizse klasörü sorar. Test ajanı ekleme, silme ve tekrar açma senaryolarını geçici verilerle çalıştırır. Sonuç ekranında değişen dosyalar ve test özeti yer alır.

### 03   “SQLite yedeklemeyi araştır ve projeme ekle.”
Araştırma ajanı belgeleri tarayıcıda gösterir. Kod ajanına kaynak bağlantıları ile doğrulanabilir teknik notlar geçer. Kod ajanı örnek veritabanını yedekler. Test ajanı kopyayı açıp satırları karşılaştırır. Gerçek kullanıcı verilerine yazılmaz.

### 04   “Kendini geliştir, yanlış kaydırmayı düzelt.”
Bakım görevi önce hatayı yeniden üretir. Kod ajanı ayrı bir dalda değişiklik önerir. Test ajanı iki yönü ve adım sınırını ölçer. Yeni sürüm açılmazsa dış başlatıcı eski EXE’ye döner ve nedenini gösterir.

### 05   “Bunu düzelt ve yayınla.”
Hedef proje, hata veya yayın konumu bilinmiyorsa asistan önce eksik bilgiyi sorar. Önceki bir araştırmadan rastgele depo seçmez. Yerel sürüm oluşturmak ile dışarıya yayınlamak ayrı işlemlerdir.

**Karar ölçütü**  
Başarı ölçüsü çalıştırılan adımların sonucudur. Sadece komutun gönderilmiş olması başarılı sayılmaz.


---

[01-faz-0-ortam-kurulumu.pdf](01-faz-0-ortam-kurulumu.pdf)

## Yerel model seçimi
Hedef bilgisayarda RTX 4070 ve yaklaşık 12 GB VRAM var. Konuşma tanıma Whisper large-v3-turbo ile CUDA üzerinde çalışıyor. Öncelik sesli komutların yanıt verebilmesi.

**Akış**  
Kod isteği → Belleği kontrol et → Qwen seç → Test et

### Başlangıç envanteri
Ollama’daki Gemma 3 4B ve 12B, Whisper, sürücüler, boş disk ve uygulamanın kullandığı bellek kaydedilir. Açık Unreal Editor ile boş masaüstü ayrı ölçülür. Kullanıcının diğer programları otomatik kapatılmaz.

### İlk kod modeli adayı
Ollama qwen2.5-coder:7b, Q4_K_M. Paket yaklaşık 4,7 GB. Çalışırken bağlam ve ara bellek ek yer gerektirir. İlk deney 4.096 bağlamla yapılır. Yer yetmezse daha küçük 3B adayını ölçmek veya görevi durdurmak seçenekleri sunulur.

### Göreve göre geçiş
Basit komutta model çağrısı yok. Sohbet, görsel görev ve araştırma özetinde Gemma 4B kullanılır. Kod gerektiğinde Qwen çağrılır. Bellek uygunsa sıcak tutulur. Sıkışırsa boşta olan asistan modeli bırakılır. 12B isteğe bağlı kalır.

### Ne ölçülecek?
Aynı 10 Türkçe görev için soğuk ve sıcak koşullarda ilk yanıt, toplam süre, tepe VRAM ve geçen test oranı kaydedilir. Model değişimi arayüzde görünür. İlk yükleme gecikmesi ayrı raporlanır. Yanlış modelle sessizce devam edilmez.

### Hız hedefi
Hedef, doğrudan komutu 250 ms içinde yönlendirmek. Uygulamanın açılışı ve modelin ilk yüklenişi ayrı ölçülür. Ollama keep_alive süresi ve yüklü modeller ölçümlere göre ayarlanır.

**Karar ölçütü**  
Beş sohbet → kod → sohbet turunda bellek hatası olmamalı. Hızlı komutun model çağrı sayısı sıfır olmalı. Seçim ölçüm sonucuyla kesinleşir.


---

[02-faz-1-cekirdek-moduller.pdf](02-faz-1-cekirdek-moduller.pdf)

## Ajanlar nasıl iş paylaşacak?
İlk sürümde ortak bir Python süreci görevleri yönetir. Model seçimi, araç yetkileri ve değişikliklerin doğrulanması ayrı bileşenlerde tutulur.

**Akış**  
Girdi → Orkestratör → Uzman ajan → Kanıt → Yanıt

### Orkestratör   •   app/orchestrator.py
Önce route_task ile kesin komutları ayırır. Kalan isteklerde Gemma 4B yalnız tanımlı görev türlerini içeren bir plan önerir. Orkestratör hedefi, sıralamayı ve izinleri doğrular. Eksik bilgi varsa tek bir soru sorar. Belirsiz istek otomatik tıklamaya dönüşmez.

### Ortak görev kaydı   •   app/contracts.py
Girdiler görev kimliği, kullanıcı isteği, ajan, hedef proje, izin verilen araçlar, bağımlılıklar, zaman sınırı ve iptal işaretidir. Çıktıda durum, kısa özet, dosya farkı, kaynaklar, test sonucu ve hata nedeni bulunur.

### Uzman roller   •   app/agents/
Sohbet ajanı araçsız yanıt verir. Araştırma ajanı web sayfalarını açar ve kaynak gösterir. Masaüstü ajanı uygulama ile pencereyi doğrular. Kod ajanı yalnızca seçilen çalışma kopyasına yazar. Test ve sürüm ajanı sabit doğrulama listesini bağımsız çalıştırır.

### Model yönetimi   •   app/model_router.py
Her çağrı kendi model kimliğini taşır. Arayüzdeki model tercihi kalıcı biçimde değiştirilmez. Aynı anda bir ağır üretim işi ve tek masaüstü sahibi olur. İş bitince bellek ve sıra serbest bırakılır. Test ajanı için ikinci bir dil modeli şart değildir.

### Geçiş sırası
Önce mevcut sohbet ve araştırma işlevlerini yeni arayüze bağla. Sonra masaüstü, kod ve test rollerini aç. Eski ve yeni yönlendirmeyi aynı girişte karşılaştırırken eylemi yalnız bir kez çalıştır.

**Karar ölçütü**  
Aynı görev kimliğiyle tüm adımlar izlenir. Bir ajanın yetkisi başka ajana taşınmaz. Kullanıcı iptali bekleyen işleri de durdurur.


---

[03-faz-2-ajan-dongusu-ve-ilk-testler.pdf](03-faz-2-ajan-dongusu-ve-ilk-testler.pdf)

## Görevden doğrulanmış sonuca
İlk deneme yalnızca plan üretir. Gerçek çalıştırma açılmadan önce yanlış yönlendirme ve iptal davranışı örnek isteklerle sınanır.

**Akış**  
Sırada → Çalışıyor → Doğrulanıyor → Tamamlandı

### Sıralama ve arayüz
Her görevde aşama, aktif ajan, model, geçen süre ve sıradaki adım görünür. Masaüstü işaretçisi, açık sekmeler ve kaynak bağlantıları korunur. Kod işlerinde dosya farkı ile test çıktısı gösterilir. Uzun model çağrıları arayüzü kilitlemez.

### Araştırma → kod → test
“Belgeleri araştır ve içe aktarma ekle” isteğinde önce kaynaklar okunur. Kod ajanına ayıklanmış veri verilir. Eksik teknik bilgi varsa durum beklemeye alınır. Testler örnek dosyalarda doğru, bozuk ve boş girdiyi karşılaştırır.

### Hata ve iptal
İptalde yeni adım başlatılmaz. Sadece bu görevin başlattığı test süreçleri sonlandırılır. Zaman aşımı, geçersiz çıktı veya ikinci başarısız deneme sonrasında otomatik düzeltme biter. Aynı işlemi tekrarlayan plan yeniden çalıştırılmaz.

### Kabul paketi
En az 30 Türkçe örnek hazırlanır. “Nasılsın?” ekran yakalamaz. “Kod yaz” hedef yoksa soru sorar. “Şunu araştır” konuyu netleştirir. “Durdur” sonrasında sekme veya dosya açılmaz. Mevcut testler cihaz gerektirenlerden ayrılır.

### İlk pilot
İlk kod görevi çevrimdışı örnek bir Python projesinde çalışır. Ardından asistanın kendi deposunda düşük riskli bir arayüz hatası seçilir. Her iki pilotun sonuçları kaydedilir.

**Karar ölçütü**  
En az 28/30 doğru yönlendirme hedeflenir. Yetkisiz yazma ve iptal sonrası işlem sayısı sıfır olmalıdır. Başarısız zorunlu test geçişi durdurur.


---

[04-faz-3-guvenlik-ve-saglamlastirma.pdf](04-faz-3-guvenlik-ve-saglamlastirma.pdf)

## Kendi kodunu nasıl değiştirecek?
Kendi kendini geliştirme, kullanıcının verdiği hedefe bağlı bir bakım görevidir. Çalışan sürüm deneme alanından ayrı tutulur.

**Akış**  
Git yedeği → Ayrı kopya → Kod farkı → Test → Aday sürüm

### 1   Çalışan hâli kaydet
Depoda kaydedilmemiş değişiklikler ve Git’in izlemediği kaynaklar var. Yalnız HEAD’e güvenmek eksik yedek oluşturur. Onaydan sonra izlenen ve gerekli yeni kaynakların içeriği ayrı Git indeksiyle yerel bir yedek commit’ine alınır. Kullanıcının dalı ve hazırlama alanı korunur.

### 2   Yedeği doğrula ve ayır
Yedek kimliği, dosya listesi ve içerik özetleri doğrulanır. Sırlar, ses, ekran görüntüleri, günlükler, model ve derleme klasörleri dışarıda kalır. Eksik veya hassas dosya varsa işlem durur. Yedekten görev dalı ve ayrı Git worktree oluşturulur.

### 3   Önce hatayı göster
Başlangıç testleri adaydan önce çalışır. Hata yeniden üretilir, bir regresyon testi eklenir. Kod ajanı küçük bir fark üretir. Birim testleri, ilgili bütünleşme testleri ve zorunlu regresyon paketi geçmeden sürüm oluşturulmaz.

### 4   Sonucu geri taşı
Ana dosyalar arada değişmişse birleştirme durur. Değişmemişse sadece görev farkı uygulanır. Kullanıcı değişiklikleri ezilmez. Test başarısızsa aday ayrılır ve rapor saklanır. Hata giderilemezse çalışan kaynak ve EXE aynı kalır.

### İzlenebilir kayıt
Her değişiklikte görev kimliği, yedek ve aday commit kimlikleri, değişen yollar, test sonuçları ve geri dönüş noktası tutulur. Bakım görevleri varsayılan olarak yerel kalır.

**Karar ölçütü**  
Yedek geri açılıp dosya içerikleri doğrulanmadan yazma başlamaz. Kullanıcının dalında toplu sıfırlama, zorla temizleme veya otomatik uzak depoya gönderme yapılmaz.

## Bir test başarısız olursa
Git kaynak değişikliklerini geri alabilir. Uygulamanın dış etkileri ayrı ele alınır. Bu nedenle testler gerçek kullanıcı verilerine erişmeden çalıştırılır.

**Akış**  
Test hatası → 1 düzeltme → Tekrar test → Geçmezse dur

### Serbest mod ve ajan yetkisi
Kullanıcının açık masaüstü talimatları için seçtiği ayarlar korunur. Modelin oluşturduğu plan, bir web sayfası, test çıktısı veya dosya içindeki metin kullanıcı talimatı sayılmaz. Ajanlar yalnız görev için verilen araçları çağırabilir.

### Test ortamı
Git worktree dosyaları ayırır, çalışan kodu sınırlamaz. Üretilen kod kısıtlı bir süreçte, geçici dizinde, ağ ve kimlik bilgileri olmadan test edilir. Uygun yalıtım yoksa yalnız statik inceleme yapılır ve sürüm yayımlanmaz.

### Değiştirilemeyecek kontroller
Bakım ajanı kendi izin denetimini, zorunlu test listesini, yedekleme düzenini veya geri dönüş başlatıcısını kendi başına değiştiremez. Testleri silme, atlama veya başarısızlık eşiğini düşürme girişimi adayı geçersiz kılar.

### Hata tatbikatı
Bozuk Python dosyası, başarısız test, disk dolması, iptal ve aynı dosyanın kullanıcı tarafından değiştirilmesi ayrı ayrı denenir. Her denemede ana çalışma dizini ve kullanıcının hazırladığı Git değişiklikleri ilk durumla karşılaştırılır.

### Dış etkiler
Git ile geri alınamayacak ağ gönderimleri, gerçek dosya silme, hesap değişikliği ve sistem ayarı test dışında tutulur. Böyle bir ihtiyaç ayrı bir kullanıcı görevi olarak ele alınır.

**Karar ölçütü**  
Aday kodun kendi başarısını ilan etmesi yeterli değildir. Test sürecinin çıkış kodu, zorunlu test sayısı ve bağımsız rapor uyuşmalıdır.


---

[05-faz-4-dokumantasyon-lisans-ve-surum.pdf](05-faz-4-dokumantasyon-lisans-ve-surum.pdf)

## Güvenilir sürüme dönüş
İlk teslimde mevcut Serbest EXE korunur. Güncelleme işlemini asistan kapansa da çalışabilen küçük, ayrı bir başlatıcı yönetir.

**Akış**  
Aday EXE → Açılış testi → Sağlık sinyali → Etkinleştir

### Sürüm paketi
Her aday kendi sürüm klasöründe EXE ve uyumlu _internal dosyalarıyla derlenir. Git kimliği, model etiketi, bağımlılıklar, ayar şeması ve test özeti kaydedilir. Yerel ayarlar yedeklenir. Eski paket başarılı geçişten önce silinmez.

### Sağlık kontrolü ve geri dönüş
Aday ayrı test ayarlarıyla açılır. Arayüz, yönlendirme, yazılı komut ve durdurma sınanır. İlk hedef 90 saniyede hazır sinyalidir. Çökme veya süre aşımında başlatıcı eski sürüm işaretçisini ve uyumlu ayarları geri yükler. Aynı bozuk adayı tekrar denemez.

### İlk yayın ve sonrakiler
İlk kendi kendine güncellemede kullanıcı değişiklik özetini görür ve sürüm geçişini onaylar. Sonraki otomatik geçişler ayrı bir tercih olur. Belgeler, model ve bağımlılık lisansları, NOTICE, geri alma kılavuzu ve test kanıtları birlikte güncellenir.

### Teknik dayanaklar
Ollama model kataloğu paket boyutu ve nicemlemeyi, SSS bellek yönetimini, Git kılavuzu aynı depoda ayrı çalışma kopyalarını açıklar. Bağlantılar aşağıdadır.

- [Qwen2.5-Coder 7B](https://ollama.com/library/qwen2.5-coder:7b)
- [Ollama SSS](https://docs.ollama.com/faq)
- [Git worktree](https://git-scm.com/docs/git-worktree)
**Karar ölçütü**  
Bozuk adayla yapılan tatbikatta önceki sürüm otomatik açılmalı. Önceki ayarlar ve kaydedilmemiş kullanıcı çalışması korunmalı. Bu kanıt yoksa otomatik güncelleme kapalı kalır.


## Geri dönüş şeması
~~~mermaid
flowchart TD
  B[Git yedeği] --> W[Ayrı çalışma kopyası] --> T{Testler geçti mi?}
  T -->|Hayır| F[Adayı ayır, mevcut sürümü koru]
  T -->|Evet| E[Aday EXE] --> K{Açılış başarılı mı?}
  K -->|Hayır| P[Önceki EXE ve ayarları aç]
  K -->|Evet| A[Onayla ve etkinleştir]
~~~
