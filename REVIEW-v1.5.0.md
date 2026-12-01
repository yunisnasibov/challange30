# Challenge 30 – 1.5.0 değişiklikleri

## Telafi: fazla çalışma eksik günleri doldurur

- Bir günün çalışması önce kendi hedefini doldurur. Artan süre aynı hedefin, dönemin en eski eksik gününden
  başlayarak boşlukları kapatır. Boşluk kalmadıysa **birikim** olarak durur ve sonraki eksik günü, o gün bitince kapatır.
- Hedefler ayrıdır: İngilizce'nin fazlası yalnız İngilizce'nin boşluğunu doldurur.
- Bugün (bitmemiş gün) birikimden pay almaz; hâlâ çalışılabilir.
- Yeni 30 gün başlayınca eski dönemin kapanmamış açığı silinir, **birikim taşınır**.
- Kayıtlı süreler değişmez; yalnız günlerin sayımı değişir. Seri yine yalnız o gün gerçekten tamamlanan günleri sayar.

## Dağ

- Sonradan dolan gün de 1 adımdır; boş günün cezası silinir.
- Eski "fazladan çalışınca kaybettiğin bir adımı geri al" kuralı kaldırıldı (telafi aynı işi yapıyor).
- **Dinlenme günü de bir adım sayılır.** Önceden haftada 6 gün çalışan biri 30 günde en fazla ~26 adıma
  çıkabiliyordu; zirve hiç ulaşılamıyordu.
- Tahmin: "Bu tempoyla dönem sonunda N. adımda olursun."

## Hesap sayfası (yeni)

- **Bu hafta / Bu ay / Bu 30 gün / Bu yıl:** gereken (kartlardaki günlük hedef × çalışma günleri), yapılan,
  bugüne kadar gereken, fark (geride / önde), kalan günlerde günde gereken, bu tempoyla varılacak miktar.
- Hafta ve ay takvime göredir (pazartesi, ayın 1'i). 30 günü dolan bir dönemden sonra yeni dönem başlatmak bu
  hesabı kesmez; bir dönemi yarıda bırakıp yeniden başlatırsan bırakılan günler hafta ve ayda borç yazılmaz.
  Yıl hesabı ve biten aylar tam kayıttır.
- **Geçen hafta** özeti, **Geçmiş aylar** ve **Geçmiş 30 günler** arşivi. Arşiv kayıtlardan hesaplanır:
  eski bir kaydı düzeltirsen satır da düzelir.

## Genel Bakış ve Hedefler

- Her hedef kartında durum satırı: "3 sa 20 dk geride · bugün +12 dk telafi", "30 dk birikim" ya da "Yolunda".
  Öneri, açığı dönemin kalan çalışma günlerine yayar.
- Hedefler sayfasında sonradan dolan günler soluk renkte ve "Sonradan tamamlandı" olarak görünür;
  "Tam gün" sayısı telafiyi ayrıca yazar.
- İki yeni rozet: Telafi, Tam ay.

## Mola hatırlatıcısı

- Zamanlayıcı aralıksız 50 dakika çalışınca mola, mola süresi (10 dakika) dolunca devam bildirimi.
  Süreler Ayarlar'dan değişir; kapatılabilir.

## Tasarım

- Durum önce: üstte tek cümlelik durum, altında ayrıntı, en altta arşiv.
- Üç durum rengi her yerde aynı: yeşil önde / gri yolunda / sarı-pembe geride.
- İstatistiklerdeki çalışma takvimi sola yaslı, sıkı bir ızgara oldu.
