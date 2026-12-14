from pathlib import Path
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QLinearGradient, QFont,QPixmap,QIcon,QPen
from PySide6.QtWidgets import QWidget, QLabel, QFrame, QVBoxLayout, QPushButton,QDoubleSpinBox,QLineEdit

COLORS = ["#66dfc4", "#78a9ff", "#b49bfa", "#efbf79", "#ec91a4"]
_CHEVRON = (Path(__file__).resolve().parents[1] / "assets" / "chevron-down.png").as_posix()
STYLE = """
QWidget { color: #EEF2F6; font-family: 'Manrope'; font-size: 13px; }
QMainWindow, QDialog { background: #070C16; }
QLabel { background: transparent; }
QFrame#panel { background: #0D1522; border: 1px solid #1C2738; border-radius: 16px; }
QFrame#glass { background: rgba(8, 12, 21, 225); border: 1px solid rgba(255, 255, 255, 30); border-radius: 18px; }
QFrame#glassActive { background: rgba(8, 12, 21, 235); border: 2px solid #5FE0C2; border-radius: 18px; }
QFrame#tile { background: #111B2A; border: none; border-radius: 14px; }
QFrame#topbar { background: #070C16; border: none; border-bottom: 1px solid #172131; }
QFrame#sidebar { background: #070B12; border: none; }
QFrame#scenic { border: none; background: transparent; }
QLabel#eyebrow { color: #D5DDEA; font-size: 11px; font-weight: 800; letter-spacing: 2px; }
QLabel#badge { color: #F2C063; background: rgba(242, 192, 99, 40); border: none; border-radius: 15px; padding: 7px 14px; font-weight: 800; }
QLabel#muted { color: #9AA8B8; }
QLabel#soft { color: #D5DDEA; font-size: 15px; }
QLabel#title { font-size: 30px; font-weight: 800; }
QLabel#hero { font-size: 36px; font-weight: 800; }
QLabel#subtitle { font-size: 17px; font-weight: 800; }
QLabel#goalname { font-size: 17px; font-weight: 800; }
QLabel#metric { font-size: 24px; font-weight: 700; }
QLabel#clock { font-size: 30px; font-weight: 700; }
QPushButton { background: #121A26; border: 1px solid #2A3644; border-radius: 10px; padding: 8px 14px; font-weight: 600; }
QPushButton:hover { background: #1A2535; border-color: #5FE0C2; }
QPushButton:pressed { background: #0D131C; }
QPushButton:disabled { color: #5E6C7F; background: #0D131C; border-color: #1A2330; }
QPushButton#primary { background: #5FE0C2; color: #06231D; font-weight: 800; border: none; }
QPushButton#primary:hover { background: #86EBD3; }
QPushButton#primary:disabled { background: #24403D; color: #7FA59C; }
QPushButton#danger { color: #FF9FB0; border-color: #6B3A46; }
QPushButton#link { background: transparent; border: none; color: #C3CCD8; text-decoration: underline; padding: 6px 2px; }
QPushButton#link:hover { color: #FFFFFF; background: transparent; }
QPushButton#nav { text-align: left; background: transparent; border: none; border-radius: 16px; padding: 8px 14px; color: #C3CCD8; font-weight: 700; }
QPushButton#nav:hover { background: rgba(255, 255, 255, 16); color: #FFFFFF; }
QPushButton#nav:checked { color: #FFFFFF; background: rgba(255, 255, 255, 32); }
QComboBox, QLineEdit, QDateEdit, QTimeEdit, QDoubleSpinBox, QSpinBox, QTextEdit { background: #070B12; border: 1px solid #2A3644; border-radius: 10px; padding: 7px 10px; selection-background-color: #2C6B60; }
QComboBox:focus, QLineEdit:focus, QDateEdit:focus, QTimeEdit:focus, QDoubleSpinBox:focus, QTextEdit:focus { border-color: #5FE0C2; }
QComboBox QAbstractItemView { background: #121A26; selection-background-color: #24403D; color: #EEF2F6; border: 1px solid #2A3644; }
QComboBox::drop-down, QDateEdit::drop-down { width: 26px; border: none; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url(CHEVRON); width: 14px; height: 14px; }
QComboBox#goalpick { background: transparent; border: none; font-size: 19px; font-weight: 800; padding: 4px 6px; }
QComboBox#goalpick:hover { background: rgba(255, 255, 255, 12); }
QAbstractSpinBox { background: #070B12; border: 1px solid #2A3644; border-radius: 10px; padding: 7px 10px; min-height: 18px; }
QAbstractSpinBox:focus { border-color: #5FE0C2; }
QAbstractSpinBox:disabled, QLineEdit:disabled, QComboBox:disabled { color: #6B7889; background: #0B1018; border-color: #1A2330; }
QAbstractSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 0px; border: none; }
QAbstractSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 0px; border: none; }
QAbstractSpinBox::up-arrow, QAbstractSpinBox::down-arrow { width: 0px; height: 0px; }
QCalendarWidget QWidget { background: #0D131C; color: #EEF2F6; alternate-background-color: #121A26; }
QCalendarWidget QAbstractItemView { background: #0D131C; selection-background-color: #2C6B60; selection-color: #FFFFFF; }
QCalendarWidget QToolButton { background: transparent; border: none; color: #EEF2F6; padding: 4px 8px; font-weight: 700; }
QCalendarWidget QMenu { background: #121A26; color: #EEF2F6; }
QLabel#chip { background: #121A26; color: #D5DDEA; border-radius: 11px; padding: 4px 10px; font-size: 12px; font-weight: 700; }
QLabel#statlabel { color: #9AA8B8; font-size: 13px; font-weight: 600; }
QLabel#statvalue { font-size: 18px; font-weight: 800; }
QLabel#rowtitle { font-size: 14px; font-weight: 700; }
QLabel#rowhint { color: #9AA8B8; font-size: 13px; }
QLabel#cardtitle { font-size: 19px; font-weight: 800; }
QLabel#dialogtitle { font-size: 20px; font-weight: 800; }
QPushButton#seg { background: transparent; border: 1px solid #2A3644; border-radius: 15px; padding: 7px 14px; font-weight: 700; color: #C3CCD8; }
QPushButton#seg:hover { border-color: #5FE0C2; color: #FFFFFF; background: transparent; }
QPushButton#seg:checked { background: #EEF2F6; border-color: #EEF2F6; color: #070B12; }
QPushButton#ghost { background: transparent; border: none; color: #9AA8B8; padding: 8px 10px; font-weight: 700; }
QPushButton#ghost:hover { color: #FFFFFF; background: rgba(255, 255, 255, 14); }
QPushButton#herobutton { background: rgba(7, 11, 18, 170); border: 1px solid rgba(255, 255, 255, 90); border-radius: 12px; padding: 9px 16px; font-weight: 800; }
QPushButton#herobutton:hover { border-color: #5FE0C2; background: rgba(7, 11, 18, 220); }
QFrame#row { background: transparent; border: none; border-top: 1px solid #1A2330; }
QLabel#toast { background: #EEF2F6; color: #070B12; border-radius: 19px; padding: 10px 20px; font-size: 14px; font-weight: 800; }
QLabel#pill { border-radius: 14px; padding: 0 14px; font-size: 13px; font-weight: 800; }
QLabel#motto { color: #B7C2CF; font-size: 13px; font-style: italic; }
QLabel#badgetitle { font-size: 12px; font-weight: 800; }
QLabel#badgehint { color: #7F8DA0; font-size: 11px; }
QFrame#rowfirst { background: transparent; border: none; }
QFrame#note { background: #121A26; border: none; border-radius: 12px; }
QDateEdit { min-width: 128px; }
QCheckBox { spacing: 9px; }
QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #46546A; border-radius: 5px; background: #070B12; }
QCheckBox::indicator:checked { background: #5FE0C2; border-color: #5FE0C2; }
QTableWidget { background: #0D131C; alternate-background-color: #111925; border: none; gridline-color: #1A2330; selection-background-color: #1F3A44; }
QTableWidget::item { padding: 0 8px; }
QHeaderView { background: #0D131C; border: none; }
QHeaderView::section { background: #121A26; color: #B7C2CF; border: none; padding: 9px; font-weight: 700; }
QTableCornerButton::section { background: #121A26; border: none; }
QProgressBar { background: #1A2330; border: none; border-radius: 3px; height: 6px; }
QProgressBar::chunk { background: #5FE0C2; border-radius: 3px; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: #070B12; width: 9px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #2A3644; min-height: 30px; border-radius: 4px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height: 0; }
QToolTip { color: #EEF2F6; background: #121A26; border: 1px solid #2A3644; padding: 6px; }
QMessageBox { background: #0D131C; }
QPushButton#tab { background: transparent; border: none; border-bottom: 3px solid transparent; border-radius: 0; padding: 14px 2px 11px 2px; color: #E3E9F1; font-size: 15px; font-weight: 700; }
QPushButton#tab:hover { color: #FFFFFF; background: transparent; }
QPushButton#tab:checked { color: #5FE0C2; border-bottom-color: #5FE0C2; }
QFrame#vline { background: #243143; border: none; }
QFrame#hline { background: #1C2738; border: none; }
QLabel#streak { color: #F2C063; font-size: 15px; font-weight: 800; }
QPushButton#bell { background: transparent; border: 1px solid #2A3648; border-radius: 19px; padding: 0; }
QPushButton#bell:hover { border-color: #5FE0C2; background: rgba(255, 255, 255, 10); }
QPushButton#iconbtn { background: transparent; border: none; border-radius: 10px; padding: 4px; }
QPushButton#iconbtn:hover { background: rgba(255, 255, 255, 16); }
QPushButton#iconbtn:disabled { background: transparent; }
QPushButton#outline { background: transparent; border: 1.5px solid #5FE0C2; color: #5FE0C2; border-radius: 10px; padding: 7px 14px; font-weight: 800; }
QPushButton#outline:hover { background: rgba(95, 224, 194, 26); }
QPushButton#outline:disabled { border-color: #2A3644; color: #5E6C7F; }
QPushButton#dangerline { background: rgba(255, 120, 140, 10); border: 1.5px solid #8C3A4C; color: #FF9FB0; border-radius: 10px; padding: 7px 16px; font-weight: 800; }
QPushButton#dangerline:hover { background: rgba(255, 120, 140, 28); border-color: #FF9FB0; }
QPushButton#textlink { background: transparent; border: none; color: #5FE0C2; padding: 4px 2px; font-weight: 800; font-size: 14px; text-align: left; }
QPushButton#textlink:hover { color: #9AF0DA; background: transparent; }
QPushButton#rowlink { background: transparent; border: none; border-radius: 0; color: #EEF2F6; padding: 10px 0; font-weight: 700; font-size: 15px; text-align: left; }
QPushButton#rowlink:hover { color: #5FE0C2; background: transparent; }
QFrame#segbar { background: #0B1220; border: 1px solid #243041; border-radius: 12px; }
QPushButton#segitem { background: transparent; border: none; border-radius: 9px; padding: 7px 18px; color: #D5DDEA; font-weight: 700; font-size: 14px; }
QPushButton#segitem:hover { color: #FFFFFF; background: rgba(255, 255, 255, 12); }
QPushButton#segitem:checked { background: #5FE0C2; color: #06231D; font-weight: 800; }
QLabel#pagetitle { font-size: 36px; font-weight: 800; }
QLabel#pagesub { color: #E3E9F1; font-size: 16px; }
QLabel#herotitle { font-size: 40px; font-weight: 800; }
QLabel#herosub { color: #E8EDF4; font-size: 17px; font-weight: 600; }
QLabel#heronote { color: #C8D2DE; font-size: 13px; }
QLabel#eyebrowlight { color: #E3E9F1; font-size: 13px; font-weight: 800; letter-spacing: 1px; }
QLabel#sectiontitle { font-size: 24px; font-weight: 800; }
QLabel#cardhead { font-size: 18px; font-weight: 800; }
QLabel#bigclock { font-size: 38px; font-weight: 800; }
QLabel#tilevalue { font-size: 28px; font-weight: 800; }
QLabel#tilelabel { color: #C3CCD8; font-size: 14px; font-weight: 600; }
QLabel#goaltitle { font-size: 20px; font-weight: 800; }
QLabel#goalamount { color: #E3E9F1; font-size: 15px; font-weight: 600; }
QLabel#goalleft { color: #AEB9C7; font-size: 14px; }
QLabel#setname { font-size: 15px; font-weight: 600; }
QLabel#rowvalue { font-size: 14px; font-weight: 700; }
QLabel#tag { border-radius: 8px; padding: 3px 10px; font-size: 13px; font-weight: 800; }
QLabel#count { background: #1C2738; color: #EEF2F6; border-radius: 11px; padding: 2px 9px; font-size: 13px; font-weight: 800; }
QFrame#iconbox { border-radius: 12px; }
QFrame#card { background: #0D1522; border: 1px solid #1C2738; border-radius: 16px; }
QFrame#subtile { background: #0B1220; border: none; border-radius: 10px; }
""".replace("CHEVRON", _CHEVRON)

class Landscape(QWidget):
    """Plain dark ground behind every page; the photograph lives in the banners."""
    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#070B12'))
        p.end()

def draw_scene(p,pixmap,rect,focus_y=.5):
    scale=max(rect.width()/pixmap.width(),rect.height()/pixmap.height())
    width,height=pixmap.width()*scale,pixmap.height()*scale
    top=min(rect.top(),max(rect.bottom()-height,rect.center().y()-height*focus_y))
    p.drawPixmap(QRectF(rect.center().x()-width/2,top,width,height),pixmap,QRectF(pixmap.rect()))

class ScenicPanel(QFrame):
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('scenic')
        self.scene=QPixmap(str(Path(__file__).parents[1]/'assets'/'mountains-v2.png'))
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path=QPainterPath();path.addRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),18,18);p.setClipPath(path)
        p.fillRect(self.rect(),QColor('#15283a'))
        if not self.scene.isNull():draw_scene(p,self.scene,QRectF(self.rect()),.32)
        veil=QLinearGradient(0,0,self.width(),0)
        veil.setColorAt(0,QColor(10,23,37,240));veil.setColorAt(.55,QColor(10,23,37,150));veil.setColorAt(1,QColor(10,23,37,75))
        p.fillRect(self.rect(),veil);p.setClipping(False);p.setPen(QPen(QColor('#385166'),1));p.drawPath(path)

def inset_field(box,margin=10):
    """Sayı ve saat kutularında metni kenarlıktan içeri alır (Qt bu alanda iç boşluğu uygulamıyor)."""
    edit=box.findChild(QLineEdit)
    if edit is not None:edit.setTextMargins(margin,0,margin,0)
    return box

class CompactNumberBox(QDoubleSpinBox):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);inset_field(self)
    def textFromValue(self,value):
        text=super().textFromValue(value);decimal=self.locale().decimalPoint()
        return text.rstrip('0').rstrip(decimal) if self.decimals()>0 and decimal in text else text

def nav_icon(index):
    pm=QPixmap(22,22);pm.fill(Qt.GlobalColor.transparent)
    p=QPainter(pm);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(QPen(QColor('#8caec2'),1.5))
    if index==0:
        for x,y in ((3,3),(13,3),(3,13),(13,13)):p.drawRoundedRect(x,y,6,6,1,1)
    elif index==1:
        for y in (5,11,17):p.drawLine(10,y,19,y);p.drawLine(3,y,5,y+2);p.drawLine(5,y+2,8,y-2)
    elif index==2:
        for x,h in ((4,7),(10,13),(16,10)):p.drawRoundedRect(x,19-h,4,h,1,1)
    elif index==3:
        p.drawEllipse(3,3,16,16);p.drawLine(11,6,11,11);p.drawLine(11,11,15,13)
    else:
        p.drawEllipse(4,4,14,14);p.drawEllipse(8,8,6,6)
        for x,y,dx,dy in ((11,1,0,3),(11,18,0,3),(1,11,3,0),(18,11,3,0)):p.drawLine(x,y,x+dx,y+dy)
    p.end();return QIcon(pm)

def label(text='', kind=None):
    item=QLabel(text)
    if kind: item.setObjectName(kind)
    return item

def button(text, callback=None, primary=False):
    item=QPushButton(text)
    if primary: item.setObjectName('primary')
    if callback: item.clicked.connect(callback)
    return item

def panel():
    frame=QFrame(); frame.setObjectName('panel')
    frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
    layout=QVBoxLayout(frame); layout.setContentsMargins(16,12,16,12); layout.setSpacing(9)
    return frame,layout

def duration(seconds):
    if 0<float(seconds)<1:return '<1 sn'
    seconds=max(0,int(seconds)); hours,rem=divmod(seconds,3600); minutes,sec=divmod(rem,60)
    return f'{hours:02}:{minutes:02}:{sec:02}'

def amount(value, unit):
    if unit=='seconds':
        value=max(0,float(value))
        if 0<value<1:return '<1 sn'
        total=int(value);hours,rem=divmod(total,3600);mins,sec=divmod(rem,60)
        if hours:return f'{hours} sa {mins:02} dk'+(f' {sec} sn' if sec else '')
        if mins:return f'{mins} dk'+(f' {sec} sn' if sec else '')
        return f'{sec} sn'
    if unit=='check': return 'Tamamlandı' if value>=1 else 'Bekliyor'
    return f'{value:g}'.replace('.',',')+' '+{'pages':'sayfa','items':'adet'}.get(unit,unit)

def whole_percent(value, done=False):
    """Halka ve kısa etiketler için tam sayı yüzde: tamamlanmadıkça %100 yazmaz."""
    if value is None:return '—'
    value=min(100,max(0,float(value)))
    return '%100' if done else '%'+str(min(99,int(value)))

def shown_percent(value):
    """Ekrandaki özet kutuları için yüzde: ölçülemeyecek kadar küçük payı %0 gösterir."""
    if value is not None and 0<float(value)<.1:return '%0'
    return percentage(value)

def shown_amount(value, unit):
    """Hedef kartları için miktar: bir saniyenin altındaki süre 0 sn görünür."""
    if unit=='seconds' and 0<float(value)<1:return '0 sn'
    return amount(value,unit)

def steps_text(value):
    """Dağdaki adım sayısı: 4 · 4¼ · 4½ · 4¾; başka kesirler bir ondalıkla (1,3)."""
    value=max(0.0,round(float(value),3));whole=int(value);part=round(value-whole,3)
    if part==0:return str(whole)
    mark={0.25:'¼',0.5:'½',0.75:'¾'}.get(part)
    if mark:return (str(whole) if whole else '')+mark
    return f'{value:.1f}'.replace('.',',')

def step_place(value):
    """"4. adım" (tam) ya da "4¼ adım" (kesirli)."""
    text=steps_text(value)
    return f'{text}. adım' if float(value)==int(float(value)) else f'{text} adım'

def hours_text(seconds):
    """Toplam süreler için kısa yazım: 37 sa 40 dk, 18 dk, 0 dk."""
    total=max(0,int(float(seconds)));hours,rem=divmod(total,3600);mins=rem//60
    if hours:return f'{hours} sa {mins:02} dk'
    return f'{mins} dk' if mins or not total else f'{total} sn'

def percentage(value):
    if value is None:return '—'
    value=min(100,max(0,float(value)))
    if 0<value<.1:return '<%0,1'
    if value<100 and round(value,1)>=100:value=99.9
    return ('%'+f'{value:.1f}'.rstrip('0').rstrip('.')).replace('.',',')

_DOTS={}
def dot_icon(color,size=10):
    """Tablolarda hedef adının önündeki renkli nokta."""
    key=(str(color),size)
    if key not in _DOTS:
        pm=QPixmap(size,size);pm.fill(Qt.GlobalColor.transparent)
        p=QPainter(pm);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color))
        p.drawEllipse(QRectF(1,1,size-2,size-2));p.end();_DOTS[key]=QIcon(pm)
    return _DOTS[key]

def short_hours(seconds):
    """Çubuk grafiklerin üstündeki kısa süre: 8,9 sa · 45 dk · 30 sn."""
    seconds=max(0.0,float(seconds))
    if seconds>=3600:return f'{seconds/3600:.1f} sa'.replace('.',',')
    if seconds>=60:return f'{int(seconds//60)} dk'
    return f'{int(seconds)} sn' if seconds>=1 else ''


def icon_button(name, tooltip='', callback=None, size=36, color='#C3CCD8', object_name='iconbtn', icon_size=20):
    """Yalnız ikonlu, yuvarlak köşeli küçük düğme (… menüsü, tam ekran, takvim okları)."""
    from .icons import icon
    item=QPushButton()
    if object_name:item.setObjectName(object_name)
    item.setIcon(icon(name,color,icon_size))
    from PySide6.QtCore import QSize
    item.setIconSize(QSize(icon_size,icon_size));item.setFixedSize(size,size);item.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:item.setToolTip(tooltip);item.setAccessibleName(tooltip)
    if callback:item.clicked.connect(callback)
    return item

def with_icon(item, name, color='#EEF2F6', size=18):
    """Yazılı düğmeye soldan ikon ekler."""
    from .icons import icon
    from PySide6.QtCore import QSize
    item.setIcon(icon(name,color,size));item.setIconSize(QSize(size,size))
    return item

def icon_label(name, color='#EEF2F6', size=20):
    from .icons import pixmap
    item=QLabel();item.setPixmap(pixmap(name,color,size));item.setFixedSize(size,size)
    return item

def line(vertical=False, length=None):
    frame=QFrame();frame.setObjectName('vline' if vertical else 'hline')
    if vertical:frame.setFixedWidth(1);frame.setMinimumHeight(length or 24)
    else:frame.setFixedHeight(1)
    return frame

def seg_bar(items, current=None, callback=None):
    """Tasarımdaki seçim çubuğu: seçili olan yeşil dolgu. ``items`` = [(anahtar, başlık)]."""
    from PySide6.QtWidgets import QHBoxLayout,QButtonGroup
    frame=QFrame();frame.setObjectName('segbar');frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
    row=QHBoxLayout(frame);row.setContentsMargins(4,4,4,4);row.setSpacing(4)
    group=QButtonGroup(frame);group.setExclusive(True);buttons={}
    for key,title in items:
        b=QPushButton(title);b.setObjectName('segitem');b.setCheckable(True);b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setChecked(key==current);group.addButton(b);row.addWidget(b);buttons[key]=b
        if callback:b.clicked.connect(lambda checked=False,k=key:callback(k))
    frame.group=group
    return frame,buttons

def icon_box(name, color, size=44, icon_size=24):
    """Ayarlar ve hedef kartlarındaki renkli zeminli ikon kutusu."""
    from PySide6.QtWidgets import QHBoxLayout
    box=QFrame();box.setObjectName('iconbox');box.setFixedSize(size,size);box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
    tint=QColor(color);box.setStyleSheet(f"QFrame#iconbox {{background:rgba({tint.red()},{tint.green()},{tint.blue()},34);border:1px solid rgba({tint.red()},{tint.green()},{tint.blue()},110);border-radius:{int(size*.27)}px;}}")
    lay=QHBoxLayout(box);lay.setContentsMargins(0,0,0,0);lay.addWidget(icon_label(name,color,icon_size),0,Qt.AlignmentFlag.AlignCenter)
    return box
