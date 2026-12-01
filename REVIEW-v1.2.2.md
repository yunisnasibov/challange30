# 1.2.2 düzeltmeleri

Bu sürüm, 1.2.1 incelemesinde bulunan ve düzeltme sırasında doğrulanan ek sorunları ele alır. Kaynaklar ayrı çalışma kopyasında değiştirilmiştir; kullanıcının eski ZIP'i ve gerçek uygulama verileri korunmuştur.

## Veri ve geri yükleme

- İlk RAM kurtarma kopyası başarısız olduğunda boş kopyanın canlı DB'ye geri yazılması engellendi. Gerçek SQLite kaynak sınırıyla `SQLITE_FULL` regresyonu mevcut verinin korunduğunu doğrular.
- Başarılı kurtarma kopyasından sonra restore veya zamanlayıcı kontrol noktasını temizleme hatası olursa bütün işlem eski veriye döner.
- Doğrulama artık tablo anahtarlarını ve gerekli ilişkileri, domain tarihlerini, çalışma programlarını, birimleri, sonlu miktarları, dönem/günlük hedef uyumunu ve oturum dağılım toplamlarını kontrol eder. Bozuk JSON, tarihler, sıfır hedefler ve JSON sayısal taşması yüklenmeden reddedilir.
- Meşru eski sıfır oturumlar, allocationsız sıfır kayıtlar ve erken yeniden başlayan dönemlerin geçmişi kabul edilmeye devam eder. Eski sıfır oturumu pozitif süreye çevirmek için tek bir kayıtlı gün gerekir; tarihsiz veya çok günlü kayıt notu korunur ve manuel kayıt önerilir.
- İzolasyon ve kurtarma `-journal` dosyasını kapsar. Hot rollback journal'ın kurtarma işlemi özgün dosyada değil özel kopyada gerçekleşir. Hatalı ön kontrolde özgün ana/WAL/SHM/journal dosyaları korunur.

## Zamanlayıcı ve açılış

- Uyku, saat değişimi, yazım veya hedef okuma hatası sonrası tekrar denemede dışlanan aralık ya da bekleme yeniden sayılmaz. Son güvenilir buffer dondurulur; aynı segment kimliğiyle bir kez kaydedilir ve zamanlayıcı duraklar.
- Gerçek SQLite testi çoklu yazım hataları, atomik geri alma, 04:00 sınırını geçen yeniden deneme ve kurtarma/devam sonrası kesirli süreleri doğrular.
- Bozuk kurtarma kimliği, segment, oturum anahtarı ve süre türleri reddedilir; kayıtlı oturumlar değiştirilmez.
- Dosya kilidi eşzamanlı iki açılışın aynı veritabanını kullanmasını engeller. Çökmüş sürecin kilidi kurtarılabilir; mevcut eski sürümün IPC endpoint'i de korunur.
- Çok uzun aralıkta son güne küçük negatif süre yazılmasına yol açan toplama hatası giderildi. Sınırlı kümülatif oranların farkı kullanılır; büyük sonlu sürelerin ara çarpımda taşması da önlenir. 30/365/3650 günlük sınırlar ve SQLite doğrulaması test edildi.

## Arayüz

- Tarih eksenindeki otomatik SI ölçeklemesi kapatıldı; “×0.001” gibi anlamsız etiketler oluşmaz.
- Önceki sayfanın grafikte silik kalma riskini taşıyan sayfa opaklık efekti kaldırıldı. Hızlı geçişlerden sonra grafik karesi temiz başlangıç karesiyle karşılaştırıldı. Eski tek ekran görüntüsündeki sorunun kök nedeni kesinleştirilemedi; bütün donanımlar için çizim garantisi verilmez.
- Başarısız veya geçersiz tarih filtresinde eski geçmiş satırları düzenlenemez/silinemez; başarılı tekrar sorgu tabloyu açar.
- Manuel giriş küçük hedeflerle uyumlu hassasiyet ve aralık kullanır.
- Gün notu kaydedilmeden kapatma/vazgeçme/X, açık vazgeçme onayı olmadan notu kaybetmez. Kapalı gün notu salt okunurdur.
- DB ayar kaydı hata verirse uygulanmış Windows başlangıç tercihi önceki değerine döndürülür. Sistem geri alma da başarısızsa durum ayrıca açıklanır.
- Son zamanlayıcı kaydı hata verirse normal tam çıkış ve tepsisiz X uygulamayı açık tutar. Yeniden denemeden sonra aynı süre bir kez kaydedilir.
- Tepsi menüsündeki Duraklat kayıt hatasını yakalar, örneklemeyi durdurup güvenli yeniden deneme sunar. Bekleme aralığı çalışma sayılmaz.

## Doğrulama kapsamı

**329 test geçti, 0 başarısız, 0 atlanan; 28,58 saniye.** Testler pytest fixture/parametrizasyonuyla doğrudan kaynak çalışma kopyasında yürütüldü. SQLite dosyaları ve Qt font/görsel varlıkları gerçektir. Qt offscreen, Windows başlangıç kayıtları ise taklit entegrasyonla sınandı.

Üç farklı veri bölüşümüyle 24 günlük karma birim/rest day geçmişi; dönem yenileme, arşiv/yeniden başlatma, gün kapatma/yeniden açma, geçmiş düzeltme, CSV, uygulama yeniden başlatma ve restore üzerinden aynı raporu korudu.

Normal 5 saniyelik kontrol noktası ve 15 saniyeden uzun güvenilmez örnekleme aralığını dışlama politikası korunur. Günde tek otomatik yedek gün içindeki sonraki kayıtları kendiliğinden güncellemez. Testler bütün platform ve donanım hatalarının yokluğunu garanti etmez.
