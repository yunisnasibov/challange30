"""Çizgi ikonlar (24×24, yuvarlak uçlu). Hepsi bu projede çizildi; renk çağıran tarafından verilir."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Her ikon yalnız SVG gövdesidir; çizgi rengi ve kalınlığı dış <svg> etiketinden gelir.
SHAPES = {
    # Hedef ikonları (hedef kartlarında ve hedef penceresinde seçilir)
    'globe': '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/>',
    'code': '<path d="M8.5 7.5 4 12l4.5 4.5"/><path d="M15.5 7.5 20 12l-4.5 4.5"/><path d="M13.5 5l-3 14"/>',
    'briefcase': '<rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M8.5 7V5.5A1.5 1.5 0 0 1 10 4h4a1.5 1.5 0 0 1 1.5 1.5V7"/><path d="M3 12.5h18"/><path d="M10.5 12.5v1.5h3v-1.5"/>',
    'book': '<path d="M12 6.5C10.3 5.2 8 4.5 4 4.5v13c4 0 6.3.7 8 2 1.7-1.3 4-2 8-2v-13c-4 0-6.3.7-8 2z"/><path d="M12 6.5v13"/>',
    'dumbbell': '<path d="M6.5 7v10"/><path d="M17.5 7v10"/><path d="M3.5 9.5v5"/><path d="M20.5 9.5v5"/><path d="M6.5 12h11"/><path d="M3.5 12h3"/><path d="M17.5 12h3"/>',
    'target': '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5.2"/><circle cx="12" cy="12" r="1.4"/>',
    'pen': '<path d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="M13.5 6.5l4 4"/>',
    'music': '<path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
    'heart': '<path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 7.5 2.5C19.5 15.4 12 20 12 20z"/>',
    'brain': '<path d="M9 4.5a3 3 0 0 0-3 3 3 3 0 0 0-2 5.2A3 3 0 0 0 7 17.5a2.5 2.5 0 0 0 5 .5V6.5a2 2 0 0 0-3-2z"/><path d="M15 4.5a3 3 0 0 1 3 3 3 3 0 0 1 2 5.2 3 3 0 0 1-3 4.8 2.5 2.5 0 0 1-5 .5"/>',
    'chart': '<path d="M4 20h16"/><rect x="5.5" y="11" width="3" height="6" rx="1"/><rect x="10.5" y="7" width="3" height="10" rx="1"/><rect x="15.5" y="4" width="3" height="13" rx="1"/>',
    'star': '<path d="M12 3.8l2.5 5.2 5.7.7-4.2 3.9 1.1 5.6L12 16.4l-5.1 2.8L8 13.6 3.8 9.7l5.7-.7z"/>',
    'run': '<circle cx="14.5" cy="4.5" r="1.8"/><path d="M6 21l3.5-5 3 2 1.5-6"/><path d="M8 10.5l3.5-2.5 3.5 1 2 3.5h3"/>',
    'leaf': '<path d="M5 19c0-9 5-14 15-14 0 10-5 15-14 15"/><path d="M5 19c3-4 6-6 10-8"/>',
    'mountain': '<path d="M3 19l6.5-11 4 6.5 2-3L21 19z"/><path d="M9.5 8l1.5 2.5"/>',
    # Arayüz ikonları
    'clock': '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    'stopwatch': '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 9.5v4l2.5 1.5"/><path d="M10 2.5h4"/><path d="M12 2.5v3.5"/><path d="M18.5 6.5l1.3-1.3"/>',
    'target-arrow': '<circle cx="11" cy="13" r="8"/><circle cx="11" cy="13" r="4"/><path d="M11 13l8-8"/><path d="M16 5h3v3"/>',
    'hourglass': '<path d="M6.5 3.5h11"/><path d="M6.5 20.5h11"/><path d="M7.5 3.5c0 4 4.5 5.5 4.5 8.5s-4.5 4.5-4.5 8.5"/><path d="M16.5 3.5c0 4-4.5 5.5-4.5 8.5s4.5 4.5 4.5 8.5"/>',
    'calendar': '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17"/><path d="M8 3v4"/><path d="M16 3v4"/><path d="M8 14h.01"/><path d="M12 14h.01"/><path d="M16 14h.01"/><path d="M8 17.5h.01"/><path d="M12 17.5h.01"/>',
    'download': '<path d="M12 4v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M4.5 19.5h15"/>',
    'history': '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3.5 4.5V9H8"/><path d="M12 7.5V12l3 2"/>',
    'cloud': '<path d="M7 18.5h10a4.5 4.5 0 0 0 .6-9A6 6 0 0 0 6.2 11 3.8 3.8 0 0 0 7 18.5z"/>',
    'bell': '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0"/>',
    'flame': '<path d="M12 21c-3.9 0-6.5-2.6-6.5-6.2 0-3.4 2.5-5.2 3.5-8.3 1.6 1.2 2.4 2.6 2.6 4.1 1.2-1.4 1.6-3.4 1.4-5.6 3.3 2.2 5.5 5.6 5.5 9.4 0 3.9-2.6 6.6-6.5 6.6z"/>',
    'sliders': '<path d="M4 7h10"/><path d="M18 7h2"/><circle cx="16" cy="7" r="2"/><path d="M4 12h3"/><path d="M11 12h9"/><circle cx="9" cy="12" r="2"/><path d="M4 17h11"/><path d="M19 17h1"/><circle cx="17" cy="17" r="2"/>',
    'shield': '<path d="M12 3.5l7 2.6V11c0 4.6-3 8-7 9.5-4-1.5-7-4.9-7-9.5V6.1z"/><path d="M9 12l2.2 2.2L15.5 10"/>',
    'trash': '<path d="M4.5 6.5h15"/><path d="M9.5 6.5V4.5h5v2"/><path d="M6.5 6.5l1 13h9l1-13"/><path d="M10.5 10.5v5.5"/><path d="M13.5 10.5v5.5"/>',
    'link': '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    'refresh': '<path d="M19.5 12a7.5 7.5 0 0 1-13.1 5"/><path d="M4.5 12a7.5 7.5 0 0 1 13.1-5"/><path d="M17.5 3.5v3.7h-3.7"/><path d="M6.5 20.5v-3.7h3.7"/>',
    'folder': '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    'plus': '<path d="M12 5v14"/><path d="M5 12h14"/>',
    'play': '<path d="M7.5 5.2v13.6a.7.7 0 0 0 1.1.6l10.2-6.8a.7.7 0 0 0 0-1.2L8.6 4.6a.7.7 0 0 0-1.1.6z" fill="currentColor"/>',
    'pause': '<rect x="6.5" y="5" width="3.6" height="14" rx="1.2" fill="currentColor"/><rect x="13.9" y="5" width="3.6" height="14" rx="1.2" fill="currentColor"/>',
    'stop': '<rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor"/>',
    'expand': '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9"/><path d="M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9"/><path d="M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15"/><path d="M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>',
    'check': '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    'chevron-down': '<path d="M6 9.5l6 6 6-6"/>',
    'chevron-left': '<path d="M14.5 6l-6 6 6 6"/>',
    'chevron-right': '<path d="M9.5 6l6 6-6 6"/>',
    'arrow-right': '<path d="M5 12h14"/><path d="M13.5 6.5 19 12l-5.5 5.5"/>',
    'arrow-up-right': '<path d="M7 17 17 7"/><path d="M8.5 7H17v8.5"/>',
    'more': '<circle cx="5.5" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="18.5" cy="12" r="1.4" fill="currentColor"/>',
    'note': '<path d="M5.5 3.5h9l4 4v13h-13z"/><path d="M14.5 3.5v4h4"/><path d="M8.5 12.5h7"/><path d="M8.5 16h5"/>',
    'moon': '<path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10z"/>',
    'edit': '<path d="M4.5 19.5h4l10-10-4-4-10 10z"/><path d="M13 7l4 4"/>',
    'archive': '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1.2"/><path d="M5 9v9.5a1.5 1.5 0 0 0 1.5 1.5h11a1.5 1.5 0 0 0 1.5-1.5V9"/><path d="M10 13h4"/>',
    'restart': '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v4h4"/>',
    'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.6h.01"/>',
    'badge': '<circle cx="12" cy="9.5" r="5.5"/><path d="M8.8 14l-1.3 6.5L12 18l4.5 2.5-1.3-6.5"/>',
    'list': '<path d="M9 6.5h11"/><path d="M9 12h11"/><path d="M9 17.5h11"/><path d="M4.5 6.5h.01"/><path d="M4.5 12h.01"/><path d="M4.5 17.5h.01"/>',
    'sort': '<path d="M7 4.5v15"/><path d="M3.5 16 7 19.5 10.5 16"/><path d="M14 7h6.5"/><path d="M14 12h5"/><path d="M14 17h3.5"/>',
    'devices': '<rect x="3" y="4.5" width="13.5" height="10" rx="1.5"/><path d="M6.5 18.5h6.5"/><rect x="17.5" y="9" width="4" height="10" rx="1.2"/>',
    'power': '<path d="M12 3.5v8"/><path d="M7 6.5a7 7 0 1 0 10 0"/>',
    'mini': '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><rect x="12" y="12.5" width="6" height="4" rx="1" fill="currentColor"/>',
}

# Hedef penceresinde sunulan ikonlar (sıra = seçimde görünen sıra).
GOAL_ICONS = ('target', 'globe', 'code', 'briefcase', 'book', 'dumbbell', 'pen', 'music', 'brain', 'chart',
              'heart', 'star', 'run', 'leaf', 'mountain')
GOAL_ICON_NAMES = {'target': 'Hedef', 'globe': 'Dil', 'code': 'Kod', 'briefcase': 'İş', 'book': 'Kitap',
                   'dumbbell': 'Spor', 'pen': 'Yazı', 'music': 'Müzik', 'brain': 'Öğrenme', 'chart': 'Trading',
                   'heart': 'Sağlık', 'star': 'Özel', 'run': 'Koşu', 'leaf': 'Meditasyon', 'mountain': 'Macera'}
# Hedefin ikonu seçilmemişse adından tahmin edilir (kullanıcı istediği zaman değiştirebilir).
_GUESSES = (
    (('ingiliz', 'english', 'almanca', 'rusça', 'rusca', 'fransız', 'ispanyol', 'dil', 'language', 'arapça'), 'globe'),
    (('kod', 'code', 'yazılım', 'yazilim', 'program', 'python', 'web'), 'code'),
    (('biz', 'iş', 'is ', 'şirket', 'sirket', 'proje', 'satış', 'satis', 'müşteri'), 'briefcase'),
    (('kitap', 'okuma', 'oku', 'read'), 'book'),
    (('idman', 'spor', 'gym', 'fitness', 'antrenman'), 'dumbbell'),
    (('koş', 'kos', 'yürü', 'yuru', 'run'), 'run'),
    (('trad', 'borsa', 'kripto', 'yatırım', 'yatirim', 'finans'), 'chart'),
    (('yaz', 'blog', 'günlük', 'gunluk'), 'pen'),
    (('müzik', 'muzik', 'gitar', 'piyano', 'music'), 'music'),
    (('ders', 'çalış', 'calis', 'sınav', 'sinav', 'araştır', 'arastir', 'öğren', 'ogren', 'matematik', 'fizik'), 'brain'),
    (('meditasyon', 'nefes', 'yoga'), 'leaf'),
    (('sağlık', 'saglik', 'uyku', 'su iç'), 'heart'),
)


def guess_icon(name):
    text = ' ' + str(name or '').replace('İ', 'i').replace('I', 'ı').casefold().replace('i̇', 'i') + ' '
    for words, icon in _GUESSES:
        if any(word in text for word in words):
            return icon
    return 'target'


def goal_icon(challenge):
    """Hedefin kayıtlı ikonu; yoksa adından tahmin."""
    icon = (challenge.get('icon') if hasattr(challenge, 'get') else None) or ''
    return icon if icon in SHAPES else guess_icon(challenge.get('name') if hasattr(challenge, 'get') else '')


def _svg(name, color, stroke):
    body = SHAPES.get(name, SHAPES['target']).replace('currentColor', color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


@lru_cache(maxsize=512)
def pixmap(name, color='#EEF2F6', size=20, stroke=1.8, ratio=2.0):
    """İkonun keskin (yüksek çözünürlüklü ekranlara uygun) çizimi."""
    image = QPixmap(int(size * ratio), int(size * ratio))
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg(name, color, stroke).encode()))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * ratio, size * ratio))
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(name, color='#EEF2F6', size=20, stroke=1.8):
    return QIcon(pixmap(name, color, size, stroke))


def paint(painter, name, rect, color, stroke=1.8):
    """Bir ikonu doğrudan bir boyacının üstüne çizer (özel çizilen bileşenler için)."""
    QSvgRenderer(QByteArray(_svg(name, color, stroke).encode())).render(painter, QRectF(rect))
