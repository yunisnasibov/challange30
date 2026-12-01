# 1.3.0 — yeni arayüz ve tırmanış

Bu sürüm 1.2.3 düzeltmelerinin üzerine arayüzü yeniden düzenler ve 30 adımlık tırmanışı ekler. Veritabanı şeması (sürüm 1) ve mevcut hesaplama kuralları değişmedi; tırmanış kaydedilmiş günlük sonuçlardan hesaplanır, ayrı bir kayıt tutmaz.

## Eklenenler

- **Tırmanış hesabı** (`StatsService.climb`): tam gün +1, kısmi gün 0, boş gün −1, geride kalınmışsa hedef üstü çalışmayla +1 telafi. Kurallar `README.md` içindedir.
- **Dağ başlığı** (`ui/widgets.py`, `HeroBanner`): uygulamadaki dağ fotoğrafının sırt çizgisi elle izlenip 67 nokta olarak koda yazıldı; patika ve işaret bu çizgiye çizilir. Pencere genişliği ne olursa olsun patikanın başı, zirve ve bayrak görünür kalacak biçimde ölçeklenir.
- **Hedef kartları**: halka (`Ring`), ilerleme ve tek düğme. Var olan zamanlayıcı mantığını kullanır; yeni bir zamanlayıcı yolu eklenmedi.
- **Son 7 gün** şeridi (`StepChip`) ve üç satırlık kural kutusu.
- **Mini zamanlayıcı** (`MiniTimer`): pencere tepsideyken ve oturum sürerken görünür.
- **Üst menü**: yan çubuk kalktı. Sayfa başlıkları dağ fotoğraflı şerit oldu.
- **Yeni simge**: `icon.svg` ve `icon.ico` yeni logoyla değişti.
- **`kontrol.cmd` / `derle.cmd`**: çift tıklamayla test, ekran görüntüsü ve paketleme.

## Tasarım taslağından farklar

- Başlıklar için ayrı yazı tipi (Bricolage Grotesque) ve rakamlar için JetBrains Mono eklenmedi; bu ortamda yazı tipi dosyaları indirilemedi. Başlıklar Manrope, rakamlar Consolas ile yazılır.
- İstatistikler, Geçmiş ve Ayarlar sayfaları yeni renk ve başlık şeridini aldı ama yerleşimleri 1.2.3 ile aynıdır: çizgi grafik, takvim ısı haritası ve tablolar korundu. Taslaktaki sütun grafik, gün zaman çizelgesi ve açma kapama düğmeleri bu sürümde yok.
- Genel Bakış'ta hedef kartlarının altında bir **Odak** satırı kaldı (hedef seçimi, not, Durdur, elle ekleme). Taslakta bu satır yoktu; not yazmak ve oturumu bitirmek için gerekli.
- "Manzara günün saatine uysun" ve vurgu rengi seçimi yapılmadı.

## Doğrulama

- **Windows'ta bütün testler geçti: 379 test, 0 başarısız** (18 Kasım 2026, Python 3.12.14, PySide6 6.12, 28,75 sn). Bunların 256'sı arayüz dışı, 87'si önceki arayüz ve açılış testi, 36'sı yeni arayüz testidir (`tests/test_ui_v13.py`): hedef kartı düğmeleri, başlık metinleri, patika geometrisi ve işaretin çizildiği piksel (7 genişlik × 4 konum), özel çizimlerin dört pencere boyutunda hatasız boyanması, mini zamanlayıcı, altı hedefle 1120 genişlikte yatay kaydırma olmaması.
- **Örnek veriyle 25 ekran görüntüsü alındı ve gözle incelendi** (beş sayfa iki pencere boyutunda, çalışan zamanlayıcı, mini zamanlayıcı, gün ve hedef pencereleri, boş günden sonraki durum). Görülen sorunlar düzeltildi: seçili menü yazısının kırpılması, dar pencerede zirve etiketinin bayrağın üstüne binmesi, gün penceresindeki beyaz tablo köşesi, sayaçta ilk saniyede "<1 sn" yazması, son 7 gün şeridindeki boşluk.
- **Bu düzeltmelerden sonra testler yeniden çalıştırılmalıdır**; `derle.cmd` paketlemeden önce bütün testleri çalıştırır ve biri başarısız olursa durur.
- Testler Qt'nin ekransız (offscreen) kipinde çalışır. Gerçek tepsi simgesi, mini zamanlayıcının masaüstündeki görünümü, uyku olayı ve Windows oturum kapanışı otomatik testlerin dışındadır.
- Bu çalışma ortamında (Linux) arayüz dışındaki 256 test ayrıca geçti.
