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

from .theme import step_place
ACCENT = '#5FE0C2'
ROSE = '#FF9FB0'
INK = '#070B12'

# The ridge line of assets/mountains-v2.png (1672 x 941), traced from the far
# left peaks to the summit. The 30-step trail is drawn exactly on this skyline.
SCENE_WIDTH, SCENE_HEIGHT = 1672.0, 941.0
SKYLINE_BOTTOM = 449.0
ROUTE = [(150, 437), (181, 420), (198, 430), (213, 424), (235, 437), (250, 433), (272, 426), (285, 432),
         (295, 428), (315, 440), (335, 446), (360, 449), (385, 447), (410, 440), (432, 432), (450, 425),
         (470, 436), (487, 431), (503, 439), (520, 434), (535, 427), (570, 437), (600, 432), (622, 418),
         (632, 422), (650, 410), (670, 404), (706, 386), (720, 392), (740, 401), (760, 407), (772, 397),
         (785, 406), (800, 400), (809, 392), (825, 402), (840, 405), (860, 411), (877, 402), (892, 393),
         (905, 398), (917, 404), (935, 394), (955, 386), (970, 380), (985, 362), (1000, 350), (1020, 342),
         (1040, 331), (1060, 312), (1072, 305), (1087, 312), (1100, 320), (1122, 307), (1140, 315),
         (1160, 319), (1180, 311), (1192, 300), (1210, 280), (1219, 271), (1235, 280), (1260, 282),
         (1265, 277), (1280, 262), (1300, 250), (1315, 232), (1331, 223)]
_SEGMENTS = [math.dist(a, b) for a, b in zip(ROUTE, ROUTE[1:])]
_TOTAL = sum(_SEGMENTS)
_CUMULATIVE = [sum(_SEGMENTS[:i + 1]) for i in range(len(_SEGMENTS))]


def trail_point(fraction):
    """Point on the skyline at ``fraction`` (0 = start, 1 = summit) of its length."""
    distance = max(0.0, min(1.0, float(fraction))) * _TOTAL
    for index, (start, end) in enumerate(zip(ROUTE, ROUTE[1:])):
        length = _SEGMENTS[index]
        if distance <= length or index == len(_SEGMENTS) - 1:
            k = min(1.0, distance / length) if length else 0.0
            return (start[0] + (end[0] - start[0]) * k, start[1] + (end[1] - start[1]) * k)
        distance -= length
    return ROUTE[-1]


def trail_between(first, last):
    """Skyline polyline between two fractions, including every ridge corner."""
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
_SCENE = []


def scene_pixmap():
    """The mountain photograph, decoded once and shared by every banner."""
    if not _SCENE:
        _SCENE.append(QPixmap(str(Path(__file__).parents[1] / 'assets' / 'mountains-v2.png')))
    return _SCENE[0]


class HeroBanner(QWidget):
    """Mountain photograph; with ``trail`` it also shows the climber's position."""

    def __init__(self, parent=None, *, trail=False, radius=0):
        super().__init__(parent)
        self.scene = scene_pixmap()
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
        self.base_height = 430

    def height_for(self, width):
        """Banner height that keeps the whole ridge, summit flag included, in view."""
        return max(self.base_height, int(226.0 * max(float(width) / 1481.0, 0.5) + 134.0))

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
        """Scale and offset that place the photograph (and its skyline) in the widget."""
        width, height = float(self.width()), float(self.height())
        if self.scene.isNull() or width <= 0 or height <= 0:
            return None
        if self.trail:
            # Centre the trail (image x 150..1331) and keep both of its ends inside
            # the widget, while the photograph still covers the whole banner.
            low = max(width / 1481.0, height / SCENE_HEIGHT)
            high = max(low, (width - 120.0) / 1181.0)
            scale = min(max(0.8, low), high)
            offset_x = min(0.0, max(width - SCENE_WIDTH * scale, width / 2.0 - 740.5 * scale))
            offset_y = min(0.0, (height - 64.0) - SKYLINE_BOTTOM * scale)
            return scale, offset_x, offset_y
        scale = max(width / SCENE_WIDTH, height / SCENE_HEIGHT)
        return scale, (width - SCENE_WIDTH * scale) / 2.0, -(SCENE_HEIGHT * scale - height) * 0.24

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
            self.paint_trail(painter, *mapping)
        painter.end()

    def paint_backdrop(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        if self.radius:
            clip = QPainterPath()
            clip.addRoundedRect(rect.adjusted(.5, .5, -.5, -.5), self.radius, self.radius)
            painter.setClipPath(clip)
        painter.fillRect(rect, QColor('#0B1220'))
        mapping = self.mapping()
        if mapping:
            scale, offset_x, offset_y = mapping
            painter.drawPixmap(QRectF(offset_x, offset_y, SCENE_WIDTH * scale, SCENE_HEIGHT * scale),
                               self.scene, QRectF(self.scene.rect()))
        if self.trail:
            veil = QLinearGradient(0, 0, 0, rect.height())
            veil.setColorAt(0, QColor(7, 11, 18, 135))
            veil.setColorAt(.30, QColor(7, 11, 18, 20))
            veil.setColorAt(.55, QColor(7, 11, 18, 0))
            veil.setColorAt(.86, QColor(7, 11, 18, 150))
            veil.setColorAt(1, QColor(7, 11, 18, 255))
        else:
            veil = QLinearGradient(0, 0, rect.width(), 0)
            veil.setColorAt(0, QColor(7, 11, 18, 225))
            veil.setColorAt(.55, QColor(7, 11, 18, 150))
            veil.setColorAt(1, QColor(7, 11, 18, 70))
        painter.fillRect(rect, QBrush(veil))

    def paint_trail(self, painter, scale, offset_x, offset_y):
        def place(point):
            return QPointF(offset_x + point[0] * scale, offset_y + point[1] * scale)

        def line(first, last):
            return QPolygonF([place(point) for point in trail_between(first, last)])

        total, position = self.total, self.position
        here = position / total
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_round_pen(QColor(255, 255, 255, 115), 2))
        painter.drawPolyline(line(here, 1.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 185))
        for step in range(math.floor(position) + 1, total):
            if step not in CAMPS:
                painter.drawEllipse(place(trail_point(step / total)), 2.6, 2.6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if position > 0:
            painter.setPen(_round_pen(QColor(10, 18, 34, 140), 7))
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
        start = place(trail_point(0.0))
        if math.hypot(start.x() - spot_here.x(), start.y() - spot_here.y()) > 26:
            painter.setPen(QPen(QColor('#0A1222'), 2))
            painter.setBrush(self.accent)
            painter.drawEllipse(start, 5, 5)
        # Summit flag.
        summit = place(trail_point(1.0))
        painter.setPen(_round_pen('#FFFFFF', 2.6))
        painter.drawLine(summit, QPointF(summit.x(), summit.y() - 38))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#F2C063'))
        painter.drawPolygon(QPolygonF([QPointF(summit.x(), summit.y() - 38), QPointF(summit.x() + 28, summit.y() - 29),
                                       QPointF(summit.x(), summit.y() - 20)]))
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawEllipse(summit, 4.5, 4.5)
        font = _font(14, QFont.Weight.ExtraBold)
        label = f'Zirve · {total}. adım'
        width = QFontMetricsF(font).horizontalAdvance(label) + 8
        left = summit.x() + 36
        if left + width > self.width() - 8:
            left = summit.x() - 12 - width          # no room on the right: put it left of the pole
        painter.setPen(QColor('#FFFFFF'))
        painter.setFont(font)
        painter.drawText(QRectF(left, summit.y() - 44, width, 24), label, text_option)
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
                painter.setPen(QColor(255, 255, 255, 215))
                painter.setFont(font)
                painter.drawText(QRectF(base.x() - width / 2, base.y() - 30, width, 16), label, text_option)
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
        font = _font(14, QFont.Weight.ExtraBold)
        label = 'Zirvedesin' if position >= total else ('Başlangıçtasın' if position == 0 else f'Buradasın · {step_place(position)}')
        width = QFontMetricsF(font).horizontalAdvance(label) + 30
        left = max(8.0, min(spot.x() - width / 2, self.width() - width - 8))
        box = QRectF(left, spot.y() - 62, width, 32)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawRoundedRect(box, 16, 16)
        painter.drawPolygon(QPolygonF([QPointF(spot.x() - 7, spot.y() - 31), QPointF(spot.x() + 7, spot.y() - 31),
                                       QPointF(spot.x(), spot.y() - 22)]))
        painter.setPen(QColor(INK))
        painter.setFont(font)
        painter.drawText(box, label, text_option)
        if fell_note:
            font = _font(12, QFont.Weight.ExtraBold)
            width = QFontMetricsF(font).horizontalAdvance(fell_note) + 22
            left = max(8.0, min(spot.x() - width / 2, self.width() - width - 8))
            note = QRectF(left, spot.y() + 30, width, 24)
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
        thickness = max(5.0, size / 12.0)
        circle = QRectF(thickness / 2 + 1, thickness / 2 + 1, size - thickness - 2, size - thickness - 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_round_pen(QColor(255, 255, 255, 28), thickness))
        painter.drawEllipse(circle)
        if self._shown > 0:
            painter.setPen(_round_pen(self.color, thickness))
            painter.drawArc(circle, 90 * 16, -int(round(360 * 16 * self._shown)))
        centre = size / 2
        if self.done:
            painter.setPen(_round_pen(self.color, max(3.0, size / 26.0)))
            painter.drawPolyline(QPolygonF([QPointF(centre - size * .15, centre + size * .01),
                                            QPointF(centre - size * .04, centre + size * .12),
                                            QPointF(centre + size * .17, centre - size * .11)]))
        elif self.text:
            option = QTextOption(Qt.AlignmentFlag.AlignCenter)
            long_text = len(self.text) > 5
            painter.setPen(QColor('#FFFFFF'))
            painter.setFont(_font(size * (.15 if long_text else .21), QFont.Weight.Bold))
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
        centre = QPointF(self.width() / 2, 78)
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
