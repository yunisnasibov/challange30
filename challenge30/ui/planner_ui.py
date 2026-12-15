"""Haftada X gün hedefleri ve görevler: kartlar, Görevler sayfası ve pencereler.

MainWindow bu sınıfı karışım (mixin) olarak alır. Haftalık hedefler dağı, günlük tamamlamayı
ve Hesap'ı etkilemez; görevler de ayrı durur.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QTimeEdit,
                               QVBoxLayout, QWidget)

from ..planner import (CATEGORY_COLORS, CATEGORY_NAMES, MONTH_NAMES, due_text, group_tasks, habit_summary,
                       habit_week_text, task_due, task_summary)
from .dialogs import confirm, info
from .theme import COLORS, button, icon_box, icon_button, icon_label, label, line, panel, seg_bar, with_icon
from .widgets import GlowCard, MonthCalendar, Ring, WeekDots

ACCENT, MUTED, AMBER, ROSE = '#5FE0C2', '#9AA8B8', '#F2C063', '#FF9FB0'
TINT = {ACCENT: 'rgba(95,224,194,38)', MUTED: 'rgba(255,255,255,16)', AMBER: 'rgba(242,192,99,40)',
        ROSE: 'rgba(255,159,176,40)'}
GROUP_TITLES = [('overdue', 'Gecikenler'), ('today', 'Bugün'), ('tomorrow', 'Yarın'), ('week', 'Bu hafta'),
                ('later', 'Daha sonra'), ('done', 'Tamamlanan')]
SHORT = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']


def pill(text, tone):
    tag = label(text, 'pill')
    tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tag.setFixedHeight(28)
    tag.setStyleSheet(f"QLabel {{background:{TINT[tone]};color:{'#C3CCD8' if tone == MUTED else tone};"
                      "border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}")
    return tag


def chip(text, color):
    from PySide6.QtGui import QColor
    tag = label(text, 'tag')
    tint = QColor(color)
    tag.setStyleSheet(f'color:{color};background:rgba({tint.red()},{tint.green()},{tint.blue()},30);'
                      f'border:1px solid rgba({tint.red()},{tint.green()},{tint.blue()},110);border-radius:8px;padding:3px 12px;')
    return tag


def to_qdate(day):
    return QDate(day.year, day.month, day.day)


def from_qdate(value):
    return date(value.year(), value.month(), value.day())


def week_state(summary):
    """Haftalık hedefin kısa durumu ve rengi."""
    week = summary['week']
    if week['done']:
        return 'Hafta tamam', ACCENT
    if week['left'] > week['days_left']:
        return 'Bu hafta yetişmiyor', AMBER
    return f"{week['left']} gün daha", MUTED


class HabitDialog(QDialog):
    """Haftada X gün hedefini düzenler (adı, gün sayısı, başlangıç, renk)."""

    def __init__(self, repo, habit, parent=None):
        super().__init__(parent)
        self.repo, self.habit = repo, habit
        self.setWindowTitle('Haftalık Hedefi Düzenle')
        self.setMinimumWidth(420)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(14)
        outer.addWidget(label(self.windowTitle(), 'dialogtitle'))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        outer.addLayout(form)
        self.name = QLineEdit(habit['name'])
        self.name.setMaxLength(100)
        form.addRow('Hedef adı', self.name)
        self.per_week = QSpinBox()
        self.per_week.setRange(1, 7)
        self.per_week.setValue(int(habit['per_week']))
        self.per_week.setSuffix(' gün')
        form.addRow('Haftada', self.per_week)
        start = date.fromisoformat(habit['start_date'])
        self.start = QDateEdit(to_qdate(start))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat('dd.MM.yyyy')
        form.addRow('Başlangıç', self.start)
        self.color = QComboBox()
        for title, value in zip(['Nane Yeşili', 'Mavi', 'Mor', 'Kehribar', 'Pembe'], COLORS):
            self.color.addItem(title, value)
        if self.color.findData(habit['color']) < 0:
            self.color.addItem('Mevcut renk', habit['color'])
        self.color.setCurrentIndex(self.color.findData(habit['color']))
        form.addRow('Vurgu rengi', self.color)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Vazgeç', self.reject))
        row.addWidget(button('Kaydet', self.save, True))
        outer.addLayout(row)

    def save(self):
        try:
            self.repo.edit_habit(self.habit['id'], self.name.text(), self.per_week.value(),
                                 self.color.currentData(), from_qdate(self.start.date()))
            self.accept()
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))


class TaskDialog(QDialog):
    """Görev ekler ya da düzenler: başlık, tür, son gün, isteğe bağlı saat ve not."""

    def __init__(self, repo, parent=None, task=None, today=None):
        super().__init__(parent)
        self.repo, self.task = repo, task
        self.setWindowTitle('Görevi Düzenle' if task else 'Görev Ekle')
        self.setMinimumWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(14)
        outer.addWidget(label(self.windowTitle(), 'dialogtitle'))
        hint = label('Görevler dağı ve Hesap\'ı etkilemez. Son gün sabahı, saat verdiysen 1 saat önce de hatırlatılır.', 'rowhint')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        outer.addLayout(form)
        self.title = QLineEdit(task['title'] if task else '')
        self.title.setMaxLength(200)
        self.title.setPlaceholderText('Örneğin: Fizik ödevi')
        form.addRow('Görev', self.title)
        self.category = QComboBox()
        for key, name in CATEGORY_NAMES.items():
            self.category.addItem(name, key)
        if task:
            self.category.setCurrentIndex(self.category.findData(task['category']))
        form.addRow('Tür', self.category)
        due = date.fromisoformat(task['due_date']) if task else (today or date.today())
        self.due = QDateEdit(to_qdate(due))
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat('dd.MM.yyyy')
        form.addRow('Son gün', self.due)
        timed = QHBoxLayout()
        self.has_time = QCheckBox('Saat')
        self.time = QTimeEdit(QTime(18, 0))
        self.time.setDisplayFormat('HH:mm')
        if task and task.get('due_time'):
            hour, minute = (int(x) for x in task['due_time'].split(':'))
            self.time.setTime(QTime(hour, minute))
            self.has_time.setChecked(True)
        self.time.setEnabled(self.has_time.isChecked())
        self.has_time.toggled.connect(self.time.setEnabled)
        timed.addWidget(self.has_time)
        timed.addWidget(self.time)
        timed.addStretch()
        form.addRow('Saat', timed)
        self.note = QLineEdit(task['note'] if task else '')
        self.note.setPlaceholderText('İsteğe bağlı')
        form.addRow('Not', self.note)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Vazgeç', self.reject))
        row.addWidget(button('Kaydet', self.save, True))
        outer.addLayout(row)

    def save(self):
        try:
            due_time = self.time.time().toString('HH:mm') if self.has_time.isChecked() else None
            args = (self.title.text(), self.category.currentData(), from_qdate(self.due.date()), due_time,
                    self.note.text().strip())
            if self.task:
                self.repo.edit_task(self.task['id'], *args)
            else:
                self.repo.add_task(*args)
            self.accept()
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))


class PlannerMixin:
    """MainWindow'a haftalık hedef kartlarını, görev şeridini ve Görevler sayfasını ekler."""

    # ---- ortak -------------------------------------------------------------------------
    def planner_today(self):
        return self.workday.logical_day(datetime.now())

    def habit_period(self):
        """Hedeflerin şimdiki 30 günlük dönemi (dağın dönemi); yoksa None."""
        climb = getattr(self, '_climb', None) or {}
        return (climb['start'], climb['end']) if climb.get('start') and climb.get('end') else None

    def habit_summaries(self, include_archived=False):
        today = self.planner_today()
        period = self.habit_period()
        return [habit_summary(h, self.repo.habit_days(h['id']), today, period) | {'archived': bool(h['archived'])}
                for h in self.repo.list_habits(include_archived)]

    def toggle_habit_today(self, habit_id):
        today = self.planner_today()
        try:
            done = today in self.repo.habit_days(habit_id)
            self.repo.set_habit_day(habit_id, today, not done)
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))
            return
        if not done:
            habit = self.repo.get_habit(habit_id)
            summary = habit_summary(habit, self.repo.habit_days(habit_id), today)
            if summary['week']['done'] and summary['week']['count'] == summary['per_week'] and hasattr(self, 'toast'):
                self.toast.announce(f"{habit['name']}: bu haftanın hedefi tamam!")
        self.refresh_planner()

    # ---- Hesap: haftada X gün hedefleri ------------------------------------------------
    def build_habit_accounts(self, outer):
        """Hesap'ta süre kartlarının altında: seçili aralıkta kaç gün yapıldı."""
        frame, box = panel()
        box.setContentsMargins(20, 16, 20, 10)
        box.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(label('Haftada X gün hedefleri', 'cardhead'))
        head.addWidget(label('Kaç gün yaptığın · dağı ve süre hesabını etkilemez', 'muted'))
        head.addStretch()
        box.addLayout(head)
        box.addSpacing(12)
        self.habit_account_layout = QGridLayout()
        self.habit_account_layout.setSpacing(14)
        box.addLayout(self.habit_account_layout)
        box.addSpacing(6)
        self.habit_account_panel = frame
        outer.addWidget(frame)

    def refresh_habit_accounts(self, key):
        layout = getattr(self, 'habit_account_layout', None)
        if layout is None:
            return
        self.clear_layout(layout)
        summaries = self.habit_summaries()
        self.habit_account_panel.setVisible(bool(summaries))
        columns = max(2, min(4, len(summaries)))
        closing = {'week': 'Hafta sonuna kadar', 'month': 'Ay sonuna kadar', 'period': 'Dönem sonuna kadar',
                   'year': 'Yıl sonuna kadar'}[key]
        caption = {'week': 'BU HAFTA', 'month': 'BU AY', 'period': 'BU DÖNEM', 'year': 'BU YIL'}[key]
        for index, summary in enumerate(summaries):
            w = summary['windows'][key]
            card = GlowCard(summary['color'])
            card.setObjectName('glass')
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 16, 16, 14)
            box.setSpacing(7)
            ring = Ring(112)
            if w['target'] > 0:
                ring.set_state(w['done'] / w['target'], f"{w['done']}/{w['target']}", caption + ' · GÜN',
                               color=summary['color'])
            else:
                ring.set_state(0, '—', 'BAŞLAMADI', color=summary['color'])
            box.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
            name = label(summary['name'], 'goalname')
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            name.setWordWrap(True)
            box.addWidget(name)
            box.addWidget(self.centered(label(f"Haftada {summary['per_week']} gün", 'rowhint')))
            rows = [('Yapılan', f"{w['done']} gün"), ('Bugüne kadar gereken', f"{w['due']} gün"),
                    (closing, f"{w['target']} gün")]
            rows.append(('Hedefi tutan hafta', f"{w['weeks_hit']} / {w['weeks']}"))
            figures = QGridLayout()
            figures.setHorizontalSpacing(10)
            figures.setVerticalSpacing(3)
            for row, (title, value) in enumerate(rows):
                name_cell = label(title, 'rowhint')
                value_cell = label(value, 'soft' if row else 'rowtitle')
                name_cell.setWordWrap(True)
                name_cell.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                value_cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                figures.addWidget(name_cell, row, 0)
                figures.addWidget(value_cell, row, 1)
            figures.setColumnStretch(0, 1)
            box.addLayout(figures)
            gap = w['done'] - w['due']
            if not w['active']:
                text, tone = 'Henüz başlamadı', MUTED
            elif gap == 0:
                text, tone = 'Yolunda', MUTED
            else:
                text, tone = (f'{gap} gün önde', ACCENT) if gap > 0 else (f'{-gap} gün geride', AMBER)
            box.addWidget(pill(text, tone), 0, Qt.AlignmentFlag.AlignHCenter)
            if key == 'week':
                sentence = habit_week_text(summary)
            elif not w['active']:
                sentence = f"{summary['start']:%d.%m.%Y} günü başlıyor."
            elif w['remaining'] <= 0:
                sentence = 'Bu aralığın hedefi tamam.'
            else:
                sentence = f"{closing.replace(' kadar', '')} {w['remaining']} gün daha."
            if key == 'period':
                sentence = f"Dönem {w['start']:%d.%m} – {w['end']:%d.%m.%Y}. " + sentence
            if key == 'year':
                # Yılda ay ay kaç gün yapıldı: "Ay ay: Aralık 2 gün · Kasım 6 gün".
                past = [f"{MONTH_NAMES[m['month'] - 1]} {m['count']} gün" for m in summary['months']
                        if m['year'] == w['end'].year][:4]
                if past:
                    sentence += '\nAy ay: ' + ' · '.join(past)
            plan = label(sentence, 'rowhint')
            plan.setWordWrap(True)
            plan.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            plan.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            box.addWidget(plan)
            box.addStretch()
            card.setToolTip('\n'.join(f'{title}: {value}' for title, value in rows))
            layout.addWidget(card, index // columns, index % columns)
        for column in range(4):
            layout.setColumnStretch(column, 1 if column < columns else 0)

    @staticmethod
    def centered(widget):
        widget.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        return widget

    def refresh_planner(self):
        """Haftalık hedef kartları ve görevler; zamanlayıcıya dokunmadan yenilenir."""
        self.paint_habit_cards()
        self.refresh_habit_manage()
        if self.stack.currentIndex() == 5:
            self.refresh_habit_accounts(self._account_window)
        self.refresh_upcoming()
        if self.stack.currentIndex() == 6:
            self.refresh_tasks()
        self.fit_pages()

    # ---- Genel Bakış: haftalık hedef kartları -------------------------------------------
    def build_habit_cards(self, start, columns):
        """Genel Bakış'ın altındaki "Haftalık hedef" kutusu: her haftalık hedef bir satır."""
        self._habit_cards = {}
        layout = self.habit_layout_dash
        self.clear_layout(layout)
        summaries = self.habit_summaries()
        self.habit_frame.setVisible(bool(summaries))
        for offset, summary in enumerate(summaries):
            if offset:
                layout.addWidget(line())
            row = QHBoxLayout()
            row.setSpacing(20)
            ring = Ring(118)
            row.addWidget(ring, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(line(True, 96), 0, Qt.AlignmentFlag.AlignVCenter)
            middle = QVBoxLayout()
            middle.setSpacing(4)
            title_row = QHBoxLayout()
            title_row.setSpacing(10)
            title_row.addWidget(label('Haftalık hedef', 'cardhead'))
            title_row.addStretch()
            middle.addLayout(title_row)
            name = label(summary['name'], 'tilelabel')
            name.setWordWrap(True)
            middle.addWidget(name)
            amount = label('', 'rowhint')
            amount.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            middle.addWidget(amount)
            dots = WeekDots(summary['color'])
            middle.addSpacing(6)
            middle.addWidget(dots)
            row.addLayout(middle, 3)
            side = QVBoxLayout()
            side.setSpacing(6)
            side.addStretch()
            state = label('', 'pill')
            state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            state.setFixedHeight(28)
            side.addWidget(state, 0, Qt.AlignmentFlag.AlignRight)
            advice = label(' ', 'rowhint')
            advice.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            advice.setWordWrap(True)
            advice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            side.addWidget(advice)
            action = button('Bugün yaptım', lambda checked=False, h=summary['id']: self.toggle_habit_today(h), True)
            action.setMinimumHeight(40)
            with_icon(action, 'check', '#06231D', 16)
            side.addWidget(action, 0, Qt.AlignmentFlag.AlignRight)
            side.addStretch()
            row.addLayout(side, 2)
            layout.addLayout(row)
            self._habit_cards[summary['id']] = {'card': self.habit_frame, 'ring': ring, 'amount': amount, 'state': state,
                                                'advice': advice, 'button': action, 'dots': dots}
        self.paint_habit_cards()

    def paint_habit_cards(self):
        for summary in self.habit_summaries():
            card = getattr(self, '_habit_cards', {}).get(summary['id'])
            if not card:
                continue
            week = summary['week']
            card['ring'].set_state(week['count'] / week['target'], f"{week['count']}/{week['target']}", 'BU HAFTA',
                                   week['done'], summary['color'])
            card['amount'].setText(f"Haftada {summary['per_week']} gün · {summary['month']['name']}: {summary['month']['count']} kez")
            today = self.planner_today()
            if 'dots' in card:
                card['dots'].set_state([d.weekday() for d in week['days']], today.weekday(), summary['color'])
            text, tone = week_state(summary)
            card['state'].setText(text)
            card['state'].setStyleSheet(f"QLabel {{background:{TINT[tone]};color:{'#C3CCD8' if tone == MUTED else tone};"
                                        "border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}")
            streak = summary['streak']
            remaining = 7 - today.weekday()          # bugün dahil haftada kalan gün
            card['advice'].setText(f'{streak} haftadır üst üste hedef tuttu' if streak >= 2 else
                                   ('Bugün haftanın son günü' if remaining == 1 else f'Haftanın bitmesine {remaining} gün (bugün dahil)'))
            done = summary['today_done']
            card['button'].setText('Bugün yapıldı' if done else 'Bugün yaptım')
            card['button'].setObjectName('outline' if done else 'primary')
            with_icon(card['button'], 'check', '#5FE0C2' if done else '#06231D', 16)
            card['button'].setToolTip('Yanlışlıkla bastıysan geri almak için tekrar tıkla.' if done else
                                      'Bugünü yapıldı olarak işaretler.')
            card['button'].style().unpolish(card['button'])
            card['button'].style().polish(card['button'])

    # ---- Genel Bakış: yaklaşan görevler -------------------------------------------------
    def build_upcoming(self, body):
        frame, layout = panel()
        frame.setObjectName('card')
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(label('Bugünün görevleri', 'cardhead'))
        self.upcoming_caption = label('', 'muted')
        self.upcoming_caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.upcoming_caption, 1)
        add = with_icon(button('Görev', self.add_task), 'plus', '#5FE0C2', 15)
        add.setObjectName('textlink')
        head.addWidget(add)
        head.addSpacing(10)
        all_tasks = button('Tümü', lambda: self.show_page(6))
        all_tasks.setObjectName('textlink')
        all_tasks.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        with_icon(all_tasks, 'arrow-up-right', '#5FE0C2', 15)
        head.addWidget(all_tasks)
        layout.addLayout(head)
        self.upcoming_layout = QVBoxLayout()
        self.upcoming_layout.setSpacing(2)
        layout.addLayout(self.upcoming_layout)
        layout.addStretch()
        body.addWidget(frame, 1)

    def refresh_upcoming(self):
        if not hasattr(self, 'upcoming_layout'):
            return
        now, today = datetime.now(), self.planner_today()
        groups = group_tasks(self.repo.list_tasks(), now, today)
        soon = today + timedelta(days=3)
        shown = groups['overdue'] + groups['today'] + groups['tomorrow'] + \
            [t for t in groups['week'] + groups['later'] if date.fromisoformat(t['due_date']) <= soon]
        signature = repr([(t['id'], t['title'], t['due_date'], t['due_time'], t['category']) for t in shown]) + \
            today.isoformat() + str(now.hour)
        if signature == self._signatures.get('upcoming') and self.upcoming_layout.count():
            return
        self._signatures['upcoming'] = signature
        self.clear_layout(self.upcoming_layout)
        late = len(groups['overdue'])
        self.upcoming_caption.setText(('geciken ve önümüzdeki 3 gün' + (f' · {late} geciken' if late else ''))
                                      if shown else '')
        if not shown:
            self.upcoming_layout.addWidget(label('Yaklaşan görev yok. + Görev ile ders ya da iş teslimlerini ekleyebilirsin.', 'muted'))
        for index, task in enumerate(shown[:6]):
            if index:
                self.upcoming_layout.addWidget(line())
            self.upcoming_layout.addLayout(self.task_row(task, now, today, compact=True))
        if len(shown) > 6:
            self.upcoming_layout.addWidget(label(f'+{len(shown) - 6} görev daha · Tümü\'ne bak', 'muted'))

    # ---- Görev satırı ve işlemler --------------------------------------------------------
    def task_row(self, task, now, today, compact=False):
        row = QHBoxLayout()
        row.setSpacing(12)
        row.setContentsMargins(0, 6 if not compact else 3, 0, 6 if not compact else 3)
        box = QCheckBox()
        box.setChecked(bool(task.get('done_at')))
        box.setToolTip('Bitti olarak işaretle')
        box.toggled.connect(lambda checked, t=task['id']: self.set_task_done(t, checked))
        row.addWidget(box)
        title = label(task['title'], 'rowtitle')
        title.setStyleSheet('font-size:15px;font-weight:600;')
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if task.get('done_at'):
            title.setStyleSheet('color:#6B7889;text-decoration:line-through;font-size:15px;font-weight:600;')
        if task.get('note'):
            title.setToolTip(task['note'])
        row.addWidget(title, 1)
        row.addWidget(chip(CATEGORY_NAMES.get(task['category'], task['category']),
                           CATEGORY_COLORS.get(task['category'], '#D5DDEA')))
        late = not task.get('done_at') and task_due(task) < now
        if not compact:
            row.addSpacing(10)
            row.addWidget(icon_label('clock' if task.get('due_time') and not late else 'calendar', '#C3CCD8', 18))
        when = label(due_text(task, now, today), 'rowhint')
        when.setStyleSheet(f'color:{ROSE};font-weight:700;' if late else ('color:#E3E9F1;font-size:14px;' if not compact else ''))
        when.setMinimumWidth(110 if compact else 150)
        when.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(when)
        if not compact:
            more = icon_button('more', 'Görev işlemleri', None, 32, '#C3CCD8')
            more.clicked.connect(lambda checked=False, t=task, b=more: self.task_menu(t, b))
            row.addWidget(more)
        return row

    def task_menu(self, task, anchor):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction('Düzenle', lambda t=task: self.edit_task(t))
        menu.addAction('Geri al (açık yap)' if task.get('done_at') else 'Bitti olarak işaretle',
                       lambda t=task: self.set_task_done(t['id'], not t.get('done_at')))
        menu.addSeparator()
        menu.addAction('Sil', lambda t=task: self.delete_task(t))
        self.show_menu(menu, anchor)

    def add_task(self):
        if TaskDialog(self.repo, self, today=self.planner_today()).exec():
            self.refresh_planner()

    def edit_task(self, task):
        if TaskDialog(self.repo, self, task).exec():
            self.refresh_planner()

    def delete_task(self, task):
        if confirm(self, 'Görevi Sil', f"\"{task['title']}\" silinsin mi?"):
            self.repo.delete_task(task['id'])
            self.refresh_planner()

    def set_task_done(self, task_id, done):
        self.repo.set_task_done(task_id, done)
        # Satır işaret kutusunun kendi sinyalinde silinmesin: yenileme olay döngüsüne bırakılır.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.refresh_planner)

    # ---- Görevler sayfası ----------------------------------------------------------------
    def build_tasks(self):
        _, outer = self.page()
        outer.setSpacing(16)
        outer.setContentsMargins(24, 18, 24, 24)
        self.tasks_banner = self.heading(outer, 'Görevler', 'Ders, iş ve kişisel işlerin son tarihleri. Dağı ve Hesap\'ı etkilemez.', 'gorevler', True)
        self._task_filter, self._task_sort, self._task_day, self._task_month, self._collapsed = 'all', 'date', None, None, set()
        bar, bl = panel()
        bar.setObjectName('card')
        bl.setContentsMargins(10, 8, 10, 8)
        row = QHBoxLayout()
        row.setSpacing(12)
        tabs, self.task_filter_buttons = seg_bar([('all', 'Tümü'), ('is', 'İş'), ('ders', 'Ders'), ('kisisel', 'Kişisel')], 'all',
                                                 self.set_task_filter)
        tabs.setStyleSheet('QFrame#segbar {border:none;background:transparent;}')
        row.addWidget(tabs)
        row.addStretch()
        row.addWidget(icon_label('calendar', '#C3CCD8', 20))
        self.task_sort_combo = QComboBox()
        for key, title in (('date', 'Tarihe göre'), ('category', 'Türe göre'), ('title', 'Ada göre')):
            self.task_sort_combo.addItem(title, key)
        self.task_sort_combo.setStyleSheet('QComboBox {background:transparent;border:none;font-size:15px;font-weight:700;}')
        self.task_sort_combo.currentIndexChanged.connect(lambda *_: self.set_task_sort(self.task_sort_combo.currentData()))
        row.addWidget(self.task_sort_combo)
        row.addWidget(line(True, 30))
        add = with_icon(button('Görev ekle', self.add_task, True), 'plus', '#06231D', 16)
        add.setMinimumHeight(40)
        row.addWidget(add)
        bl.addLayout(row)
        outer.addWidget(bar)
        columns = QHBoxLayout()
        columns.setSpacing(18)
        self._responsive_rows = getattr(self, '_responsive_rows', []) + [(columns, 1150)]
        listing, ll = panel()
        listing.setObjectName('card')
        ll.setContentsMargins(22, 14, 22, 18)
        ll.setSpacing(4)
        self.task_day_chip = button('', lambda checked=False: self.pick_task_day(None))
        self.task_day_chip.setObjectName('outline')
        self.task_day_chip.hide()
        ll.addWidget(self.task_day_chip, 0, Qt.AlignmentFlag.AlignLeft)
        self.task_groups = QVBoxLayout()
        self.task_groups.setSpacing(6)
        ll.addLayout(self.task_groups)
        ll.addStretch()
        columns.addWidget(listing, 5)
        side = QVBoxLayout()
        side.setSpacing(18)
        cal, cl = panel()
        cal.setObjectName('card')
        cl.setContentsMargins(18, 14, 18, 16)
        cl.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(icon_button('chevron-left', 'Önceki ay', lambda checked=False: self.shift_task_month(-1), 34, '#EEF2F6'))
        head.addStretch()
        self.task_month_label = label('', 'cardhead')
        self.task_month_label.setStyleSheet('font-size:20px;font-weight:800;')
        head.addWidget(self.task_month_label)
        head.addStretch()
        head.addWidget(icon_button('chevron-right', 'Sonraki ay', lambda checked=False: self.shift_task_month(1), 34, '#EEF2F6'))
        cl.addLayout(head)
        self.task_calendar = MonthCalendar()
        self.task_calendar.setToolTip('Bir güne tıkla: yalnız o günün görevleri listelenir. Tekrar tıkla: hepsi.')
        self.task_calendar.day_clicked.connect(self.pick_task_day)
        cl.addWidget(self.task_calendar)
        side.addWidget(cal)
        summary, sl = panel()
        summary.setObjectName('card')
        sl.setContentsMargins(20, 16, 20, 16)
        srow = QHBoxLayout()
        srow.setSpacing(18)
        self.task_week_ring = Ring(104)
        srow.addWidget(self.task_week_ring)
        srow.addWidget(line(True, 80))
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(label('Haftalık özet', 'cardhead'))
        self.task_week_label = label('', 'tilelabel')
        texts.addWidget(self.task_week_label)
        self.task_summary_label = label('', 'rowhint')
        self.task_summary_label.setWordWrap(True)
        self.task_summary_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        texts.addWidget(self.task_summary_label)
        srow.addLayout(texts, 1)
        sl.addLayout(srow)
        side.addWidget(summary)
        side.addStretch()
        columns.addLayout(side, 3)
        outer.addLayout(columns)
        outer.addStretch()

    def set_task_filter(self, key):
        self._task_filter = key
        self.refresh_tasks()

    def set_task_sort(self, key):
        self._task_sort = key or 'date'
        self.refresh_tasks()

    def shift_task_month(self, step):
        month = self._task_month or self.planner_today().replace(day=1)
        year, number = divmod(month.month - 1 + step, 12)
        self._task_month = month.replace(year=month.year + year, month=number + 1)
        self.refresh_tasks()

    def pick_task_day(self, day):
        self._task_day = None if day is None or day == self._task_day else day
        if day is not None:
            self._task_month = day.replace(day=1)
        self.refresh_tasks()

    def toggle_task_group(self, key):
        if key in self._collapsed:
            self._collapsed.discard(key)
        else:
            self._collapsed.add(key)
        self.refresh_tasks()

    def refresh_tasks(self):
        now, today = datetime.now(), self.planner_today()
        tasks = self.repo.list_tasks()
        summary = task_summary(tasks, today)
        month, year = summary['month'], summary['year_stats']
        parts = [f"{summary['month_name']}: {month['done']} görev bitti"
                 + (f", {month['on_time']} tanesi zamanında" if month['done'] else ''),
                 f"{summary['year']}: {year['done']} görev"]
        if summary['open']:
            parts.append(f"{summary['open']} açık görev" + (f" ({summary['overdue']} geciken)" if summary['overdue'] else ''))
        self.task_summary_label.setText(' · '.join(parts))
        open_today = [t for t in tasks if not t.get('done_at') and date.fromisoformat(t['due_date']) <= today]
        self.tasks_banner.sub_label.setText(f'Bugün {len(open_today)} görevin kaldı.' if open_today else
                                            'Bugün için açık görev yok. Ders, iş ve kişisel işlerin son tarihleri burada.')
        # Haftalık özet: son tarihi bu hafta olan görevlerden kaçı bitti.
        monday = today - timedelta(days=today.weekday())
        week = [t for t in tasks if monday <= date.fromisoformat(t['due_date']) <= monday + timedelta(days=6)]
        finished = sum(1 for t in week if t.get('done_at'))
        share = finished / len(week) if week else 0.0
        self.task_week_ring.set_state(share, f'%{int(round(share * 100))}' if week else '—', '', False, ACCENT)
        self.task_week_label.setText(f'{finished} / {len(week)} görev tamamlandı' if week else 'Bu hafta son tarihli görev yok')
        # Takvim: ayın günleri; görevi olan günlerde türünün renginde nokta.
        month_first = self._task_month or today.replace(day=1)
        self.task_month_label.setText(f'{MONTH_NAMES[month_first.month - 1]} {month_first.year}')
        marks = {}
        for t in tasks:
            if not t.get('done_at'):
                marks.setdefault(date.fromisoformat(t['due_date']), []).append(CATEGORY_COLORS.get(t['category'], '#D5DDEA'))
        self.task_calendar.set_state(month_first, today, marks, self._task_day)
        for key, b in self.task_filter_buttons.items():
            b.setChecked(key == self._task_filter)
        shown = [t for t in tasks if self._task_filter == 'all' or t['category'] == self._task_filter]
        if self._task_day is not None:
            shown = [t for t in shown if date.fromisoformat(t['due_date']) == self._task_day]
            self.task_day_chip.setText(f"{self._task_day:%d.%m.%Y} · yalnız bu gün  ✕")
        self.task_day_chip.setVisible(self._task_day is not None)
        self.clear_layout(self.task_groups)
        groups = group_tasks(shown, now, today)
        order = {'date': None, 'category': lambda t: (t['category'], t['due_date'], t.get('due_time') or ''),
                 'title': lambda t: t['title'].casefold()}[self._task_sort]
        if not tasks:
            self.task_groups.addWidget(label('Henüz görev yok. + Görev ekle ile ödev, teslim ya da toplantı ekleyebilirsin.', 'muted'))
            return
        if not shown:
            self.task_groups.addWidget(label('Bu seçimde görev yok.', 'muted'))
            return
        first = True
        for key, title in GROUP_TITLES:
            items = groups[key]
            if not items:
                continue
            if order:
                items = sorted(items, key=order)
            box = QWidget()
            layout = QVBoxLayout(box)
            layout.setContentsMargins(0, 0 if first else 6, 0, 0)
            layout.setSpacing(2)
            if not first:
                layout.addWidget(line())
            first = False
            head = QHBoxLayout()
            head.setSpacing(10)
            collapsed = key in self._collapsed
            toggle = icon_button('chevron-right' if collapsed else 'chevron-down', 'Grubu aç / kapat',
                                 lambda checked=False, k=key: self.toggle_task_group(k), 30, ACCENT if key != 'overdue' else ROSE)
            head.addWidget(toggle)
            name = label(title, 'cardhead')
            name.setStyleSheet('font-size:20px;font-weight:800;' + (f'color:{ROSE};' if key == 'overdue' else ''))
            head.addWidget(name)
            count = label(str(len(items)), 'count')
            if key == 'overdue':
                count.setStyleSheet(f'color:{ROSE};')
            head.addWidget(count)
            head.addStretch()
            layout.addLayout(head)
            if not collapsed:
                for index, task in enumerate(items[:20] if key == 'done' else items):
                    if index:
                        layout.addWidget(line())
                    layout.addLayout(self.task_row(task, now, today))
                if key == 'done' and len(items) > 20:
                    layout.addWidget(label(f'… ve {len(items) - 20} eski görev', 'muted'))
            self.task_groups.addWidget(box)

    def check_task_reminders(self):
        """Son gün sabahı (08:00'den sonra ilk fırsatta) ve saatli görevlerde 1 saat önce bildirim."""
        now = datetime.now()
        today = now.date()
        try:
            sent = self.repo.get_setting('task_reminders') or {}
        except sqlite3.ProgrammingError:
            return          # veri dosyası kapandı (uygulama kapanırken gecikmeli çağrı): yapacak iş yok
        if not isinstance(sent, dict) or sent.get('date') != today.isoformat():
            sent = {'date': today.isoformat(), 'keys': []}
        keys = set(sent.get('keys', []))
        before = set(keys)
        for task in self.repo.list_tasks():
            if task.get('done_at'):
                continue
            due_day = date.fromisoformat(task['due_date'])
            if due_day == today and now.hour >= 8 and f"{task['id']}:gun" not in keys:
                keys.add(f"{task['id']}:gun")
                self.notify('Bugün son gün', task['title'] + (f" · {task['due_time']}" if task.get('due_time') else ''))
            if task.get('due_time') and timedelta(0) <= task_due(task) - now <= timedelta(hours=1) \
                    and f"{task['id']}:saat" not in keys:
                keys.add(f"{task['id']}:saat")
                self.notify('1 saat kaldı', task['title'])
        if keys != before:
            self.repo.set_setting('task_reminders', {'date': today.isoformat(), 'keys': sorted(keys)})

    # ---- Hedefler: haftalık hedefler ----------------------------------------------------
    def build_habit_manage(self, outer):
        self.habit_title = label('Haftalık hedefler', 'sectiontitle')
        self.habit_title.hide()
        outer.addWidget(self.habit_title)
        self.habit_layout = QGridLayout()
        self.habit_layout.setSpacing(14)
        outer.addLayout(self.habit_layout)

    def refresh_habit_manage(self):
        if not hasattr(self, 'habit_layout'):
            return
        archived = self.archived_cb.isChecked() if hasattr(self, 'archived_cb') else False
        summaries = [s for s in self.habit_summaries(True) if bool(s['archived']) == bool(archived)]
        today = self.planner_today()
        signature = repr([(s['id'], s['name'], s['color'], s['per_week'], s['archived'], s['total'],
                           sorted(s['week']['days'])) for s in summaries]) + today.isoformat()
        if signature == self._signatures.get('habits') and (self.habit_layout.count() or not summaries):
            return
        self._signatures['habits'] = signature
        self.clear_layout(self.habit_layout)
        self.habit_title.setVisible(bool(summaries))
        self.habit_title.setText('Arşivlenen haftalık hedefler' if archived else 'Haftalık hedefler')
        for index, summary in enumerate(summaries):
            self.habit_layout.addWidget(self.habit_panel(summary, today), index, 0)

    def habit_panel(self, s, today):
        frame, layout = panel()
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(icon_box('dumbbell' if s['per_week'] else 'target', s['color'], 48, 26), 0, Qt.AlignmentFlag.AlignVCenter)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(label('HAFTALIK HEDEF', 'eyebrow'))
        name = label(s['name'], 'cardhead')
        name.setWordWrap(True)
        names.addWidget(name)
        names.addWidget(label(f"Haftada {s['per_week']} gün", 'rowhint'))
        if s['archived']:
            names.addWidget(label('Arşivde', 'chip'), 0, Qt.AlignmentFlag.AlignLeft)
        head.addLayout(names, 2)
        head.addWidget(line(True, 70), 0, Qt.AlignmentFlag.AlignVCenter)
        week = s['week']
        middle = QVBoxLayout()
        middle.setSpacing(6)
        top = QHBoxLayout()
        sunday = week['start'] + timedelta(days=6)
        span = (f"{week['start'].day} – {sunday.day} {MONTH_NAMES[sunday.month - 1]}" if week['start'].month == sunday.month
                else f"{week['start'].day} {MONTH_NAMES[week['start'].month - 1]} – {sunday.day} {MONTH_NAMES[sunday.month - 1]}")
        top.addWidget(label(span, 'rowvalue'))
        top.addStretch()
        text, tone = week_state(s)
        count = label(f"{week['count']} / {s['per_week']} gün", 'rowvalue')
        count.setStyleSheet(f"color:{tone if tone != MUTED else '#C3CCD8'};")
        top.addWidget(count)
        middle.addLayout(top)
        dots = WeekDots(s['color'])
        dots.set_state([d.weekday() for d in week['days']], today.weekday(), s['color'])
        middle.addWidget(dots)
        head.addLayout(middle, 4)
        head.addWidget(line(True, 70), 0, Qt.AlignmentFlag.AlignVCenter)
        side = QVBoxLayout()
        side.setSpacing(2)
        side.addStretch()
        left = week['left']
        side.addWidget(label('Hafta tamam' if week['done'] else f'{left} gün kaldı', 'cardhead'))
        hint = label(text if text else ('Bu haftayı tamamlamak için'), 'rowhint')
        hint.setWordWrap(True)
        side.addWidget(hint)
        side.addStretch()
        head.addLayout(side, 2)
        if not s['archived']:
            done = s['today_done']
            act = button('Bugün yapıldı' if done else 'Bugün yaptım',
                         lambda checked=False, h=s['id']: self.toggle_habit_today(h), not done)
            if done:
                act.setObjectName('outline')
            with_icon(act, 'check', '#5FE0C2' if done else '#06231D', 16)
            act.setMinimumHeight(42)
            head.addWidget(act, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(head)
        layout.addWidget(line())
        layout.addWidget(label(f"{s['start']:%d.%m.%Y} başladı · son 5 hafta (güne tıklayıp düzeltebilirsin)", 'muted'))
        # Son 5 hafta: pazartesi–pazar; yapılan günler hedefin renginde.
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(5)
        for column, name_text in enumerate(SHORT):
            head_label = label(name_text, 'rowhint')
            head_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(head_label, 0, column)
        days = self.repo.habit_days(s['id'])
        first = today - timedelta(days=today.weekday()) - timedelta(weeks=4)
        for week in range(5):
            monday = first + timedelta(weeks=week)
            count = 0
            for column in range(7):
                day = monday + timedelta(days=column)
                cell = QPushButton('')
                cell.setFixedSize(26, 26)
                active = s['start'] <= day <= today and not s['archived']
                is_done = day in days
                count += is_done
                color = s['color'] if is_done else ('#3A4658' if s['start'] <= day <= today else '#1A2330')
                edge = '#FFFFFF' if day == today else '#2A3644'
                cell.setStyleSheet(f'QPushButton {{background:{color};border:1px solid {edge};border-radius:6px;padding:0;}}')
                cell.setToolTip(f"{day:%d.%m.%Y} · " + ('yapıldı' if is_done else ('yapılmadı' if active else 'kayıt yok')))
                cell.setAccessibleName(f"{s['name']} {day:%d.%m.%Y} {'yapıldı' if is_done else 'yapılmadı'}")
                cell.setEnabled(active)
                if active:
                    cell.setCursor(Qt.CursorShape.PointingHandCursor)
                    cell.clicked.connect(lambda checked=False, h=s['id'], d=day, v=not is_done: self.mark_habit_day(h, d, v))
                grid.addWidget(cell, week + 1, column)
            mark = label(f"{count}/{s['per_week']}" + (' tamam' if count >= s['per_week'] else ''), 'rowhint')
            if count >= s['per_week']:
                mark.setStyleSheet(f'color:{ACCENT};font-weight:800;')
            grid.addWidget(mark, week + 1, 7)
        grid.setColumnStretch(8, 1)
        layout.addLayout(grid)
        stats = QHBoxLayout()
        stats.setSpacing(18)
        text, tone = week_state(s)
        stats.addLayout(self.stat_box('Bu hafta', f"{s['week']['count']} / {s['per_week']}", tone if tone != MUTED else None))
        stats.addLayout(self.stat_box(f"Bu ay ({s['month']['name']})", f"{s['month']['count']} kez"))
        stats.addLayout(self.stat_box(f"Bu yıl ({s['year']['year']})", f"{s['year']['count']} kez"))
        stats.addLayout(self.stat_box('Seri', f"{s['streak']} hafta"))
        if s['month']['weeks']:
            stats.addLayout(self.stat_box('Bu ay tutan hafta', f"{s['month']['weeks_hit']} / {s['month']['weeks']}"))
        stats.addStretch()
        layout.addLayout(stats)
        history = [f"{m['name']}: {m['count']} kez" + (f" ({m['weeks_hit']}/{m['weeks']} hafta)" if m['weeks'] else '')
                   for m in s['months'][:6]]
        if history:
            past = label(' · '.join(history), 'rowhint')
            past.setWordWrap(True)
            past.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            layout.addWidget(past)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        if s['archived']:
            buttons.addWidget(button('Arşivden Çıkar', lambda checked=False, h=s['id']: self.archive_habit(h, False), True))
        else:
            buttons.addWidget(button('Düzenle', lambda checked=False, h=s['id']: self.edit_habit(h)))
        buttons.addStretch()
        if not s['archived']:
            archive = button('Arşivle', lambda checked=False, h=s['id']: self.archive_habit(h, True))
            archive.setObjectName('ghost')
            buttons.addWidget(archive)
        remove = button('Sil', lambda checked=False, h=s['id']: self.delete_habit(h))
        remove.setObjectName('ghost' if not s['archived'] else 'danger')
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        return frame

    def mark_habit_day(self, habit_id, day, done):
        try:
            self.repo.set_habit_day(habit_id, day, done)
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.refresh_planner)

    def edit_habit(self, habit_id):
        habit = self.repo.get_habit(habit_id)
        if habit and HabitDialog(self.repo, habit, self).exec():
            self._signatures.pop('goals', None)
            self.refresh()

    def archive_habit(self, habit_id, archived):
        habit = self.repo.get_habit(habit_id)
        if habit and (not archived or confirm(self, 'Hedefi Arşivle', f"{habit['name']} arşivlensin mi? Kayıtları korunur.")):
            self.repo.set_habit_archived(habit_id, archived)
            self._signatures.pop('goals', None)
            self.refresh()

    def delete_habit(self, habit_id):
        habit = self.repo.get_habit(habit_id)
        if not habit:
            return
        count = len(self.repo.habit_days(habit_id))
        if not confirm(self, 'Hedefi Sil', f"{habit['name']} ve {count} günlük kaydı kalıcı olarak silinsin mi?\n\n"
                       "Silmeden önce bütün verilerin bir yedeği yedek klasörüne kaydedilir."):
            return
        try:
            safe = ''.join(ch if ch.isalnum() else '-' for ch in habit['name'])[:30].strip('-') or 'hedef'
            self.backups.manual_backup(self.backups.directory / f"silme-oncesi-{safe}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
            self.repo.delete_habit(habit_id)
        except Exception as exc:
            info(self, 'Silinemedi', str(exc))
        self._signatures.pop('goals', None)
        self.refresh()
