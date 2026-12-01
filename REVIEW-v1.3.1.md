# Challenge 30 – 1.3.1 değişiklikleri

Kullanıcının gerçek verisiyle açıldığında görülen hatalar ve eski düzende kalan sayfalar için düzeltme sürümü.

## Düzeltilen hatalar

- **Zirve:** Başlangıçtayken boş geçen gün artık "Dün 1 adım geri indin" diye bildirilmiyor ve "dün buradaydın"
  işareti çizilmiyor; sıfırın altına inilemediği için bu bir düşüş değildir. Son 7 gün şeridinde böyle günler
  kırmızı ok yerine sakin bir "boş gün" işaretiyle gösterilir.
- **Zirveye yetişilemeyen dönem:** Kalan günlerde zirveye çıkmak mümkün değilse ekran bunu açıkça söyler ve
  "Bugünden yeni 30 gün başlat" düğmesi sunar (etkin bütün hedefler için tek işlem, eski kayıtlar korunur).
- **Arşivden çıkarma:** Arşivlenen hedef "Arşivden Çıkar" ile dönemi değişmeden geri gelir. Önceden tek yol yeni
  dönem başlatmaktı.
- **Bugün kayıt varken yeni dönem:** Açık olan bugünkü çalışma gününde kayıt olsa da yeni 30 gün bugünden
  başlatılabilir; bugünün işi yeni dönemin ilk gününe sayılır. Daha sonraki günlerdeki kayıtların üzerine
  yazılmaz (eski koruma sürüyor).
- **Anlamsız değerler:** Halkalarda ve özet kutularında "<%0,1" yerine "%0"; hedef kartında "<1 sn" yerine "0 sn".
- **Duraklatma:** Duraklatılan hedefin halkası süreyi göstermeye devam eder.
- **Sayı ve saat kutuları:** "240 dk", "04:00" gibi alanların kenarlığı ve iç boşluğu düzeldi.
- **İstatistikler:** Sayfa bu ayın raporuyla açılır (önceden yalnızca bugün); alttaki satır artık kesilmiyor.

## Yeniden tasarlanan sayfalar

- **Hedefler:** Her hedef için tek kart – 30 günlük şerit (güne tıklanır), günlük miktar ve çalışma günleri,
  seri / rekor / tam gün / toplam, işlemler. Arşivlenenler ayrı bölümde.
- **İstatistikler:** Açıklamalı özet kutuları, hedeflere göre süre çubukları, haftanın günleri çubukları,
  çalışma takvimi ve hedef dökümü.
- **Geçmiş:** Bugün / Son 7 gün / Son 30 gün hazır aralıkları, hedef renkleri, daha uzun liste.
- **Ayarlar:** Başlık + açıklama satırları ve anahtar düğmeler; yedekleme durumu ayrı kutuda.
- **Pencereler:** Hedef ekleme / düzenleme / yeni dönem ve gün kaydı pencereleri yeni düzende; gün penceresi
  hedefe kalan miktarı önerir ve zamanlayıcıdan gelen süreyi ayrıca gösterir.

## Doğrulama

Mantık testleri (zirve, arşivden çıkarma, yeni dönem) ve arayüz testleri `derle.cmd` / `kontrol.cmd` ile
Windows üzerinde çalıştırılır; sonuçlar `kontrol-sonuc.txt` ve `derleme-sonuc.txt` dosyalarına yazılır.
