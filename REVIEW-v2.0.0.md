# Challenge 30 · 2.0.0 — yeni tasarım

Eski tasarım `eski-tasarim` etiketinde (1.9.6) duruyor; bu sürüm `yeni-tasarim` dalında.

## Ne değişti
- **Üst menü:** ortalanmış sekmeler (seçili olan yeşil alt çizgili), alevli seri, zil düğmesi (son bildirimler).
- **Sayfa başlıkları:** her sayfanın kendi fotoğrafı (Genel Bakış zirve, Hedefler kayalıklar, Hesap nehir, Görevler göl evi; Ayarlar eski dağ fotoğrafı), tarih satırı, büyük başlık.
- **Genel Bakış:** zirveye çıkan patika yeni fotoğrafta (kamp, zirve bayrağı, dünkü yer notu korunuyor); tek satır zamanlayıcı çubuğu; hedef kartlarında ikon, büyük halka, kalan süre; "Haftalık hedef" ve "Bugünün görevleri" yan yana.
- **Hedefler:** Aktif/Arşiv sekmesi, dolduğu kadar renklenen gün kutuları, kartta "Dönem hedefi · kalan · telafi için günde +X" satırı, işlemler … menüsünde.
- **Görevler:** İş/Ders/Kişisel filtresi, sıralama, açılıp kapanan gruplar, takvim (güne tıklayınca o günün görevleri), haftalık özet.
- **Hesap:** tek kartta özet kutuları (+ "Bugün kalan"), halka için "Bugüne kadar / Ay hedefi" seçimi, CSV indir, Geçmiş çubuğu (oturumlar, geçmiş aylar, 30 günlük dönemler).
- **Ayarlar:** Çalışma düzeni, Bildirimler, Senkronizasyon ve yedekleme, Uygulama, Verileri sıfırla kartları.
- **Yeni:** hedef ikonu (hedef penceresinde seçilir, adından tahmin edilir; `goal_icons` ayarı olarak saklanır, tablo şeması değişmedi), zil ile son bildirimler (`bildirimler.json`, yalnız bu cihaz), zamanlayıcıdaki tam ekran düğmesi mini zamanlayıcıya geçer.
- **Mac ikonu:** kenardaki gri gölge kaldırıldı.

## Hiçbir sayı çıkarılmadı
Eski ve yeni tasarım aynı örnek veriyle açılıp her sayfadaki bütün yazılar karşılaştırıldı: eski sürümde görünen her sayı yenisinde de var. Yalnız tarih yazımı değişti (03.12.2026 → 3 Ara 2026; tam hali ipucunda).
Geride/birikim etiketi, telafi önerisi, gün bitimine kalan süre, oturum notu, Günü erken kapat, son 7 gün, tırmanış kuralları, rozetler, 4 özet kutusu, son çalışmalar, tahmin ve eksik gün cümleleri, geçen hafta, haftada X gün hesapları, geçmiş tablolar, senkron/güncelleme/yedek ayrıntıları yerinde.
