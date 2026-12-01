# Challenge 30 — ek inceleme düzeltmeleri

8 Ekim 2026 · Sürüm 1.2.1

Bu sürüm, 1.2 incelemesinden sonra bildirilen iki P2, bir P3 ve ek ayar/gösterim maddelerini ele alır. Dağ manzaralı tasarım ve önceki özellikler korunur.

| Bulgu | Düzeltme ve sınır | Doğrulama |
|---|---|---|
| Geçersiz yedek ayarı | `99:00` gibi gün kesimleri, bozuk JSON, yanlış tercih türleri ve geçersiz mantıksal gün tarihleri başlangıç/yedek doğrulamasında reddedilir. Desteklenen kısmi eski zamanlayıcı kontrol noktaları korunur. | Gerçek SQLite dosyalarıyla geçersiz ayarlar; reddedilen geri yüklemede mevcut kayıtların korunması |
| Başarısız açılışta özgün WAL seti değişmesi | Mevcut ana dosya ve WAL özgün dosyalar SQLite ile açılmadan geçici kopyaya alınır. Kopya doğrulanamazsa özgün ana/WAL/SHM dosyaları açılmaz. Kopyalama sırasında değişen main/WAL için sınırlı tekrar ve güvenli ret uygulanır. | Gerçek WAL’da sürüm/şema/ilişki/ayar hataları; ana/WAL/SHM baytlarının öncesi/sonrası eşitliği; geçerli WAL kayıtlarının korunması |
| Bireysel/genel seri tutarsızlığı | Tolerans yalnız gerçek miktar/hedef karşılaştırmasına uygulanır. Genel gün ve seri, bütün uygun hedeflerin tamamlanmasını gerektirir. Eksik bir katkı varken ortalama yüzde %100’e yuvarlanmaz. | Toleransın hemen dışındaki eksik miktarlar, açık/kapalı/geçmiş gün ve karışık hedefler; önceki ondalık eşitlik ve belirgin eksiklik testleri |
| Eski sıfır süreli kaydın notu | Not düzenleme süreyi ve tarih dağılımını yeniden yazmaz. Sıfır kayıtlar silinmez; yeni sıfır oturum oluşturulmaz. Tek, sıfır süreli kayda belirsiz olmayan süre düzeltmesi yapılabilir; çok parçalı belirsiz dağılım için manuel ilerleme mesajı gösterilir. | Gerçek eski sıfır kayıt, kesirli süre, çok parçalı grup, kapalı gün koruması ve pozitif düzeltme |
| Hedef yokken dinlenme mesajı | Aktif hedef bulunmaması, gerçek dinlenme hedeflerinden ayrı gösterilir. | Hiç hedef yok, bitmiş/geçmiş olmayan dönem, gelecekte başlayan dönem ve gerçek dinlenme günü |
| Geri yüklenen Windows başlangıcı | Geri yüklenen tercih Windows başlangıç kaydına da uygulanır. Sistem yazımı başarısız olursa yüklenen veri korunur ve ayrı hata mesajı gösterilir. | Sistem erişimi taklit edilerek açma/kapatma ve yazım hatası; gerçek kullanıcının başlangıç kaydına test amacıyla yazılmaz |
| Gelecek günlerin üretkenlik ortalaması | `average_seconds`, yalnız bugüne kadar geçen seçili tarihlerin süresi ve sayısıyla hesaplanır. Gelecekte önceden kaydedilmiş çalışma aralık toplamında korunur. | Bugünkü ve gelecekteki pazartesi, yalnız gelecek aralık ve geleceğe kayıtlı süre |
| Yedek/CSV öncesi kayıt hatası | Zamanlayıcı duraklatılamazsa arka plan işi başlatılmaz; kullanıcıya Türkçe hata gösterilir. | Başarısız kayıt ve başarılı dışa aktarma/yedek iş akışları |

Dosya koruması hakkında önceki genel iddia daraltılmıştır: doğrulamada reddedilen mevcut dosya seti için bayt eşitliği sınanmıştır. Başarılı açılışta SQLite’ın normal WAL işlemleri dosya biçimini değiştirebilir. Ön kontrol, başka bir uygulamanın kopya alındıktan sonra yaptığı yazımları kilitlemez; eşzamanlı dış yazarlara karşı koşulsuz bayt koruma garantisi verilmez.

Yedek doğrulaması da kaynak dosya setini kopyalar; SQLite yalnız geçici kopyayı açar. Doğrulanmış veri sabit bir bellek görüntüsünden geri yüklenir. Böylece kaynak yedeğin WAL/SHM dosyaları doğrulama sırasında değiştirilmez ve WAL’daki tamamlanmış kayıtlar dahil edilir.

Günlük otomatik yedek politikası aynıdır: o gün ilk alındığı andaki görüntüdür. Sonraki çalışmalar için Şimdi Yedekle kullanılabilir. Tam test sonucu ve Windows paket kontrolleri teslim notunda ve `Challenge30-v1.2.1-Dogrulama.json` dosyasında yer alır.
