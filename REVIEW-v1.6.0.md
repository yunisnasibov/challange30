# Challenge 30 1.6.0

## Yenilikler

- **Hedef silme.** Hedefler sayfasındaki kartlarda ve arşivde "Sil" düğmesi var. Onay penceresi neyin
  silineceğini sayar (oturumlar, elle eklenenler, notlar). Silmeden önce `silme-oncesi-…` yedeği alınır;
  Ayarlar → Yedekten Geri Yükle ile geri getirilebilir.
- **Plan değişikliği bütün döneme uygulanır.** Günlük miktar ya da çalışma günleri değişince bu 30 günlük
  dönemin tamamı (kapalı günler dahil) yeni plana göre hesaplanır; hafta, ay ve yıl da buna göre. Bitmiş
  dönemler korunur. Ölçü birimi değişikliği yine bugünden başlar. Düzenleme penceresi tarih sormaz; günlük
  miktar artırılırken uyarır. Eski verilerde çalışan dönem ilk açılışta bir kez son plana göre yeniden
  kurulur (önce `plan-kurali-oncesi-…` yedeği).
- **Dağ: her biten hedef adımın bir payı.** Dört hedefin dördü bitince 1 adım, biri bitince ¼ adım.
  Çalışılıp hiçbiri bitmeyen gün yerinde, hiç çalışılmayan iş günü 1 adım geri. Bugün biten hedefler hemen
  görünür (4¼ adım gibi).
- **Hesap:**
  - Gerçekçi olmayan tempo açıkça söylenir; o hedef için yeni 30 gün başlatma düğmesi çıkar.
  - Ay/hafta/yıl dönemden uzunsa cümle planın bittiği günü söyler ("18 Aralık'a (dönem sonu)").
  - İlk iki gün içinde yeniden başlatılan dönem (yanlış başlangıç) yıllık hesaba ve geçmiş aylara girmez.
  - Hedefler Genel Bakış'taki gibi halkalı kartlarda: halka bugüne kadar gerekenin yüzde kaçının yapıldığını
    gösterir; süreler dakikasına kadar tam yazılır. (Sayıları yuvarlama denendi, geri alındı.)
