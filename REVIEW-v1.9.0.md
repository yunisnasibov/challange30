# Challenge 30 · 1.9.0

- **Uygulama içi güncelleme** (`challenge30/updater.py`, Ayarlar → Güncelleme): açılıştan 12 sn sonra ve 6 saatte bir GitHub Releases'a bakar; yeni sürüm varsa üst çubukta "Güncelleme var" ve bildirim. "Güncelle ve yeniden başlat": o bilgisayara uygun paket (Windows / Apple Silicon Mac, yoksa Intel Mac) indirilir, boyutu ve ZIP bütünlüğü doğrulanır; uygulama kapanınca küçük bir betik kurulum klasörünü (Windows: robocopy /MIR, Mac: .app değiştirme, hata olursa eskisi geri konur) yenisiyle değiştirir ve uygulamayı yeniden açar. Veriler başka klasörde olduğu için değişmez.
- "Otomatik denetle" ayarı (varsayılan açık); kapalıyken uygulama internete hiç bağlanmaz. Kaynak koddan çalışırken kendiliğinden denetlemez.
- Senkron açıksa panel diğer bilgisayarın sürümünü de gösterir ("Mac'te 1.9.1 var, bu bilgisayarı da güncelle").
