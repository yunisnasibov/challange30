# Challenge 30

Windows ve Mac (Apple Silicon) için Türkçe, çevrimdışı çalışan 30 günlük hedef takip uygulaması. İstersen iki bilgisayar Google Drive üzerinden aynı verilerle çalışır. Süre, sayfa, adet ve tamamlandı kutusu hedeflerini; odak zamanlayıcısını, çalışma günlerini, geçmiş kayıtları ve raporları aynı masaüstü arayüzünde yönetir. Çalışma verileri yerel SQLite dosyasında tutulur; uygulamanın kullanımı hesap veya internet bağlantısı gerektirmez.

## İndir ve kullan

Python ya da başka bir şey kurman gerekmez. Windows 11'de denendi; 64 bit Windows 10'da da çalışması beklenir.

1. **[Challenge30-Windows.zip](https://github.com/yunisnasibov/challange30/releases/latest/download/Challenge30-Windows.zip)** dosyasını indir.
2. ZIP'e sağ tıkla → **Tümünü ayıkla**. Çıkan `Challenge30` klasörünü kalıcı bir yere koy (örneğin Belgeler). İçindeki `_internal` klasörü uygulamanın parçasıdır; `Challenge30.exe`'yi ondan ayırma.
3. `Challenge30.exe`'ye çift tıkla. Uygulama imzasız olduğu için Windows ilk seferde **"Windows bilgisayarınızı korudu"** diyebilir: **Ek bilgi → Yine de çalıştır**.
4. Masaüstü kısayolu için: `Challenge30.exe`'ye sağ tıkla → **Diğer seçenekleri göster → Gönder → Masaüstü (kısayol oluştur)**.
5. İlk açılışta dört örnek hedef gelir (Trading, Kodlama, İngilizce, Kitap Okuma). **Hedefler** sayfasından bunları kendine göre düzenleyebilir ya da arşivleyebilirsin. Tamamen boş başlamak istersen **Ayarlar → Her Şeyi Sıfırla**'yı kullan. Yeni hedefleri **+ Hedef Ekle** ile eklersin: süre, sayfa, adet ya da "yapıldı" kutusu.

### Mac (M1/M2/M3)

1. **[Challenge30-Mac.zip](https://github.com/yunisnasibov/challange30/releases/latest/download/Challenge30-Mac.zip)** dosyasını indir ve aç; çıkan `Challenge30.app`'i **Uygulamalar** klasörüne sürükle.
2. Uygulama imzasız olduğu için ilk açılışta macOS engeller: **Sistem Ayarları → Gizlilik ve Güvenlik → "Yine de Aç"**, sonra tekrar aç. Bu yalnız ilk seferde gerekir.
3. Pencereyi kapatınca uygulama menü çubuğunda çalışmaya devam eder; tamamen kapatmak için menü çubuğu simgesinden **Tamamen Kapat**.

### Güncellemeler

1.9.0 ve sonrası kendini günceller: yeni sürüm çıkınca üst çubukta **Güncelleme var** görünür. **Ayarlar → Güncelleme → Güncelle ve yeniden başlat** o bilgisayara uygun paketi indirir, uygulamayı kapatıp yenisini kurar ve yeniden açar; veriler ve ayarlar değişmez. Uygulama açılışta ve 6 saatte bir GitHub'a bakar; **Otomatik denetle** kapatılırsa hiç bağlanmaz. Senkron açıksa diğer bilgisayarın sürümü de orada yazar.

### İki bilgisayar: Google Drive senkronu

İki bilgisayarda da **Google Drive masaüstü uygulaması** aynı hesapla açık olsun. Challenge 30'da **Ayarlar → Senkron · Google Drive → Google Drive'a bağla**. İlk bağlanan bilgisayar verilerini `Drive'ım/Challenge30 Senkron` klasörüne koyar; ikinci bilgisayar açılınca bu klasörü bulur ve aynı verileri kullanmayı önerir.

- Her bilgisayar kendi kopyasını yazar; diğeri değişiklikleri 15 saniyede bir kontrol edip alır. Hedefler, kayıtlar, görevler ve ayarlar aynı kalır (açılışta başlatma ve yedek klasörü her bilgisayara özeldir).
- Zamanlayıcı aynı anda yalnız bir bilgisayarda çalışır. Diğerinde başlatmak istersen "Buraya al" sorulur; ilk bilgisayardaki oturum kaydedilip durdurulur.
- İki bilgisayar birbirini görmeden (ör. internet yokken) çalıştıysa, çalışma süreleri, elle girilen ilerlemeler, haftalık hedef günleri ve yeni görevler birleştirilir; aynı süre iki kez sayılmaz. Her almadan önce bilgisayarın kendi verisinin yedeği `yedekler/senkron` klasörüne konur.

Verilerin kendi bilgisayarında (Windows: `%LOCALAPPDATA%\Challenge30`, Mac: `~/Library/Application Support/Challenge30`) ve senkron açıksa yalnız senin Google Drive'ında durur; kimseyle paylaşılmaz. Ayarlar sayfasından yedek alabilir ve CSV olarak dışa aktarabilirsin.

**Güncellemek için:** uygulamayı sağ alttaki tepsi simgesinden **Tamamen Kapat**, yeni ZIP'i aynı klasörün üzerine ayıkla (dosyaların üzerine yaz). Hedeflerin ve kayıtların silinmez.

## Kaynak koddan derleme

Güncel sürüm **1.9.1**'dır. Sürüm etiketi (`v1.9.1` gibi) GitHub'a gönderildiğinde `.github/workflows/derle.yml` Windows ve Mac paketlerini kendisi derleyip Release'e koyar. Bu kaynak klasöründe `kontrol.cmd` bütün testleri çalıştırıp ekran görüntülerini alır; `derle.cmd` testlerden sonra Windows uygulamasını `dist\Challenge30\Challenge30.exe` olarak üretir, `%LOCALAPPDATA%\Programs\Challenge30` klasörüne kurar ve masaüstüne kısayol koyar. İkisi de çift tıklanarak çalışır; ilk seferde 64 bit Python 3.12 (python.org, `py` başlatıcısıyla) ve internet bağlantısı gerekir. **`Challenge30` klasörünü, içindeki `_internal` klasörüyle birlikte taşıyın veya dağıtın.** Tek başına `.exe` yeterli değildir. Bu paket bir klasör dağıtımıdır; kurulum sihirbazı ve kod imzası içermez. Kısayol oluşturabilirsiniz. Otomatik başlangıcı açmadan önce uygulama klasörünü kalıcı konumuna yerleştirin.

Önceki sürümün verileri aynı `%LOCALAPPDATA%\Challenge30` klasöründen okunur. Sürüm 1.3.0 mevcut veritabanını sıfırlamaz ve eski sıfır süreli kayıtları temizlemez. Yeni boş oturumlar kaydedilmez; pozitif, bir saniyeden kısa çalışma korunur. Güncelleme öncesinde eski uygulamayı tepsi menüsündeki **Tamamen Kapat** ile kapatın.

Kaynak koddan çalıştırmak için 64 bit Python 3.12 veya üstü gerekir. PowerShell'de bu README'nin bulunduğu klasörü açıp çalıştırın:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m challenge30
```

Bağımlılıkların ilk kurulumu internet bağlantısı gerektirir. `requirements-lock.txt`, doğrulanan bağımlılık sürümlerini sabitleyerek kurulumların aynı sürümleri kullanmasını sağlar; `requirements.txt` ve `requirements-dev.txt` geliştirme için uyumlu sürüm aralıklarını tanımlar. Başka bir uygun Python sürümü kullanıyorsanız ilk komutta onun çalıştırılabilir dosyasını belirtin. Sanal ortamı etkinleştirmek zorunlu değildir; yukarıdaki komutlar doğrudan ortamın Python'unu kullanır. Düzenlenebilir paket kurulumu, kaynak sürümün Windows başlangıcından da bulunabilmesini sağlar.

Uygulama ilk açılışta şu düzenlenebilir hedefleri oluşturur: Trading 4 saat, Kodlama 4 saat, İngilizce 2 saat ve Kitap Okuma 15 dakika. **Hedeflerim** bölümünden ad, birim, günlük miktar, başlangıç tarihi, çalışma günleri ve vurgu rengini değiştirebilir; hedef ekleyebilir, arşivleyebilir veya yeni dönem başlatabilirsiniz.

## Günlük kullanım ve hesaplama kuralları

- Her dönem başlangıç tarihi dahil **30 takvim günü** sürer. Dinlenme günleri bu 30 günün içindedir. Dönem bitince yenisi otomatik başlamaz; **Yeni 30 Gün Başlat** ile açıkça başlatılır.
- Odak zamanlayıcısı süre hedeflerinde **Başlat, Duraklat, Devam Et, Durdur** işlemlerini destekler. Aynı anda tek hedef çalışır. Hedef değiştirilince önceki hedefin ölçülmüş süresi kaydedilir ve seçilen hedef başlatılır.
- Bir takvim hücresine tıklayarak o güne manuel ilerleme ve not ekleyebilir, hatalı manuel kaydı silebilirsiniz. Süre girişleri arayüzde dakika, depolamada saniyedir. Sayfa ve adetler kendi birimlerinde; tamamlandı kutusu 1 olarak kaydedilir.
- Gerçek çalışma hedefe ulaşınca durdurulmaz. Örneğin 4 saatlik hedefte 5 saat çalışmak **5 saat gerçek süre**, **%100 tamamlama** ve **1 saat hedef üstü süre** üretir. Sayfa veya adet, çalışma saniyesi olarak toplanmaz.

Varsayılan gün sonu **04.00**'tür. Örneğin 9 Ekim 02.00'deki çalışma, 8 Ekim çalışma gününe aittir. **Günü Bitir** zamanlayıcıyı güvenle duraklatıp kaydeder, günlük özeti gösterir, günü kalıcı olarak kapatır ve sonraki mantıksal çalışma gününe geçer. Önceki gün erken kapatılmışsa sonraki çalışmalar o kapalı güne geri yazılmaz. İşletim sisteminin tarihi değiştirilmez. Onay sırasında çalışma günü değişirse hiçbir gün kapatılmaz; güncel tarih için yeniden onay gerekir.

Gün sonunu veya bir kapanış anını geçen oturum, sınırın iki tarafındaki süreye göre günlere bölünür; toplam ölçülmüş süre korunur. Gün sonu ayarını sonradan değiştirmek, kaydedilmiş oturumların tarih dağılımını değiştirmez. Bir geçmiş günü düzeltmek için önce **Bu Günü Yeniden Aç** kullanılmalıdır. Aktif hedef yoksa bu durum dinlenme gününden ayrı belirtilir. Geçmişi yeniden açmak, uygulamanın ilerlemiş gününü geriye götürmez. Kapalı bir günün hedef miktarı, birimi veya dinlenme durumu da yeniden açılmadan değiştirilemez. Saat geri alınsa bile yeni zamanlayıcı çalışması kalıcı çalışma günü imlecinden geriye yazılmaz.

Günlük tamamlama, o tarihte aktif ve dinlenme günü olmayan her hedefin aynı ağırlıkla ortalamasıdır:

```text
Hedef tamamlama = min(gerçek ilerleme / o günün hedefi, 1) × 100
Günlük tamamlama = uygun hedeflerin tamamlamalarının aritmetik ortalaması
```

Dinlenme günlerinde çalışmak isteğe bağlıdır; karşılanmayan dinlenme hedefi yüzdeyi düşürmez ve seriyi bozmaz. Aktif hedefi bulunmayan veya gelecek olan bir gün başarısız gün sayılmaz. Uygun hedef yoksa yüzde yerine **—** gösterilir. Ondalık sayıların temsilinden doğan çok küçük farklar tamamlanma hesabında dikkate alınır. Gerçek eksiklikler tamamlandı sayılmaz: örneğin 3599/3600 saniye, arayüzde %99,9 olarak görünür.

**Bireysel seri**, ilgili hedefin uygun günlerinde hedefin tamamen karşılanmasıyla artar. **Genel seri**, o günün bütün uygun hedefleri tamamen karşılandığında artar. Dinlenme ve hedefsiz tarihler atlanır. Henüz açık olan bugünkü eksik hedef, gün bitmeden mevcut seriyi bozmaz; bugünkü tam hedef seriye eklenebilir. Geçmişte eksik kalan veya kapatılmış eksik gün seriyi sıfırlar. Genel gün ancak bütün uygun hedefler tamamlanmışsa tamamlandı sayılır; yüzde ortalaması bir hedefin eksikliğini gizleyemez. En uzun seri ayrı tutulur. Geçmiş kayıt düzeltmeleri bu değerleri yeniden hesaplatır.

Hedef ve çalışma programı değişikliklerinde geçerlilik tarihi seçilir. Önceki tarihler kendi hedeflerini ve birimlerini korur. Arşivleme de önceki çalışmayı silmez. Bir rapor aynı hedefin hem saniye hem sayfa kullanılan dönemlerini içeriyorsa miktarlar birimlerine göre ayrı tutulur. Aynı günün birimi değiştirilirse eski birimle kaydedilmiş çalışma da rapor toplamlarında ve CSV’de korunur. Erken yeniden başlatılan dönemin kartı kısaltılmış gerçek tarih aralığını gösterir.

Kapalı geçmiş günleri etkileyecek yeni hedef ekleme, yeni dönem başlatma ve geçmişten geçerli arşivleme de önce günün yeniden açılmasını gerektirir. Reddedilen işlem hiçbir kısmi hedef veya dönem kaydı bırakmaz. Güncel mantıksal günden normal arşivleme önceki kapalı günlerin hedeflerini korur.

## İstatistikler, kayıtlar ve dışa aktarma

**İstatistikler** bölümünde günlük, haftalık, aylık, yıllık veya özel aralık seçin. Hazır aralıklar ilgili takvim döneminin başlangıcından bugünkü çalışma gününe kadar gider; özel aralıkta iki sınır da dahildir. Bir raporda en fazla yaklaşık 10 yıl seçilebilir. Gün kesiminde hazır aralıklar yeni çalışma gününe göre yenilenir; özel aralık korunur.

Raporlar kaydedilmiş verilere dayanır: gerçek çalışma, günlük ve hedef bazında tamamlama, tam/eksik günler, seriler, hedef üstü süre, haftanın günlerine göre üretkenlik ve en çok çalışılan hedef. Aralık yüzdesi, uygun hedefi olan günlerin günlük yüzdelerinin ortalamasıdır. Bugün henüz açıksa eksik gün sayısına eklenmez. Önceki dönem karşılaştırması hemen önceki, aynı sayıda takvim günüyle yapılır; önceki süre sıfırsa değişim yüzdesi gösterilmez.

Grafik yüzde eksenini **%0, %25, %50, %75, %100** olarak gösterir; dikey ölçek sabittir. Tarih ekseni çok yıllık aralıklarda yılı da gösterir. Tarih ekseninde yakınlaştırılabilir, çift tıklayarak görünüm sıfırlanabilir. Tarih bilgisi ve çalışma takviminden gün ayrıntıları kullanılabilir. Rapor hesaplaması arka planda yapılır. **Çalışma Geçmişi**, güvenli kayıt parçalarını görünümde birleştirir; seçili oturumun süresi/notu düzeltilebilir veya onayla silinebilir. Yalnızca oturum notu değişirse hassas süre ve tarih dağılımı değiştirilmez. Eski sıfır süreli kayıtların notu da düzenlenebilir; yeni sıfır süreli oturum oluşturulmaz. Kapalı günleri etkileyen düzeltmeler için ilgili günleri önce açın.

**CSV Dışa Aktar**, gün ve hedef bazında ilerleme, hedef, tamamlama, gerçek/ek saniye, dinlenme durumu ve gün notunu dışa aktarır. İstatistik ekranından başlatılırsa seçili aralığı, diğer ekranlardan başlatılırsa kayıtlı dönemlerin başlangıcından bugüne kadar olan verileri kullanır. İlk 10 sütunun sırası korunur; sonuna saniye, sayfa, adet ve tamamlama birimlerindeki bütün kayıtları ayrı gösteren dört sayısal sütun eklenir. Dosya Türkçe başlıklıdır, Excel uyumu için UTF-8 işaretleyici içerir ve ayırıcı olarak noktalı virgül kullanır.

## Kayıt güvenliği, yedekleme ve kurtarma

Veri klasörü varsayılan olarak **`%LOCALAPPDATA%\Challenge30`**'dur:

```text
challenge30.sqlite3       Kalıcı veritabanı
challenge30.log           Dönen uygulama günlükleri
yedekler\                 Varsayılan yedek klasörü
kurtarma\                 Açılamayan veri dosyasının kurtarma kopyaları
```

`--data-dir` ile farklı bir veri klasörü seçilebilir. Aynı veri klasörüne ikinci uygulama açıldığında mevcut pencere öne getirilir.

Zamanlayıcı süreyi monoton saatle ölçer ve normal çalışmada yaklaşık **5 saniyede bir** kaydeder. Oturum parçası ile zamanlayıcı kontrol noktası aynı işlemde yazılır; yeniden deneme aynı süreyi iki kez saymaz. Çökme sonrası yalnızca başarıyla kaydedilmiş süre kurtarılır ve zamanlayıcı **duraklatılmış** olarak açılır. Uygulamanın kapalı kaldığı süre eklenmez; son kayıttan sonraki henüz kaydedilmemiş kısa süre manuel düzeltilebilir. Kayıt hatasında zamanlayıcı yeniden başlatmaya kapatılır. **Kaydı Yeniden Dene** başarılı olduktan sonra ölçüm döngüsü yeniden kurulur; çalışma **Devam Et** ile başlatılır. Hedef yeni çalışma gününde süre dışı birime geçerse zamanlayıcı tam sınırda duraklar ve yalnız sınır öncesindeki süreyi kaydeder. **15 saniyeden uzun örnekleme boşluğu**, belirgin saat değişimi veya Windows uyku olayı belirsiz süreyi eklemeden zamanlayıcıyı duraklatır.

Uygulama açılışta ve çalışırken eksik günlük yedeği kontrol eder. Her takvim günü bir otomatik yedek oluşturur; son **30 otomatik günlük yedek** saklanır. Günlük otomatik dosya, o gün ilk alındığı andaki kayıtları içerir; gün içindeki sonraki çalışmalarla yenilenmez. Sonraki çalışmaları da yedeklemek için **Şimdi Yedekle** kullanın. Varsayılan yedek klasörü veri dosyasıyla aynı konumdadır; ayrı bir disk veya konum Ayarlar’dan seçilebilir. Manuel ve kurtarma yedekleri bu temizliğe dahil değildir. **Ayarlar** bölümünde klasör seçebilir, **Şimdi Yedekle** ve **Yedekten Geri Yükle** işlemlerini kullanabilirsiniz. SQLite'ın çevrimiçi yedekleme yöntemi kullanılır; sürüm, tam tablo/sütun yapısı, dosya bütünlüğü ve bağlantılı kayıtlar geri yüklemeyle aynı kurallarla doğrulanır. Geçersiz günlük kopya inceleme için korunur ve geçerli bir yedek üretilir.

Geri yükleme onay ister ve zamanlayıcıyı durdurur. Mevcut veriler önce `kurtarma-...sqlite3` kopyasına alınır; ardından doğrulanmış yedek yüklenir. Yedekteki eski çalışan zamanlayıcı kendiliğinden başlatılmaz. Geri yüklenen Windows ile başlatma tercihi sistem kaydına da uygulanır; uygulanamazsa ayrı bir mesaj gösterilir ve yüklenen veriler korunur. Hasarlı veya başka uygulamaya ait dosya reddedilir. Geçersiz gün kesimi, tercih türleri, çalışma günü tarihi ve bozuk ayar JSON kayıtları da yüklenmeden önce reddedilir.

Açılış öncesinde mevcut ana dosya ve WAL özel bir geçici kopyada doğrulanır; doğrulama hatasında özgün dosya seti SQLite ile açılmaz. Veritabanı bu kontrolde okunamıyorsa uygulama özgün dosyayı korur ve doğrulanmış bir yedek seçerek kurtarma seçeneği sunar. Onay sonrasında özgün veritabanı ile varsa SQLite yan dosyaları kurtarma klasöründe saklanır; seçilen yedek doğrulanarak geri yüklenir. Sorunu incelerken uygulama günlüğü ve korunmuş kopyalar kullanılabilir.

Haftanın günlerine göre ortalama çalışma süresi, yalnız bugüne kadar geçen seçili çalışma günlerinden hesaplanır. Gelecek tarihler bu ortalamayı düşürmez; bu tarihlerde önceden kaydedilmiş miktarlar aralık toplamında korunur. Dosya ön kontrolü eşzamanlı bir dış uygulamanın sonradan yaptığı değişiklikleri kilitlemez; uygulama kendi veri klasöründe tek örnek kilidi kullanır.

## Windows davranışı

Pencerenin **X** düğmesi, sistem tepsisi kullanılabiliyorsa uygulamayı tepsiye indirir; çalışan zamanlayıcı devam eder. Tepsi menüsü **Uygulamayı Aç, Duraklat, Devam Et, Tamamen Kapat** işlemlerini sunar. Tam çıkışta zamanlayıcı duraklatılır ve süre kaydedilir. Tepsi bulunmuyorsa pencere kapatıldığında güvenli çıkış yapılır.

**Windows ile Başlat** varsayılan olarak kapalıdır. Açıldığında kullanıcı oturumuyla birlikte tepside başlar ve zamanlayıcı başlatmaz. Günlük hedef tamamlandı ve gün bitimine 15 dakika kaldı bildirimleri Ayarlar'dan ayrı ayrı değiştirilebilir. Bildirimlerin görünmesi Windows bildirim/odak ayarlarına da bağlıdır.

## Kaynak yapısı

```text
Challenge30/
├── challenge30/
│   ├── app.py / __main__.py     Açılış, tek örnek, günlük ve kurtarma akışı
│   ├── database.py              SQLite işlemleri ve kalıcı kayıtlar
│   ├── migrations/001_initial.sql
│   ├── domain.py                Çalışma günü, kapanış ve süre dağılımı
│   ├── timer.py                 Ölçüm, kontrol noktaları ve kurtarma
│   ├── reports.py               Tamamlama, seri ve tarih aralığı raporları
│   ├── backups.py               Yedek, geri yükleme ve CSV
│   ├── integrations.py          Windows başlangıcı ve veri konumu
│   ├── ui/                     Pencere, diyaloglar ve görünüm
│   └── assets/                 Simge, Manrope yazı tipi ve lisansı
├── tests/                      İş kuralları ve arayüz doğrulamaları
├── scripts/build.ps1           Test ve Windows paketleme
├── scripts/version_info.txt    Windows sürüm bilgisi
├── Challenge30.spec            PyInstaller klasör paketi
├── launcher.py                 Paket giriş noktası
├── pyproject.toml
└── requirements*.txt
```

Arayüz PySide6, etkileşimli grafikler PyQtGraph, veri katmanı SQLite ve paketleme PyInstaller kullanır. İş mantığı Qt'den ayrıdır. Veri işlemleri kilit ve işlemlerle korunur; uzun rapor ve yedek işleri arka planda yürütülür. Veritabanı sürümü `PRAGMA user_version` ve gömülü geçiş dosyasıyla izlenir.

Görsel tasarım, yerel dağ manzarası, koyu katmanlar, turkuaz/mavi/mor/amber vurgular ve kompakt bir gösterge paneliyle istekteki tasarım yönünü yorumlar. Ayrı bir onaylı görsel referans paylaşılmadığı için bir görsele birebir eşleşme iddiası yoktur. Dağ görseli, simge ve yazı tipi paket içinde bulunur; kullanımda internet gerekmez. Görselin üretim yöntemi ve son istemi `ASSET-NOTES.md` dosyasındadır. Türkçe karakter desteği için Manrope yazı tipi paketle gelir; SIL Open Font License metni `challenge30/assets/FONT-LICENSE.txt` dosyasındadır.

## Test ve Windows paketi oluşturma

Proje klasöründen:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m challenge30 --smoke-test --data-dir .kontrol-verisi
```

İkinci komut ayrı kontrol verileriyle pencereyi kısa süre açar, ardından güvenle çıkar; günlük kişisel verileri kullanmaz. Geçici dizinin kısıtlı olduğu bir ortamda testler `--basetemp .test-gecici` ile çalıştırılabilir.

Windows dağıtımını hazırlamak için:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

Betik sanal ortamı oluşturur, `requirements-lock.txt` içindeki sabit sürümleri kurar, testleri çalıştırır ve testler başarılıysa PyInstaller paketini üretir. Özel Python yolu kullanılabilir:

```powershell
.\scripts\build.ps1 -Python "C:\Python313\python.exe"
```

Çıktı **`dist\Challenge30\Challenge30.exe`**'dir. Paket açılışını ayrı verilerle kontrol etmek için:

```powershell
.\dist\Challenge30\Challenge30.exe --smoke-test --data-dir .paket-kontrol-verisi
```

| Doğrulama alanı | Kontrol |
|---|---|
| Veri ve çalışma günü | Kalıcılık, hedef geçmişi, kapanışlar, 04.00 sınırı ve günler arası dağılım testleri |
| Zamanlayıcı | Geçişler, kontrol noktaları, çökme/uyku/saat değişimi, tekrar saymama ve başarısız yazım testleri |
| İstatistikler | Eşit ağırlık, dinlenme ve gelecek günler, bireysel/genel seriler, beş rapor aralığı, geçmiş düzeltme ve birim değişimi testleri |
| Yedek ve kurtarma | Günlük kontrol, 30 kopya, dosya bütünlüğü, kurtarma kopyası, geri yükleme ve Türkçe CSV testleri |
| Arayüz ve dağıtım | Windows x64 ortamında gerçek Qt offscreen arayüz testleri; kaynak ve paket açılış/güvenli çıkış kontrolleri. Yerel tepsi, gerçek güç olayları ve oturum açılışı bu sürümde ayrıca test edilmedi. |

Kaynak ve paketlenmiş uygulama ayrı kontrol verileriyle sınanır. Otomatik testler her Windows sürümü, ekran ölçeği veya bildirim tercihini kapsamaz. Güncel sürümün doğrulanan kapsamı `DELIVERY.md` ve `REVIEW-v1.3.0.md` dosyalarındadır.

## 1.3.0 yeni arayüz ve tırmanış

**Dağ, yolculuğun kendisi.** Genel Bakış'ın üstündeki dağ fotoğrafında 30 adımlık bir patika sırt çizgisini izler. İşaret bulunduğun adımı, bayrak zirveyi gösterir. Tırmanış, aktif hedeflerin güncel dönemlerinden en erken başlayanın ilk gününde başlar ve 30 takvim günü sürer.

| Gün | Sonuç |
|---|---|
| O günün bütün hedefleri bitti | 1 adım yukarı |
| Bir kısmı yapıldı | Yerinde kalırsın |
| Hiç çalışılmadı | 1 adım geri (başlangıcın altına inilmez) |
| Bütün hedefler bitti ve süre hedeflerinin toplamının en az %10'u kadar fazladan çalışıldı | Geride kalınmışsa 1 telafi adımı daha |

Geçen uygun gün sayısından ileride olunamaz; telafi adımı yalnızca kaybedilen adımları kapatır. Dinlenme günleri ve aktif hedefi olmayan günler sayılmaz. Açık olan bugünkü gün, bütün hedefler bitince sayılır; bitmeden önce ceza yazılmaz.

**Bugünün hedefleri.** Her hedef bir halka ve tek düğmedir. Süre hedefinde düğme zamanlayıcıyı başlatır, duraklatır veya sürdürür; başka bir hedefin düğmesi çalışan hedefi kaydedip yenisine geçer. Sayfa, adet ve tamamlama hedeflerinde düğme o günün kayıt penceresini açar. Altındaki **Odak** satırı aynı zamanlayıcının notunu, **Durdur** düğmesini ve elle süre eklemeyi içerir.

**Son 7 gün.** Her gün için bir işaret: yukarı ok, çizgi, aşağı ok, dinlenme veya süren gün.

**Hedefler.** 30 günlük takvim hücreleri bu sayfaya taşındı; bir güne tıklamak o günün kaydını açar.

**Mini zamanlayıcı.** Pencere tepsiye küçültüldüğünde ve bir oturum sürerken ekranın sağ altında küçük, her zaman üstte duran bir zamanlayıcı görünür; sürüklenebilir, Ayarlar'dan kapatılabilir.

Menü üstte tek satırdır: Genel Bakış, Hedefler, İstatistikler, Geçmiş, Ayarlar. Rakamlar Windows'un Consolas yazı tipiyle gösterilir; başka yazı tipi eklenmedi.

## 1.2.3 iyileştirmeleri

**Küçük ve hızlı veri dosyası.** Zamanlayıcı güvenlik için her 5 saniyede ayrı bir kayıt yazar. Bu parçalar artık açılışta ve günde bir kez arka planda tek oturum satırında birleştirilir; günlük toplamlar, seriler ve raporlar aynı kalır. Günde 8 saatlik bir ay yaklaşık 150.000 satırdan 100 satıra, 48 MB'tan 0,2 MB'ın altına iner. İlk büyük birleştirmeden önce yedek klasörüne `birlestirme-oncesi-…sqlite3` adlı ayrı bir kopya yazılır; her şey yolundaysa bu dosyayı silebilirsiniz.

**Canlı sayaç.** Çalışan hedefin kartı ve "Günlük hedefe kalan" satırı her saniye ilerler. Tepsi simgesinin ipucu çalışan hedefi ve süreyi gösterir. Zamanlayıcı kendiliğinden durduysa nedeni (uyku, saat değişimi, uzun kesinti) zamanlayıcı panelinde yazar.

**Daha az kesinti.** CSV dışa aktarma, **Şimdi Yedekle** ve gün bitiş saatini değiştirmeyen ayar kayıtları zamanlayıcıyı artık duraklatmaz; ölçülen süre kaydedilir ve çalışma devam eder. Ekran yenilemesindeki bir sorun zamanlayıcıyı durdurmaz, yalnızca günlüğe yazılır. Günlük yedek her dakika yerine günde bir kez doğrulanır.

**Küçük ekranlar ve Windows kapanışı.** Pencere ilk açılışta ekrana sığdırılır; en küçük boyut 960×600'dür (dar pencerede yatay kaydırma çıkabilir). Pencere ilk kez tepsiye küçüldüğünde bir kez bilgilendirme gösterilir. Windows oturumu kapanırken süre kaydedilir ve uygulama kapanışı engellemez.

## 1.2.2 güvenilirlik düzeltmeleri

Geri yüklemenin ilk kurtarma kopyası oluşturulamazsa mevcut veri değiştirilmez. Bozuk tarih, çalışma programı, hedef, tablo ilişkisi veya süre dağılımı içeren yedekler yüklenmeden reddedilir. SQLite rollback journal da izole kontrol ve kurtarma kopyasına dahildir.

Zamanlayıcı kayıt hatasında son güvenilir süreyi dondurur; yeniden deneme beklemesini çalışma saymaz. Son süre kaydedilemezse normal tam çıkış durdurulur ve yeniden deneme sunulur. Ani güç kaybında henüz kalıcılaştırılmamış süre geri kazanılamaz.

Tarih eksenindeki otomatik SI ölçeği ve sayfa opaklık geçişi kaldırıldı. Başarısız geçmiş filtresinin eski satırları düzenlenemez. Küçük manuel hedef miktarları ve kaydedilmemiş gün notları korunur. Eşzamanlı açılışta aynı veri klasörünün iki kez kullanılması dosya kilidiyle engellenir.
