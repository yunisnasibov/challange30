# Challenge 30 1.3.0 — teslim ve doğrulama

18 Kasım 2026 · kaynak klasörü

**Windows'ta 379 otomatik testin hepsi geçti** (Python 3.12.14, PySide6 6.12) ve 25 ekran görüntüsü incelendi. Ardından yapılan küçük görsel düzeltmeler için testler `derle.cmd` ile yeniden çalıştırılır. Ayrıntılar `REVIEW-v1.3.0.md` dosyasındadır.

## Kontrol

`kontrol.cmd` dosyasına çift tıklayın. Bütün testleri çalıştırır ve örnek veriyle her ekranın görüntüsünü alır:

- `kontrol-sonuc.txt` — test çıktısı
- `kontrol-testler.xml` — test raporu
- `kontrol-ekranlar\` — ekran görüntüleri

Kişisel verilerinize dokunmaz; geçici veriler kullanır.

## Windows uygulamasını üretme

Kontrol temiz çıktıktan sonra `derle.cmd` dosyasına çift tıklayın. Testleri yeniden çalıştırır, `dist\Challenge30\Challenge30.exe` dosyasını üretir ve açılışını dener. **Exe ve `_internal` klasörünü birlikte tutun.**

## Güncelleme

Eski uygulamayı tepsi menüsündeki **Tamamen Kapat** ile kapatın. Yeni sürüm aynı `%LOCALAPPDATA%\Challenge30` veri klasörünü kullanır ve verileri sıfırlamaz. İlk açılışta eski 5 saniyelik kayıt parçaları birleştirilir; çok parça varsa önce yedek klasörüne `birlestirme-oncesi-…sqlite3` kopyası yazılır. Tırmanış, mevcut kayıtlarınızdan hesaplanır.

## Sınırlar

Ani güç kaybında son kayıttan sonraki en çok 5 saniyelik süre geri kazanılamaz. Otomatik yedek günde bir anlık kopyadır. Gerçek uyku olayı, Windows oturum kapanışı, tepsi bildirimleri ve farklı ekran ölçekleri otomatik testlerin dışındadır.
