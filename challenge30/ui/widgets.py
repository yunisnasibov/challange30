"""Custom painted widgets of the 1.3 interface: mountain banner, rings, step chips."""
import math
import random
from pathlib import Path

from PySide6.QtCore import (Qt, QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, QSize, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient, QTextOption)
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from .theme import step_place, steps_text
ACCENT = '#5FE0C2'
ROSE = '#FF9FB0'
INK = '#070B12'

# Sayfa banner'ları: her sayfanın kendi fotoğrafı. Genel Bakış'taki tırmanış patikası
# assets/banner-genel.jpg (2576 x 360) üzerindeki sırttan zirveye çizilir.
SCENES = {
    'genel': ('banner-genel.jpg', 2576.0, 360.0),
    'hedefler': ('banner-hedefler.jpg', 2576.0, 356.0),
    'hesap': ('banner-hesap.jpg', 2576.0, 356.0),
    'gorevler': ('banner-gorevler.jpg', 2576.0, 363.0),
    'ayarlar': ('mountains-v2.png', 1672.0, 941.0),
}
SCENE_WIDTH, SCENE_HEIGHT = SCENES['genel'][1], SCENES['genel'][2]
ROUTE = [(1150, 322), (1210, 313), (1265, 300), (1320, 291), (1370, 284),
         (1420, 290), (1470, 300), (1520, 296), (1565, 281), (1610, 268), (1660, 257), (1715, 246), (1770, 232),
         (1815, 214), (1855, 197), (1895, 172), (1935, 143), (1975, 112), (2010, 82), (2035, 60), (2046, 49)]
SKYLINE_BOTTOM = max(y for _, y in ROUTE)
_SEGMENTS = [math.dist(a, b) for a, b in zip(ROUTE, ROUTE[1:])]
_TOTAL = sum(_SEGMENTS)
_CUMULATIVE = [sum(_SEGMENTS[:i + 1]) for i in range(len(_SEGMENTS))]


def trail_point(fraction):
    """Point on the ridge at ``fraction`` (0 = start, 1 = summit) of its length."""
    distance = max(0.0, min(1.0, float(fraction))) * _TOTAL
    for index, (start, end) in enumerate(zip(ROUTE, ROUTE[1:])):
        length = _SEGMENTS[index]
        if distance <= length or index == len(_SEGMENTS) - 1:
            k = min(1.0, distance / length) if length else 0.0
            return (start[0] + (end[0] - start[0]) * k, start[1] + (end[1] - start[1]) * k)
        distance -= length
    return ROUTE[-1]


def trail_between(first, last):
    """Ridge polyline between two fractions, including every corner."""
    first, last = max(0.0, min(1.0, float(first))), max(0.0, min(1.0, float(last)))
    if last < first:
        first, last = last, first
    inner = [point for point, reached in zip(ROUTE[1:], _CUMULATIVE)
             if first * _TOTAL < reached < last * _TOTAL]
    return [trail_point(first)] + inner + [trail_point(last)]


def _font(pixels, weight=QFont.Weight.Bold, family='Manrope'):
    font = QFont(family)
    font.setPixelSize(int(pixels))
    font.setWeight(weight)
    return font


def _round_pen(color, width):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


CAMPS = (5, 10, 15, 20, 25)
_SCENE = {}


def scene_pixmap(name='genel'):
    """A banner photograph, decoded once and shared by every banner that shows it."""
    if name not in _SCENE:
        _SCENE[name] = QPixmap(str(Path(__file__).parents[1] / 'assets' / SCENES[name][0]))
    return _SCENE[name]


class HeroBanner(QWidget):
    """Sayfa başlığının fotoğrafı; ``trail`` ile tırmanıcının dağdaki yerini de gösterir."""

    def __init__(self, parent=None, *, trail=False, radius=0, scene=None):
        super().__init__(parent)
        self.scene_name = 'genel' if trail else (scene or 'ayarlar')
        self.scene = scene_pixmap(self.scene_name)
        self.scene_size = SCENES[self.scene_name][1:]
        self._backdrop = None
        self._backdrop_key = None
        self._phase = 0.0
        self._pulse = QTimer(self)
        self._pulse.setInterval(60)
        self._pulse.timeout.connect(self._breathe)
        self.trail = bool(trail)
        self.radius = radius
        self.position = 0
        self.total = 30
        self.fell_from = None
        self.accent = QColor(ACCENT)
        self.base_height = 300

    def height_for(self, width):
        """Banner height: tall enough for the text block and the whole path, flag included."""
        return max(self.base_height, int(float(width) * 0.20))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.trail:
            wanted = self.height_for(self.width())
            if wanted != self.height():
                self.setFixedHeight(wanted)

    def showEvent(self, event):
        super().showEvent(event)
        if self.trail:
            self._pulse.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._pulse.stop()

    def _breathe(self):
        """Slow halo around the climber; only the marker area is repainted."""
        self._phase = (self._phase + 0.045) % 1.0
        mapping = self.mapping()
        if mapping:
            scale, offset_x, offset_y = mapping
            x, y = trail_point(self.position / self.total)
            self.update(QRect(int(offset_x + x * scale) - 34, int(offset_y + y * scale) - 34, 68, 68))

    def set_climb(self, position, total=30, fell_from=None):
        self.total = max(1, int(total))
        self.position = max(0.0, min(float(self.total), round(float(position), 3)))
        self.fell_from = round(float(fell_from), 3) if fell_from is not None else None
        self.update()

    def mapping(self):
        """Scale and offset that place the photograph (and, for the trail, its ridge) in the widget."""
        width, height = float(self.width()), float(self.height())
        scene_width, scene_height = self.scene_size
        if self.scene.isNull() or width <= 0 or height <= 0:
            return None
        if self.trail:
            # Fotoğraf banner'ı kaplar; patikanın iki ucu da görünür: zirve sağda, başlangıç solda.
            start_x, summit_x, summit_y = ROUTE[0][0], ROUTE[-1][0], ROUTE[-1][1]
            scale = max(width / scene_width, height / scene_height)
            fit = (width - 90.0) / float(summit_x - start_x)
            if fit < scale:
                # Çok dar banner: patika sığsın diye fotoğraf küçülür, alta yaslanır (üstte koyu gökyüzü kalır).
                scale = fit
                offset_y = height - scene_height * scale
            else:
                offset_y = min(0.0, max(height - scene_height * scale, 64.0 - summit_y * scale))
            offset_x = min(0.0, max(width - scene_width * scale, 40.0 - start_x * scale))
            return scale, offset_x, offset_y
        scale = max(width / scene_width, height / scene_height)
        focus_y = 0.24 if self.scene_name == 'ayarlar' else 0.55
        return scale, width - scene_width * scale, -(scene_height * scale - height) * focus_y

    def backdrop(self):
        """Photograph + veil for the current size, rendered once and reused on every repaint."""
        ratio = self.devicePixelRatioF()
        key = (self.width(), self.height(), self.radius, self.trail, ratio)
        if self._backdrop is None or self._backdrop_key != key:
            image = QPixmap(max(1, int(self.width() * ratio)), max(1, int(self.height() * ratio)))
            image.setDevicePixelRatio(ratio)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            self.paint_backdrop(painter)
            painter.end()
            self._backdrop, self._backdrop_key = image, key
        return self._backdrop

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.backdrop())
        mapping = self.mapping()
        if self.trail and mapping:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.radius:
                clip = QPainterPath()
                clip.addRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), self.radius, self.radius)
                painter.setClipPath(clip)
            self.paint_trail(painter, *mapping)
        painter.end()

    def paint_backdrop(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        if self.radius:
            clip.addRoundedRect(rect.adjusted(.5, .5, -.5, -.5), self.radius, self.radius)
            painter.setClipPath(clip)
        painter.fillRect(rect, QColor('#0B1220'))
        mapping = self.mapping()
        if mapping:
            scale, offset_x, offset_y = mapping
            scene_width, scene_height = self.scene_size
            painter.drawPixmap(QRectF(offset_x, offset_y, scene_width * scale, scene_height * scale),
                               self.scene, QRectF(self.scene.rect()))
            if offset_x + scene_width * scale < rect.width():          # dar pencerede sağda boşluk kalmasın
                painter.fillRect(QRectF(offset_x + scene_width * scale, 0, rect.width(), rect.height()), QColor('#0B1220'))
        # Soldan sağa koyu perde: yazılar fotoğrafın üstünde okunur kalır.
        veil = QLinearGradient(0, 0, rect.width(), 0)
        veil.setColorAt(0, QColor(7, 11, 18, 215))
        veil.setColorAt(.38, QColor(7, 11, 18, 120))
        veil.setColorAt(.62, QColor(7, 11, 18, 25))
        veil.setColorAt(1, QColor(7, 11, 18, 0))
        painter.fillRect(rect, QBrush(veil))
        if self.radius:
            painter.setClipping(False)
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(clip)

    def paint_trail(self, painter, scale, offset_x, offset_y):
        def place(point):
            return QPointF(offset_x + point[0] * scale, offset_y + point[1] * scale)

        def line(first, last):
            return QPolygonF([place(point) for point in trail_between(first, last)])

        total, position = self.total, self.position
        here = position / total
        # Kalan yol: beyaz noktalı çizgi; her adım küçük bir nokta.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        dotted = _round_pen(QColor(255, 255, 255, 215), 2.6)
        dotted.setDashPattern([0.1, 3.2])
        painter.setPen(dotted)
        painter.drawPolyline(line(here, 1.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 235))
        for step in range(math.floor(position) + 1, total):
            if step not in CAMPS:
                painter.drawEllipse(place(trail_point(step / total)), 2.8, 2.8)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if position > 0:
            glow = QColor(self.accent)
            glow.setAlpha(70)
            painter.setPen(_round_pen(glow, 10))
            painter.drawPolyline(line(0.0, here))
            painter.setPen(_round_pen(QColor(10, 18, 34, 150), 6.5))
            painter.drawPolyline(line(0.0, here))
            painter.setPen(_round_pen(self.accent, 4))
            painter.drawPolyline(line(0.0, here))
        text_option = QTextOption(Qt.AlignmentFlag.AlignCenter)
        spot_here = place(trail_point(here))
        fell_note = None
        if self.fell_from is not None and self.fell_from > position:
            lost = min(total, self.fell_from) / total
            spot = place(trail_point(lost))
            if math.hypot(spot.x() - spot_here.x(), spot.y() - spot_here.y()) < 70:
                # Dünkü yer bugünküne çok yakın (ör. ¼ adım): ayrı halka tırmanıcının altında kalıp
                # bozuk görünür. Onun yerine tırmanıcının altında tek bir not yazılır.
                fell_note = f'dün {step_place(self.fell_from)}daydın'
            else:
                pen = _round_pen(ROSE, 3.5)
                pen.setDashPattern([1.6, 2.2])
                painter.setPen(pen)
                painter.drawPolyline(line(here, lost))
                painter.setPen(QPen(QColor(ROSE), 2.6))
                painter.setBrush(QColor('#0A1222'))
                painter.drawEllipse(spot, 6.5, 6.5)
                font = _font(12, QFont.Weight.ExtraBold)
                label = 'dün buradaydın'
                width = QFontMetricsF(font).horizontalAdvance(label) + 22
                box = QRectF(spot.x() - width / 2, spot.y() + 14, width, 24)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(10, 18, 34, 225))
                painter.drawRoundedRect(box, 12, 12)
                painter.setPen(QColor(ROSE))
                painter.setFont(font)
                painter.drawText(box, label, text_option)
        # Start of the trail (hidden under the climber while still at the start).
        start = place(trail_point(0.0))
        if math.hypot(start.x() - spot_here.x(), start.y() - spot_here.y()) > 26:
            painter.setPen(QPen(QColor('#0A1222'), 2))
            painter.setBrush(self.accent)
            painter.drawEllipse(start, 5, 5)
        # Summit flag.
        summit = place(trail_point(1.0))
        pole = max(18.0, min(30.0, summit.y() - 6))
        painter.setPen(_round_pen('#FFFFFF', 2.6))
        painter.drawLine(summit, QPointF(summit.x(), summit.y() - pole))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawPolygon(QPolygonF([QPointF(summit.x(), summit.y() - pole), QPointF(summit.x() + 22, summit.y() - pole + 6.5),
                                       QPointF(summit.x(), summit.y() - pole + 13)]))
        painter.drawEllipse(summit, 4.5, 4.5)
        font = _font(13, QFont.Weight.ExtraBold)
        label = f'Zirve · {total}. adım'
        width = QFontMetricsF(font).horizontalAdvance(label) + 22
        left = summit.x() + 30
        if left + width > self.width() - 8:
            left = summit.x() - 12 - width          # no room on the right: put it left of the pole
        tag = QRectF(left, max(6.0, summit.y() - pole - 2), width, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 18, 34, 190))
        painter.drawRoundedRect(tag, 12, 12)
        painter.setPen(QColor('#FFFFFF'))
        painter.setFont(font)
        painter.drawText(tag, label, text_option)
        # Camps: a small tent every five steps; reached ones take the accent colour.
        upcoming = next((step for step in CAMPS if step > position and step < total), None)
        for number, step in enumerate(CAMPS, 1):
            if step >= total:
                continue
            base = place(trail_point(step / total))
            reached = step <= position
            painter.setPen(QPen(QColor('#0A1222'), 1.4))
            painter.setBrush(self.accent if reached else QColor('#FFFFFF'))
            painter.drawPolygon(QPolygonF([QPointF(base.x() - 7.5, base.y() + 1), QPointF(base.x(), base.y() - 11),
                                           QPointF(base.x() + 7.5, base.y() + 1)]))
            if step == upcoming:
                font = _font(11, QFont.Weight.ExtraBold)
                label = f'{number}. kamp'
                width = QFontMetricsF(font).horizontalAdvance(label) + 8
                painter.setPen(QColor(255, 255, 255, 225))
                painter.setFont(font)
                painter.drawText(QRectF(base.x() - width / 2, base.y() + 6, width, 16), label, text_option)
        # The climber, with a slowly breathing halo.
        spot = place(trail_point(here))
        painter.setPen(Qt.PenStyle.NoPen)
        swell = 0.5 - 0.5 * math.cos(self._phase * 2 * math.pi)
        glow = QColor(self.accent)
        glow.setAlpha(int(95 - 45 * swell))
        painter.setBrush(glow)
        painter.drawEllipse(spot, 16 + 9 * swell, 16 + 9 * swell)
        painter.setPen(QPen(self.accent, 3.5))
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawEllipse(spot, 9, 9)
        font = _font(15, QFont.Weight.ExtraBold)
        if position >= total:
            label = 'Zirvedesin'
        elif position == 0:
            label = 'Başlangıçtasın'
        else:
            label = f'{steps_text(position)} / {total} adım'
        width = QFontMetricsF(font).horizontalAdvance(label) + 32
        left = max(8.0, min(spot.x() - width / 2, self.width() - width - 8))
        box = QRectF(left, spot.y() - 64, width, 34)
        guard = self.text_guard() if callable(getattr(self, 'text_guard', None)) else None
        below = False
        if guard is not None and guard.adjusted(-6, -6, 6, 10).intersects(box):
            # Yazının üstüne binmesin: önce altına, sığmazsa sağına konur.
            under = QRectF(left, spot.y() + 30, width, 34)
            if under.bottom() <= self.height() - 6 and not guard.intersects(under):
                box, below = under, True
            else:
                box = QRectF(min(spot.x() + 26, self.width() - width - 8), spot.y() - 17, width, 34)
                below = None
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
        painter.setBrush(QColor(10, 16, 28, 215))
        painter.drawRoundedRect(box, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        if below is None:
            pass
        elif below:
            painter.drawPolygon(QPolygonF([QPointF(spot.x() - 7, spot.y() + 30.5), QPointF(spot.x() + 7, spot.y() + 30.5),
                                           QPointF(spot.x(), spot.y() + 22)]))
        else:
            painter.drawPolygon(QPolygonF([QPointF(spot.x() - 7, spot.y() - 30.5), QPointF(spot.x() + 7, spot.y() - 30.5),
                                           QPointF(spot.x(), spot.y() - 22)]))
        painter.setPen(QColor('#FFFFFF'))
        painter.setFont(font)
        painter.drawText(box, label, text_option)
        if fell_note:
            font = _font(12, QFont.Weight.ExtraBold)
            width = QFontMetricsF(font).horizontalAdvance(fell_note) + 22
            left = max(8.0, min(spot.x() - width / 2, self.width() - width - 8))
            note = QRectF(left, spot.y() + (70 if below else 22), width, 24)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(10, 18, 34, 225))
            painter.drawRoundedRect(note, 12, 12)
            painter.setPen(QColor(ROSE))
            painter.setFont(font)
            painter.drawText(note, fell_note, text_option)


class Ring(QWidget):
    """Circular progress with a short text (or a check mark) in the middle."""

    def __init__(self, size=124, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.color = QColor(ACCENT)
        self.fraction = 0.0
        self._shown = 0.0
        self.text = ''
        self.caption = ''
        self.done = False
        self._glide = QVariantAnimation(self)
        self._glide.setDuration(420)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._follow)

    def _follow(self, value):
        self._shown = float(value)
        self.update()

    def set_state(self, fraction, text='', caption='', done=False, color=None):
        target = max(0.0, min(1.0, float(fraction)))
        self.text, self.caption, self.done = str(text), str(caption), bool(done)
        if color is not None:
            self.color = QColor(color)
        if target != self.fraction:
            self.fraction = target
            self._glide.stop()
            if self.isVisible():
                # The arc glides to its new length instead of jumping.
                self._glide.setStartValue(float(self._shown))
                self._glide.setEndValue(target)
                self._glide.start()
            else:
                self._shown = target
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = float(min(self.width(), self.height()))
        thickness = max(5.0, size / 10.5)
        pad = thickness / 2 + size * .045            # parıltıya yer
        circle = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_round_pen(QColor(255, 255, 255, 30), thickness))
        painter.drawEllipse(circle)
        if self._shown > 0:
            span = -int(round(360 * 16 * self._shown))
            for width, alpha in ((thickness * 2.1, 26), (thickness * 1.55, 46)):     # yumuşak parıltı
                halo = QColor(self.color)
                halo.setAlpha(alpha)
                painter.setPen(_round_pen(halo, width))
                painter.drawArc(circle, 90 * 16, span)
            painter.setPen(_round_pen(self.color, thickness))
            painter.drawArc(circle, 90 * 16, span)
        centre = size / 2
        if self.done and not self.text:
            painter.setPen(_round_pen(self.color, max(3.0, size / 26.0)))
            painter.drawPolyline(QPolygonF([QPointF(centre - size * .15, centre + size * .01),
                                            QPointF(centre - size * .04, centre + size * .12),
                                            QPointF(centre + size * .17, centre - size * .11)]))
        elif self.text:
            option = QTextOption(Qt.AlignmentFlag.AlignCenter)
            long_text = len(self.text) > 5
            painter.setPen(QColor('#FFFFFF'))
            painter.setFont(_font(size * (.14 if long_text else .225), QFont.Weight.ExtraBold))
            painter.drawText(QRectF(0, centre - size * (.19 if self.caption else .13), size, size * .26), self.text, option)
            if self.caption:
                painter.setPen(self.color)
                painter.setFont(_font(max(9.0, size * .082), QFont.Weight.ExtraBold))
                painter.drawText(QRectF(0, centre + size * .07, size, size * .16), self.caption, option)
        painter.end()


class StepChip(QWidget):
    """One day's result: up, filled (made up later), stay, down, rest or still open."""

    def __init__(self, kind, size=40, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = float(min(self.width(), self.height()))
        centre = size / 2
        circle = QRectF(1.5, 1.5, size - 3, size - 3)
        fill = {'up': ACCENT, 'bonus': ACCENT, 'filled': '#7AA8FF', 'down': ROSE, 'stay': '#2A3644',
                'empty': '#2B1F29', 'partial': '#1F4A42'}.get(self.kind)
        if fill:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawEllipse(circle)
        elif self.kind == 'open':
            pen = QPen(QColor('#EEF2F6'), 2)
            pen.setDashPattern([2.0, 2.4])
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(circle)
        else:
            painter.setPen(QPen(QColor('#2A3644'), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(circle)
        stroke = max(2.0, size / 13.0)
        reach = size * .2
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.kind in ('up', 'bonus', 'filled', 'down', 'partial'):
            sign = 1 if self.kind == 'down' else -1
            ink = {'down': '#3A0D18', 'filled': '#0B1B3A', 'partial': ACCENT}.get(self.kind, '#06231D')
            painter.setPen(_round_pen(ink, stroke))
            tips = [0.0] if self.kind != 'bonus' else [-reach * .45, reach * .55]
            if self.kind != 'bonus':
                painter.drawLine(QPointF(centre, centre - sign * reach), QPointF(centre, centre + sign * reach))
            for shift in tips:
                tip = centre + sign * reach + (shift if self.kind == 'bonus' else 0.0)
                painter.drawPolyline(QPolygonF([QPointF(centre - reach, tip - sign * reach), QPointF(centre, tip),
                                                QPointF(centre + reach, tip - sign * reach)]))
        elif self.kind == 'stay':
            painter.setPen(_round_pen('#C9D3E3', stroke))
            painter.drawLine(QPointF(centre - reach, centre), QPointF(centre + reach, centre))
        elif self.kind == 'empty':
            painter.setPen(_round_pen('#C77F8E', stroke))
            arm = reach * .62
            painter.drawLine(QPointF(centre - arm, centre - arm), QPointF(centre + arm, centre + arm))
            painter.drawLine(QPointF(centre - arm, centre + arm), QPointF(centre + arm, centre - arm))
        elif self.kind == 'rest':
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor('#6B7889'))
            painter.drawEllipse(QPointF(centre, centre), 2.5, 2.5)
        painter.end()


class Toggle(QCheckBox):
    """A check box painted as a switch; its text is kept for accessibility only."""

    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(46, 26)

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        radius = track.height() / 2
        on = self.isChecked()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT if on else '#2A3644'))
        if not self.isEnabled():
            painter.setOpacity(.45)
        painter.drawRoundedRect(track, radius, radius)
        knob = track.height() - 6
        x = track.right() - knob - 3 if on else track.left() + 3
        painter.setBrush(QColor('#06231D' if on else '#C3CCD8'))
        painter.drawEllipse(QRectF(x, track.top() + 3, knob, knob))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor('#EEF2F6'), 1))
            painter.drawRoundedRect(track, radius, radius)
        painter.end()


class Bar(QWidget):
    """A thin rounded progress bar in the colour of its goal."""

    def __init__(self, fraction=0.0, color=ACCENT, height=8, parent=None, mark=None):
        super().__init__(parent)
        self.fraction = max(0.0, min(1.0, float(fraction)))
        # ``mark``: a thin tick where the bar should have reached by now (0..1), or None.
        self.mark = None if mark is None else max(0.0, min(1.0, float(mark)))
        self.color = QColor(color)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, fraction, color=None):
        self.fraction = max(0.0, min(1.0, float(fraction)))
        if color is not None:
            self.color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = self.height() / 2
        painter.setBrush(QColor('#1A2330'))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        if self.fraction > 0:
            width = max(float(self.height()), self.width() * self.fraction)
            painter.setBrush(self.color)
            painter.drawRoundedRect(QRectF(0, 0, width, self.height()), radius, radius)
        if self.mark is not None and 0 < self.mark < 1:
            x = min(self.width() - 2.0, max(0.0, self.width() * self.mark - 1.0))
            painter.setBrush(QColor('#EEF2F6'))
            painter.drawRect(QRectF(x, 0, 2, self.height()))
        painter.end()


class ColumnBars(QWidget):
    """Upright bars with a value above and a name below (weekdays, daily completion)."""

    def __init__(self, height=190, parent=None):
        super().__init__(parent)
        self.items = []
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_items(self, items):
        """items: dicts with name, value (text), fraction (0-1) and optional strong / color."""
        self.items = [dict(item) for item in items]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        count = len(self.items)
        if not count:
            painter.end()
            return
        slot = self.width() / count
        bar_width = max(6.0, min(64.0, slot * .5))
        top, bottom = 24.0, self.height() - 26.0
        room = max(1.0, bottom - top)
        dense = slot < 34
        centred = QTextOption(Qt.AlignmentFlag.AlignCenter)
        centred.setWrapMode(QTextOption.WrapMode.NoWrap)
        for index, item in enumerate(self.items):
            centre = slot * index + slot / 2
            fraction = max(0.0, min(1.0, float(item.get('fraction') or 0.0)))
            height = max(3.0, room * fraction)
            strong = bool(item.get('strong'))
            color = QColor(item.get('color') or ('#EEF2F6' if strong else '#2E3A4D'))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color if fraction > 0 else QColor('#1A2330'))
            painter.drawRoundedRect(QRectF(centre - bar_width / 2, bottom - height, bar_width, height), 5, 5)
            painter.setPen(QColor('#EEF2F6' if strong else '#9AA8B8'))
            painter.setFont(_font(11, QFont.Weight.ExtraBold if strong else QFont.Weight.DemiBold))
            if not dense or strong or index % 2 == 0:
                painter.drawText(QRectF(centre - slot / 2, bottom + 6, slot, 18), str(item.get('name', '')), centred)
            value = str(item.get('value', ''))
            if value and (not dense or strong):
                painter.setFont(_font(11, QFont.Weight.Bold))
                painter.setPen(QColor('#EEF2F6' if strong else '#B7C2CF'))
                painter.drawText(QRectF(centre - slot, bottom - height - 20, slot * 2, 16), value, centred)
        painter.end()


class MiniTimer(QWidget):
    """Small always-on-top timer shown while the main window sits in the tray."""

    toggle_requested = Signal()
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName('mini')
        self.setWindowTitle('Challenge 30')
        self.setStyleSheet('QWidget#mini { background: #0A0F18; border: 1px solid #263244; border-radius: 16px; }')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        self.ring = Ring(60)
        row.addWidget(self.ring)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.name = QLabel('')
        self.name.setStyleSheet('font-size: 12px; font-weight: 800;')
        self.clock = QLabel('00:00:00')
        self.clock.setStyleSheet('font-size: 24px; font-weight: 700;')
        self.remaining = QLabel('')
        self.remaining.setStyleSheet('font-size: 11px; color: #9AA8B8;')
        for item in (self.name, self.clock, self.remaining):
            texts.addWidget(item)
        row.addLayout(texts, 1)
        self.toggle = QPushButton('Duraklat')
        self.toggle.setObjectName('primary')
        self.toggle.clicked.connect(lambda *_: self.toggle_requested.emit())
        row.addWidget(self.toggle)
        self.open = QPushButton('Aç')
        self.open.setToolTip('Ana pencereyi aç')
        self.open.clicked.connect(lambda *_: self.open_requested.emit())
        row.addWidget(self.open)
        self._drag = None
        self._placed = False

    def show_state(self, name, color, clock, remaining, fraction, running):
        self.name.setText(name)
        self.name.setStyleSheet(f'font-size: 12px; font-weight: 800; color: {color};')
        self.clock.setText(clock)
        self.remaining.setText(remaining)
        self.ring.set_state(fraction, f'%{int(fraction * 100)}', color=color)
        self.toggle.setText('Duraklat' if running else 'Devam Et')

    def place(self):
        """Bottom-right corner of the primary screen, once."""
        if self._placed:
            return
        screen = self.screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.adjustSize()
        self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 24)
        self._placed = True

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event):
        self._drag = None


class GlowCard(QFrame):
    """A goal card with a soft light in the goal's colour behind its ring."""

    def __init__(self, color=ACCENT, parent=None):
        super().__init__(parent)
        self.glow = QColor(color)
        self.strength = 0.14

    def set_glow(self, color=None, strength=None):
        if color is not None:
            self.glow = QColor(color)
        if strength is not None:
            self.strength = max(0.0, min(1.0, float(strength)))
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.strength <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 17, 17)
        painter.setClipPath(clip)
        centre = QPointF(self.width() / 2, getattr(self, 'glow_y', 78))
        light = QRadialGradient(centre, max(150.0, self.width() * .62))
        inner, outer = QColor(self.glow), QColor(self.glow)
        inner.setAlphaF(self.strength)
        outer.setAlpha(0)
        light.setColorAt(0, inner)
        light.setColorAt(1, outer)
        painter.fillRect(self.rect(), QBrush(light))
        painter.end()


class Badge(QWidget):
    """Round achievement mark: bright when earned, a quiet outline with progress when not."""

    COLORS = {'step': '#5FE0C2', 'flame': '#FF9F6B', 'clock': '#7AA8FF', 'tent': '#F2C063', 'peak': '#B79CFF',
              'flag': '#F2C063', 'refill': '#7AA8FF', 'calendar': '#5FE0C2'}

    def __init__(self, kind, earned=False, fraction=0.0, size=58, parent=None):
        super().__init__(parent)
        self.kind, self.earned, self.fraction = kind, bool(earned), max(0.0, min(1.0, float(fraction)))
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = float(min(self.width(), self.height()))
        centre = QPointF(size / 2, size / 2)
        circle = QRectF(3, 3, size - 6, size - 6)
        color = QColor(self.COLORS.get(self.kind, ACCENT))
        if self.earned:
            fill = QRadialGradient(QPointF(size * .38, size * .32), size * .75)
            fill.setColorAt(0, color.lighter(125))
            fill.setColorAt(1, color.darker(135))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawEllipse(circle)
            ink = QColor('#07121A')
        else:
            painter.setPen(QPen(QColor('#263244'), 3))
            painter.setBrush(QColor('#0F1622'))
            painter.drawEllipse(circle)
            if self.fraction > 0:
                faded = QColor(color)
                faded.setAlpha(170)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_round_pen(faded, 3))
                painter.drawArc(circle, 90 * 16, -int(round(360 * 16 * self.fraction)))
            ink = QColor('#5E6C7F')
        unit = size / 58.0
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_round_pen(ink, 3 * unit))

        def at(x, y):
            return QPointF(centre.x() + x * unit, centre.y() + y * unit)

        if self.kind == 'step':
            painter.drawLine(at(0, 9), at(0, -9))
            painter.drawPolyline(QPolygonF([at(-8, -1), at(0, -9), at(8, -1)]))
        elif self.kind == 'flame':
            flame = QPainterPath()
            flame.moveTo(at(0, -12))
            flame.cubicTo(at(9, -3), at(10, 4), at(6, 9))
            flame.cubicTo(at(3, 12), at(-3, 12), at(-6, 9))
            flame.cubicTo(at(-10, 4), at(-7, -2), at(-3, -4))
            flame.cubicTo(at(-2, -7), at(-1, -10), at(0, -12))
            painter.setBrush(ink)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(flame)
        elif self.kind == 'clock':
            painter.drawEllipse(centre, 10 * unit, 10 * unit)
            painter.drawPolyline(QPolygonF([at(0, -6), at(0, 0), at(5, 3)]))
        elif self.kind == 'refill':
            # A day put right afterwards: an arrow curling back to fill the gap.
            painter.drawArc(QRectF(at(-10, -10), at(10, 10)), 40 * 16, 250 * 16)
            painter.drawPolyline(QPolygonF([at(2, -12), at(8, -7), at(1, -4)]))
        elif self.kind == 'calendar':
            painter.drawRoundedRect(QRectF(at(-10, -8), at(10, 10)), 3 * unit, 3 * unit)
            painter.drawLine(at(-10, -2), at(10, -2))
            painter.drawLine(at(-5, -11), at(-5, -6))
            painter.drawLine(at(5, -11), at(5, -6))
            painter.drawPolyline(QPolygonF([at(-4, 4), at(-1, 7), at(5, 1)]))
        elif self.kind == 'tent':
            painter.drawPolyline(QPolygonF([at(-11, 9), at(0, -10), at(11, 9), at(-11, 9)]))
            painter.drawLine(at(0, -10), at(0, 9))
        elif self.kind == 'peak':
            painter.drawPolyline(QPolygonF([at(-12, 9), at(-4, -6), at(1, 2), at(5, -3), at(12, 9)]))
        else:
            painter.drawLine(at(-6, 11), at(-6, -11))
            painter.setBrush(ink)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygonF([at(-6, -11), at(10, -5), at(-6, 1)]))
        painter.end()


class Confetti(QWidget):
    """Short burst of coloured paper over the window; never takes mouse input."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.pieces = []
        self._random = random.Random()
        self._clock = QTimer(self)
        self._clock.setInterval(16)
        self._clock.timeout.connect(self._advance)
        self.hide()

    def burst(self, colors, amount=90):
        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        width, height = max(200, self.width()), max(200, self.height())
        palette = [QColor(color) for color in colors] or [QColor(ACCENT)]
        chance = self._random
        for _ in range(int(amount)):
            self.pieces.append({
                'x': chance.uniform(width * .08, width * .92), 'y': chance.uniform(-height * .25, -8),
                'vx': chance.uniform(-1.6, 1.6), 'vy': chance.uniform(2.4, 6.4),
                'w': chance.uniform(6, 11), 'h': chance.uniform(9, 16), 'angle': chance.uniform(0, 360),
                'spin': chance.uniform(-11, 11), 'color': chance.choice(palette), 'life': chance.randint(95, 150)})
        self.raise_()
        self.show()
        self._clock.start()

    def _advance(self):
        floor = self.height() + 30
        alive = []
        for piece in self.pieces:
            piece['x'] += piece['vx']
            piece['y'] += piece['vy']
            piece['vy'] = min(9.5, piece['vy'] + 0.07)
            piece['angle'] += piece['spin']
            piece['life'] -= 1
            if piece['life'] > 0 and piece['y'] < floor:
                alive.append(piece)
        self.pieces = alive
        if not alive:
            self._clock.stop()
            self.hide()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for piece in self.pieces:
            color = QColor(piece['color'])
            color.setAlpha(max(0, min(255, piece['life'] * 9)))
            painter.save()
            painter.translate(piece['x'], piece['y'])
            painter.rotate(piece['angle'])
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(-piece['w'] / 2, -piece['h'] / 2, piece['w'], piece['h']), 2, 2)
            painter.restore()
        painter.end()


class Toast(QLabel):
    """A short message that slides away by itself; shown over the top of the window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('toast')
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._clock = QTimer(self)
        self._clock.setSingleShot(True)
        self._clock.timeout.connect(self.hide)
        self.hide()

    def announce(self, text, milliseconds=3200):
        self.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            self.move(max(8, (parent.width() - self.width()) // 2), 78)
        self.raise_()
        self.show()
        self._clock.start(int(milliseconds))


class SmoothScrollArea(QScrollArea):
    """Page scrolling with a longer, gliding wheel step instead of short jumps."""

    STEP = 132

    def __init__(self, parent=None):
        super().__init__(parent)
        self._target = None
        self._glide = QPropertyAnimation(self.verticalScrollBar(), b'value', self)
        self._glide.setDuration(170)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        bar = self.verticalScrollBar()
        if not delta or bar.maximum() <= bar.minimum():
            super().wheelEvent(event)
            return
        running = self._glide.state() == QPropertyAnimation.State.Running
        base = self._target if running and self._target is not None else bar.value()
        self._target = max(bar.minimum(), min(bar.maximum(), int(round(base - delta / 120.0 * self.STEP))))
        self._glide.stop()
        self._glide.setStartValue(bar.value())
        self._glide.setEndValue(self._target)
        self._glide.start()
        event.accept()


class WeekDots(QWidget):
    """Haftanın yedi günü: yapılan gün dolu ve işaretli, bugün halkalı, diğerleri boş halka."""

    NAMES = ('Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz')

    def __init__(self, color=ACCENT, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.done = set()
        self.today = 0
        self.setMinimumSize(230, 62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, done_indexes, today_index, color=None):
        self.done = set(int(i) for i in done_indexes)
        self.today = int(today_index)
        if color is not None:
            self.color = QColor(color)
        self.setToolTip('Bu hafta yapılan günler: ' + (', '.join(self.NAMES[i] for i in sorted(self.done)) or 'henüz yok'))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        step = self.width() / 7.0
        radius = min(15.0, step * .32)
        option = QTextOption(Qt.AlignmentFlag.AlignCenter)
        for index, name in enumerate(self.NAMES):
            centre = QPointF(step * index + step / 2, radius + 3)
            if index in self.done:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self.color)
                painter.drawEllipse(centre, radius, radius)
                painter.setPen(_round_pen('#06231D', 2.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolyline(QPolygonF([QPointF(centre.x() - radius * .42, centre.y() + radius * .02),
                                                QPointF(centre.x() - radius * .1, centre.y() + radius * .34),
                                                QPointF(centre.x() + radius * .45, centre.y() - radius * .3)]))
            else:
                today = index == self.today
                painter.setPen(QPen(QColor(ACCENT) if today else QColor('#5B6778'), 2.4 if today else 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(centre, radius - 1, radius - 1)
            painter.setPen(QColor(ACCENT) if index == self.today else QColor('#B7C2CF'))
            painter.setFont(_font(13, QFont.Weight.ExtraBold if index == self.today else QFont.Weight.DemiBold))
            painter.drawText(QRectF(step * index, radius * 2 + 10, step, 20), name, option)
        painter.end()


class DayCell(QPushButton):
    """Hedefler şeridinde bir gün: tam (dolu), kısmi (dolduğu kadar), telafi, boş, dinlenme (çizgi), gelecek."""

    def __init__(self, status, color, fraction=0.0, today=False, filled_color=None, parent=None):
        super().__init__('', parent)
        self.status, self.color, self.fraction, self.today = status, QColor(color), max(0.0, min(1.0, fraction)), today
        self.filled_color = QColor(filled_color) if filled_color else QColor(color)
        self.setMinimumSize(6, 28)
        self.setMaximumHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = min(6.0, rect.width() / 3)
        hover = self.underMouse()
        if self.status == 'Dinlenme':
            painter.setPen(_round_pen('#5B6778', 2))
            middle = rect.center().y()
            painter.drawLine(QPointF(rect.center().x() - min(5, rect.width() / 3), middle),
                             QPointF(rect.center().x() + min(5, rect.width() / 3), middle))
        else:
            base = {'Gelecek': '#172131', 'Bugün': '#172131', 'Kaçırıldı': '#3A4658'}.get(self.status, '#1E2A3B')
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(base))
            painter.drawRoundedRect(rect, radius, radius)
            share = {'Tamamlandı': 1.0, 'Telafi': 1.0}.get(self.status, self.fraction if self.status == 'Kısmi' else 0.0)
            if share > 0:
                fill = QColor(self.filled_color if self.status == 'Telafi' else self.color)
                if self.status == 'Kısmi':
                    fill.setAlpha(235)
                clip = QPainterPath()
                clip.addRoundedRect(rect, radius, radius)
                painter.setClipPath(clip)
                height = rect.height() * max(0.22, share)
                painter.setBrush(fill)
                painter.drawRect(QRectF(rect.left(), rect.bottom() - height, rect.width(), height))
                painter.setClipping(False)
            if self.status == 'Telafi':
                painter.setPen(QPen(self.color, 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(.7, .7, -.7, -.7), radius, radius)
        if self.today or hover:
            painter.setPen(QPen(QColor('#EEF2F6'), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
        painter.end()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()


class MonthCalendar(QWidget):
    """Görevler takvimi: ay ızgarası; görevi olan günler noktalı, bugün yeşil, seçili gün halkalı."""

    day_clicked = Signal(object)
    NAMES = ('Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz')

    def __init__(self, parent=None):
        super().__init__(parent)
        from datetime import date as _date
        self.month = _date.today().replace(day=1)
        self.today = _date.today()
        self.selected = None
        self.marks = {}
        self.setMinimumSize(300, 270)
        self.setMouseTracking(True)
        self._hover = None

    def set_state(self, month, today, marks, selected=None):
        self.month, self.today, self.marks, self.selected = month.replace(day=1), today, dict(marks), selected
        self.update()

    def _cells(self):
        from datetime import timedelta as _td
        first = self.month - _td(days=self.month.weekday())
        top = 34.0
        width = self.width() / 7.0
        height = (self.height() - top) / 6.0
        for index in range(42):
            day = first + _td(days=index)
            row, column = divmod(index, 7)
            yield day, QRectF(column * width, top + row * height, width, height)

    def mousePressEvent(self, event):
        for day, rect in self._cells():
            if rect.contains(event.position()):
                self.day_clicked.emit(day)
                return

    def mouseMoveEvent(self, event):
        hover = next((day for day, rect in self._cells() if rect.contains(event.position())), None)
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        self._hover = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        option = QTextOption(Qt.AlignmentFlag.AlignCenter)
        width = self.width() / 7.0
        painter.setFont(_font(14, QFont.Weight.Bold))
        painter.setPen(QColor('#C3CCD8'))
        for column, name in enumerate(self.NAMES):
            painter.drawText(QRectF(column * width, 0, width, 26), name, option)
        for day, rect in self._cells():
            inside = day.month == self.month.month
            centre = rect.center()
            radius = min(rect.width(), rect.height()) * .40
            if day == self.today:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(ACCENT))
                painter.drawEllipse(centre, radius, radius)
            elif day == self.selected or day == self._hover:
                painter.setPen(QPen(QColor(ACCENT) if day == self.selected else QColor(255, 255, 255, 70), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(centre, radius, radius)
            painter.setPen(QColor('#06231D') if day == self.today else (QColor('#EEF2F6') if inside else QColor('#5B6778')))
            painter.setFont(_font(16, QFont.Weight.ExtraBold if day == self.today else QFont.Weight.DemiBold))
            painter.drawText(rect.adjusted(0, -3, 0, -3), str(day.day), option)
            colors = self.marks.get(day)
            if colors:
                shown = colors[:3]
                spread = 7.0
                start = centre.x() - spread * (len(shown) - 1) / 2
                for offset, color in enumerate(shown):
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor('#06231D') if day == self.today else QColor(color))
                    painter.drawEllipse(QPointF(start + offset * spread, centre.y() + radius * .62), 2.4, 2.4)
        painter.end()
