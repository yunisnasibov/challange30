# Challenge 30 – 1.4.0 değişiklikleri

Kullanıcının isteği: uygulamayı sıfırlamak, "yavaş ve garip" gelen geçişleri düzeltmek ve kuru duran
ekranı canlandırmak.

## Hız ve akıcılık

- Ölçüm (`olc.cmd`, örnek veri): sayfa geçişleri 4–32 ms, yani yavaşlık sayfa değiştirmede değildi.
- **Kaydırma:** Fare tekerleği artık her adımda daha uzun ve kayarak ilerler (önceden kısa, takılan adımlar).
- **Titreme:** Her işlemden sonra bütün kartlar yeniden kuruluyordu. Artık yalnız değişen bölüm yenilenir;
  aynı kalan kartlar yerinde durur, değerleri güncellenir.
- **Dağ görseli:** Fotoğraf bir kez çözülür ve her boyut için bir kez çizilir (önceden altı kopya, her
  çizimde yeniden ölçekleme).
- Çalışan zamanlayıcıda kart stili her saniye yeniden hesaplanmaz.

## Canlılık

- **Kutlama:** Bir hedef bugün ilk kez tamamlanınca pencere içinde kısa bir bildirim ve hedef renginde konfeti;
  bütün hedefler bitince daha büyük bir kutlama.
- **Dağ:** Tırmanıcının çevresinde yavaşça soluk alan bir hale; 5., 10., 15., 20. ve 25. adımlarda kamp işaretleri.
- **Rozetler:** İlk adım, 3 ve 7 günlük seri, 10 ve 50 saat, 1. kamp, yarı yol, zirve. Kazanılmayanlar ilerlemesiyle.
- **Halkalar** yeni değerine kayarak gelir; hedef kartlarının arkasında hedef renginde hafif bir ışık var.
- Güne göre selamlama ve her gün değişen kısa bir söz.

## Sıfırlama

- Ayarlar → **Sıfırdan başla → Her Şeyi Sıfırla**: önce `sifirlama-oncesi-…sqlite3` adıyla yedek alır, sonra
  bütün hedefleri, kayıtları, notları ve gün kapanışlarını siler. Tercihler (gün bitiş saati, bildirimler,
  yedek klasörü) kalır.
