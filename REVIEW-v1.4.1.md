# Challenge 30 – 1.4.1 değişiklikleri

Kullanıcının bildirdikleri: Günü Bitir'den sonra İngilizce kartında eski 52 dakikalık sayacın kalması,
istatistiklerin uygulamanın kullanılmadığı günleri de sayması ve raporun düğmeye basmadan yenilenmemesi.

## Düzeltilen hatalar

- **Günü Bitir ve eski oturum:** Gün bitirilirken zamanlayıcı yalnız duraklatılıyordu; duraklatılmış oturum
  (ve sayacı) yeni güne taşınıyor, kart "00:52:20 · DURAKLADI" gösterirken altında yeni günün 0 süresi
  duruyordu. Artık oturum kaydedilip kapatılır; yeni günde sayaç sıfırdan başlar. Aynı kural gün kendiliğinden
  değiştiğinde (04:00) ve uygulama ertesi gün açıldığında da geçerlidir. Çalışan bir oturum gün sınırını
  geçerse süre iki güne doğru bölünür ve sayaç yeni gün için sıfırdan sayar. Eski sürümden kalan duraklatılmış
  oturum da ilk açılışta kapatılır.
- **İstatistik aralığı:** Haftalık, Aylık ve Yıllık aralıklar ilk kayıt gününden önce başlamaz. Önceden ayın
  1'inden başladığı için kullanılmayan günler "günde ortalama" ve "haftanın günleri" ortalamalarını
  düşürüyordu (ör. tek Perşembe çalışması üç Perşembe'ye bölünüyordu). Özel aralıkta da ilk kayıttan önceki
  günler ortalamaya girmez.
- **Tamamlama ortalaması:** Henüz bitmemiş bugünkü gün, başka günler varken ortalamayı düşürmez
  ("2 günün ortalaması · bugün sürüyor").
- **Rapor kendiliğinden yenilenir:** Aralık ya da tarih değişince ayrıca düğmeye basmak gerekmez.
- **Geçmiş listesi** hazır aralık (Bugün / Son 7 / Son 30 gün) seçiliyken yeni günde kendiliğinden ilerler;
  önceden uygulama açık kaldıysa liste dünde kalıyordu.
- Henüz gelmemiş bir güne elle ilerleme eklenemez.
- Gün erken bitirildiyse "gün bitmeden 15 dakika önce" bildirimi artık gelmez.

## Eklenenler

- **Günü Bitir** önce tamamlanmamış hedefleri ve hangi güne geçileceğini söyler; sonunda hedef hedef özet ve
  dağdaki sonuç gösterilir.
- **Yanlışlıkla bitirilen gün geri açılabilir:** Aynı takvim gününde Günü Bitir'e ikinci kez basınca sıradaki
  gün kapatılmaz (önceden bir gün boşa gidebiliyordu); yeni güne kayıt yazılmadıysa gün geri açılır.
- **Geçmiş:** Kapatılmış bir güne ait oturumu düzeltirken ya da silerken uygulama günü yeniden açmayı önerir.

## Testler

- Zamanlayıcı, rapor ve gün kapanışı için yeni testler; arayüz testleri artık gece yarısı ile 04:00 arasında
  çalıştırıldığında da aynı sonucu verir.
