# Challenge 30 · 2.0.1

- İçerik 2.0.0 ile aynı (yeni tasarım).
- Test düzeltmesi: `test_adding_working_days_later_does_not_drop_the_climber_for_past_days` yalnız pazartesi geçebiliyordu (bu haftanın geçen günleri çalışılmamış sayılıp tırmanıcıyı düşürüyordu). Artık bugüne kadarki bütün hafta içi günler doldurulur; haftanın her günü için saat dondurularak denendi. 2.0.0'ın paketleri bu yüzden derlenemedi.
- Gecikmeli görev hatırlatması (açılıştan 3 sn sonra) veri dosyası kapandıktan sonra çalışırsa artık hata vermez; testlerde ara sıra görülen "closed database" hatası buydu.
