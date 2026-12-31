from __future__ import annotations

import sys
import threading
from collections import deque

import keyring
import keyring.errors
from PySide6.QtCore import QLocale, QObject, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from live_interpreter.engine import (
    LIMIT_PAGE,
    MAC,
    MUTED,
    OWN_VOICE,
    TRANSLATE,
    USAGE,
    Interpreter,
    Listener,
    microphones,
    speakers,
    virtual_mic,
)
from live_interpreter.i18n import LANGUAGES, TEXT, language_name

SERVICE, ACCOUNT = "Canli Ceviri", "gemini"  # entry in Windows Credential Manager or the Mac keychain

# One colour field per voice: yours above, theirs below. They meet at the seam.
MINE, MINE_INK, MINE_SOFT = "#123F42", "#EAF6F2", "#8FC4BB"
THEIRS, THEIRS_INK, THEIRS_SOFT = "#F5C99B", "#3A1F12", "#7A4626"
LIVE = "#FF6B5E"
PROBLEM_ON_MINE, PROBLEM_ON_THEIRS = "#FFB3A8", "#A3170F"
BODY_FONT = "'Helvetica Neue'" if MAC else "'Segoe UI Variable Text', 'Segoe UI'"
HEADLINE_FONT = "'DIN Alternate'" if MAC else "'Bahnschrift'"

STYLE = f"""
* {{ font-family: {BODY_FONT}; font-size: 14px; }}
#mine, #settings {{ background: {MINE}; }}
#theirs {{ background: {THEIRS}; }}
#mine QLabel, #settings QLabel, #settings QCheckBox {{ color: {MINE_INK}; }}
#theirs QLabel, #theirs QCheckBox {{ color: {THEIRS_INK}; }}
#mine QLabel#headline, #theirs QLabel#headline, QComboBox#headline {{
    font-family: {HEADLINE_FONT}; font-size: 27px; font-weight: 600; }}
QComboBox#headline {{ background: transparent; border: none; padding: 0; }}
QComboBox::drop-down {{ width: 0; border: none; }}
QComboBox QAbstractItemView {{ font-size: 15px; background: {MINE_INK}; color: {MINE}; border: none;
    selection-background-color: {MINE}; selection-color: {MINE_INK}; outline: none; padding: 4px; }}
QPlainTextEdit {{ background: transparent; border: none; }}
#mine QPlainTextEdit#small {{ color: {MINE_SOFT}; font-size: 14px; }}
#mine QPlainTextEdit#large {{ color: {MINE_INK}; font-size: 18px; }}
#theirs QPlainTextEdit#large {{ color: {THEIRS_INK}; font-size: 18px; }}
#mine QPlainTextEdit, #settings QLineEdit {{ placeholder-text-color: {MINE_SOFT}; }}
#theirs QPlainTextEdit {{ placeholder-text-color: {THEIRS_SOFT}; }}
#mine QLabel#note, #settings QLabel#note {{ color: {MINE_SOFT}; font-size: 13px; }}
#theirs QLabel#note {{ color: {THEIRS_SOFT}; font-size: 13px; }}
QPushButton {{ border: none; border-radius: 6px; padding: 9px 14px; }}
QPushButton:focus {{ outline: none; }}
#mine QPushButton#go, #settings QPushButton#go {{ background: {MINE_INK}; color: {MINE}; font-weight: 600; padding: 11px 22px; }}
#mine QPushButton#go:hover, #settings QPushButton#go:hover {{ background: white; }}
#mine QPushButton#go[live="true"] {{ background: {LIVE}; color: #2B0A06; }}
#theirs QPushButton#go {{ background: {THEIRS_INK}; color: {THEIRS}; font-weight: 600; padding: 11px 22px; }}
#theirs QPushButton#go:hover {{ background: #55301E; }}
#theirs QPushButton#go[live="true"] {{ background: {LIVE}; color: #2B0A06; }}
#mine QPushButton#go:focus, #settings QPushButton#go:focus {{ border: 2px solid {MINE_SOFT}; padding: 9px 20px; }}
#theirs QPushButton#go:focus {{ border: 2px solid {THEIRS_SOFT}; padding: 9px 20px; }}
#mine QPushButton#mode {{ background: transparent; color: {MINE_SOFT}; padding: 11px 9px; border-radius: 0;
    border-bottom: 2px solid transparent; }}
#mine QPushButton#mode:hover {{ color: {MINE_INK}; }}
#mine QPushButton#mode:checked {{ color: {MINE_INK}; border-bottom: 2px solid {MINE_INK}; }}
#mine QPushButton#mode:focus {{ color: white; }}
QPushButton#quiet {{ background: transparent; color: {MINE_SOFT}; padding: 6px 0; }}
QPushButton#quiet:hover, QPushButton#quiet:focus {{ color: {MINE_INK}; }}
#settings QComboBox, #settings QLineEdit {{ background: #1C5256; color: {MINE_INK}; border: 1px solid transparent;
    border-radius: 6px; padding: 9px 11px; }}
#settings QComboBox:focus, #settings QLineEdit:focus {{ border-color: {MINE_SOFT}; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 2px solid {THEIRS_SOFT}; }}
QCheckBox::indicator:checked {{ background: {THEIRS_INK}; border-color: {THEIRS_INK}; }}
QCheckBox:focus {{ text-decoration: underline; }}
#settings QCheckBox::indicator {{ border-color: {MINE_SOFT}; }}
#settings QCheckBox::indicator:checked {{ background: {MINE_INK}; border-color: {MINE_INK}; }}
QScrollBar:vertical {{ background: transparent; width: 6px; }}
QScrollBar::handle:vertical {{ background: rgba(128,128,128,110); border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
"""


def _system_language() -> str:
    """Display language of the system. The region setting is a different thing and may be English."""
    return "tr" if (QLocale.system().uiLanguages() or [""])[0].startswith("tr") else "en"


class Headline(QComboBox):
    """A language inside a sentence: exactly as wide as the word it shows."""

    def __init__(self) -> None:
        super().__init__(objectName="headline")
        self.view().setMinimumWidth(190)
        self.setCursor(Qt.PointingHandCursor)

    def fit(self) -> None:
        self.ensurePolished()
        text = self.fontMetrics()
        self.setFixedSize(text.horizontalAdvance(self.currentText()) + 2, text.height() + 8)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setPen(QColor(MINE_INK))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.currentText())
        if self.isEnabled():
            active = self.hasFocus() or self.underMouse()
            p.fillRect(0, self.height() - 2, self.width(), 2, QColor(MINE_INK if active else MINE_SOFT))


class Seam(QWidget):
    """The line where the two voices meet: yours rises above it, theirs hangs below it."""

    STEP, BAR = 6, 3

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(84)
        self._mine: deque[float] = deque(maxlen=400)
        self._theirs: deque[float] = deque(maxlen=400)

    def add(self, mine: float, theirs: float) -> None:
        self._mine.appendleft(mine)
        self._theirs.appendleft(theirs)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        middle, reach = self.height() / 2, self.height() / 2 - 6
        p.fillRect(QRectF(0, 0, self.width(), middle), QColor(MINE))
        p.fillRect(QRectF(0, middle, self.width(), middle), QColor(THEIRS))
        p.setPen(Qt.NoPen)
        for levels, colour, up in ((self._mine, MINE_SOFT, True), (self._theirs, THEIRS_INK, False)):
            p.setBrush(QColor(colour))
            for i in range(self.width() // self.STEP + 1):
                level = levels[i] if i < len(levels) else 0.0
                h = max(2.0, min(1.0, level) ** 0.6 * reach)
                x = self.width() - (i + 1) * self.STEP
                p.drawRoundedRect(QRectF(x, middle - h if up else middle, self.BAR, h), 1.5, 1.5)


class Events(QObject):
    status = Signal(str, str)
    cable = Signal(str, str)
    text = Signal(str, str)
    stopped = Signal()
    listen_status = Signal(str, str)
    listen_stopped = Signal()


class Window(QWidget):
    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or QSettings("canli-ceviri", "live-interpreter")
        self.ui = str(self.settings.value("ui", _system_language()))
        self.interpreter: Interpreter | None = None
        self.listener: Listener | None = None
        self._status, self._listen_status = ("off", ""), ("off", "")
        virtual_mic.hide()  # it may still be visible if the last run crashed
        self.cable = virtual_mic.find_cable()
        self._installing = False
        self._saved_key = self._read_key()

        self.events = Events()
        self.events.status.connect(self._on_status)
        self.events.text.connect(self._on_text)
        self.events.cable.connect(self._on_cable)
        self.events.stopped.connect(self._on_stopped)
        self.events.listen_status.connect(self._on_listen_status)
        self.events.listen_stopped.connect(self._on_listen_stopped)

        self.setStyleSheet(STYLE)
        self.setMinimumSize(440, 640)
        self.resize(480, 800)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self._on_top())

        self.pages = QStackedLayout(self)
        main = QWidget()
        column = QVBoxLayout(main)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.seam = Seam()
        column.addWidget(self._build_mine(), 8)
        column.addWidget(self.seam)
        column.addWidget(self._build_theirs(), 5)
        self.pages.addWidget(main)
        self.pages.addWidget(self._build_settings())
        self._retranslate()

        self._meter = QTimer(self, interval=50)
        self._meter.timeout.connect(self._tick)
        self._meter.start()
        self._gauge = QTimer(self, interval=1000)
        self._gauge.timeout.connect(self._show_usage)
        self._gauge.start()
        if not self._key():
            self._open_settings()

    # --- building ---
    @staticmethod
    def _field(name: str) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame(objectName=name)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(26, 20, 26, 14)
        layout.setSpacing(8)
        return frame, layout

    @staticmethod
    def _label(name: str = "", wrap: bool = True) -> QLabel:
        label = QLabel(objectName=name)
        label.setWordWrap(wrap)
        return label

    @staticmethod
    def _transcript(name: str) -> QPlainTextEdit:
        box = QPlainTextEdit(objectName=name, readOnly=True)
        box.document().setDocumentMargin(0)
        box.setMinimumHeight(40)
        return box

    def _language_box(self, setting: str, fallback: str) -> QComboBox:
        box = Headline()
        for code in LANGUAGES:
            box.addItem("", code)
        box.setCurrentIndex(max(0, box.findData(self.settings.value(setting, fallback))))
        box.currentIndexChanged.connect(lambda: self._language_changed(setting, box))
        return box

    def _build_mine(self) -> QFrame:
        frame, layout = self._field("mine")
        layout.setContentsMargins(26, 20, 26, 6)
        self.my_language = self._language_box("my_language", "tr" if self.ui == "tr" else "en")
        self.their_language = self._language_box("their_language", "en" if self.ui == "tr" else "es")
        self.open_settings = QPushButton(objectName="quiet", clicked=self._open_settings)
        self.speak_parts = [self._label("headline", False) for _ in range(4)]

        def sentence(box: QComboBox, before: QLabel, after: QLabel) -> QHBoxLayout:
            row = QHBoxLayout()
            row.setSpacing(0)  # the spaces are part of the words
            for w in (before, box, after):
                row.addWidget(w, 0, Qt.AlignVCenter)
            row.addStretch(1)
            return row

        first = sentence(self.my_language, *self.speak_parts[:2])
        first.addWidget(self.open_settings, 0, Qt.AlignTop)
        layout.addLayout(first)
        layout.addLayout(sentence(self.their_language, *self.speak_parts[2:]))
        self.status = self._label("note")
        layout.addWidget(self.status)
        layout.addSpacing(6)
        self.me, self.sent = self._transcript("small"), self._transcript("large")
        layout.addWidget(self.me, 2)
        layout.addWidget(self.sent, 5)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.go = QPushButton(objectName="go", clicked=self._toggle)
        row.addWidget(self.go)
        row.addStretch(1)
        self.modes = QButtonGroup(self)
        self.mode_buttons = {}
        for mode in (TRANSLATE, OWN_VOICE, MUTED):
            button = QPushButton(objectName="mode", checkable=True, checked=mode == TRANSLATE)
            self.modes.addButton(button)
            self.mode_buttons[mode] = button
            row.addWidget(button)
        self.modes.buttonClicked.connect(self._mode_changed)
        layout.addLayout(row)
        return frame

    def _build_theirs(self) -> QFrame:
        frame, layout = self._field("theirs")
        layout.setContentsMargins(26, 6, 26, 14)
        self.they_speak, self.you_get = self._label("headline", False), self._label("headline", False)
        layout.addWidget(self.they_speak)
        layout.addWidget(self.you_get)
        self.listen_note = self._label("note")
        layout.addWidget(self.listen_note)
        layout.addSpacing(6)
        self.them = self._transcript("large")
        layout.addWidget(self.them, 1)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.listen = QPushButton(objectName="go", clicked=self._toggle_listener)
        self.aloud = QCheckBox(checked=self.settings.value("aloud", "0") == "1")
        self.aloud.toggled.connect(self._aloud_changed)
        row.addWidget(self.listen)
        row.addWidget(self.aloud)
        row.addStretch(1)
        layout.addLayout(row)
        self.usage = self._label("note")
        self.usage.setOpenExternalLinks(True)
        layout.addWidget(self.usage)
        return frame

    def _build_settings(self) -> QFrame:
        frame, layout = self._field("settings")
        layout.setContentsMargins(26, 20, 26, 26)
        self.settings_title = self._label("headline")
        self.settings_title.setStyleSheet(f"font-family: {HEADLINE_FONT}; font-size: 27px; font-weight: 600;")
        layout.addWidget(self.settings_title)
        layout.addSpacing(12)
        self.key_label, self.key_get = self._label(), self._label()
        self.key_get.setOpenExternalLinks(True)
        row = QHBoxLayout()
        row.addWidget(self.key_label)
        row.addStretch(1)
        row.addWidget(self.key_get)
        layout.addLayout(row)
        self.key_box = QLineEdit(echoMode=QLineEdit.Password)
        layout.addWidget(self.key_box)
        self.key_note = self._label("note")
        layout.addWidget(self.key_note)

        def choice(items) -> tuple[QLabel, QComboBox]:
            label, box = self._label(), QComboBox()
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            for data, name in items:
                box.addItem(name, data)
            layout.addSpacing(12)
            layout.addWidget(label)
            layout.addWidget(box)
            return label, box

        self.mic_label, self.mic = choice([(None, ""), *microphones()])
        self.speaker_label, self.speaker = choice([(None, ""), *speakers()])
        self.ui_label, self.ui_box = choice([("tr", "Türkçe"), ("en", "English")])
        for box, name in ((self.mic, "microphone"), (self.speaker, "speaker")):
            box.setCurrentIndex(max(0, box.findText(str(self.settings.value(name, "")))))
        self.ui_box.setCurrentIndex(self.ui_box.findData(self.ui))
        self.ui_box.currentIndexChanged.connect(self._ui_changed)
        layout.addSpacing(16)
        self.on_top = QCheckBox(checked=self._on_top())
        layout.addWidget(self.on_top)
        layout.addStretch(1)
        self.done = QPushButton(objectName="go", clicked=self._close_settings)
        layout.addWidget(self.done, 0, Qt.AlignLeft)
        return frame

    # --- words ---
    def t(self, key: str) -> str:
        return TEXT[self.ui][key]

    def _retranslate(self) -> None:
        self.setWindowTitle(self.t("title"))
        for box in (self.my_language, self.their_language):
            for i in range(box.count()):
                box.setItemText(i, language_name(box.itemData(i), self.ui))
            box.fit()
        words = (*self.t("you_speak"), *self.t("they_hear"))
        for label, word in zip(self.speak_parts, words):
            label.setText(word)
            label.setVisible(bool(word))
        self.they_speak.setText(self.t("they_speak"))
        self.open_settings.setText(self.t("settings"))
        self.settings_title.setText(self.t("settings"))
        self.me.setPlaceholderText(self.t("me_hint"))
        self.sent.setPlaceholderText(self.t("sent_hint"))
        self.them.setPlaceholderText(self.t("them_hint"))
        for mode, button in self.mode_buttons.items():
            button.setText(self.t(mode))
        self.aloud.setText(self.t("aloud"))
        self.key_label.setText(self.t("key_label"))
        self.key_get.setText(self._link(self.t("key_get"), MINE_INK))
        self.key_note.setText(self.t("key_note"))
        self.key_box.setPlaceholderText(self.t("key_saved" if self._key() else "key_paste"))
        self.mic_label.setText(self.t("mic_label"))
        self.speaker_label.setText(self.t("speaker_label"))
        self.ui_label.setText(self.t("ui_label"))
        self.on_top.setText(self.t("on_top"))
        self.done.setText(self.t("done"))
        for box in (self.mic, self.speaker):
            box.setItemText(0, self.t("default_device"))
        self._refresh()
        self._show_usage()

    @staticmethod
    def _link(html: str, colour: str) -> str:
        return html.replace("<a ", f'<a style="color:{colour}" ')

    def _refresh(self) -> None:
        """Everything that depends on what is running right now."""
        name = language_name(self.my_language.currentData(), self.ui)
        self.you_get.setText(self.t("you_hear" if self.aloud.isChecked() else "you_read").format(name))
        for button, running, start, stop in (
            (self.go, self.interpreter, "start", "stop"),
            (self.listen, self.listener, "listen", "listen_stop"),
        ):
            button.setText(self.t(stop if running else start))
            button.setProperty("live", "true" if running else "false")
            button.style().unpolish(button)
            button.style().polish(button)
        if self._needs_cable():
            self.go.setText(self.t("cable_install"))
        for button in self.mode_buttons.values():
            button.setVisible(not self._needs_cable())
        self.go.setEnabled(not self._installing)
        self.listen.setEnabled(not self._installing)
        self.their_language.setEnabled(self.interpreter is None)
        self.my_language.setEnabled(self.interpreter is None and self.listener is None)
        self.open_settings.setEnabled(self.interpreter is None and self.listener is None)

        code, detail = self._status
        if self._needs_cable() and code in ("off", "no_cable"):
            code = "cable_needed"
        if code == "ready":
            code = {OWN_VOICE: "ready_own", MUTED: "ready_muted"}.get(self._mode(), "ready")
            detail = self.cable.microphone if self.cable else ""
        self._show(self.status, code, detail, PROBLEM_ON_MINE)
        code, detail = self._listen_status
        self._show(self.listen_note, "ready_listen" if code == "ready" else code, detail, PROBLEM_ON_THEIRS)

    def _show(self, label: QLabel, code: str, detail: str, problem: str) -> None:
        fine = code in ("off", "connecting", "cable_needed", "cable_installing", "cable_installed") or code.startswith("ready")
        label.setStyleSheet("" if fine else f"color: {problem}; font-weight: 600;")
        label.setText(self.t(code).format(detail))

    def _show_usage(self) -> None:
        percent = USAGE.percent
        self.usage.setStyleSheet(f"color: {PROBLEM_ON_THEIRS}; font-weight: 600;" if percent >= 80 else "")
        self.usage.setText(self._link(self.t("usage").format(percent, LIMIT_PAGE), THEIRS_INK))

    # --- settings ---
    @staticmethod
    def _read_key() -> str:
        try:
            return keyring.get_password(SERVICE, ACCOUNT) or ""
        except keyring.errors.KeyringError:  # the user refused access to the keychain
            return ""

    def _key(self) -> str:
        return self._saved_key

    def _on_top(self) -> bool:
        return str(self.settings.value("on_top", "1")) == "1"

    def _open_settings(self) -> None:
        self.pages.setCurrentIndex(1)
        self.key_box.setFocus()

    def _close_settings(self) -> None:
        key = self.key_box.text().strip()
        if key:
            keyring.set_password(SERVICE, ACCOUNT, key)
            self._saved_key = key
            self.key_box.clear()
            self._status = ("off", "")
        self.settings.setValue("microphone", self.mic.currentText() if self.mic.currentIndex() else "")
        self.settings.setValue("speaker", self.speaker.currentText() if self.speaker.currentIndex() else "")
        if self.on_top.isChecked() != self._on_top():
            self.settings.setValue("on_top", "1" if self.on_top.isChecked() else "0")
            self.setWindowFlag(Qt.WindowStaysOnTopHint, self.on_top.isChecked())
            self.show()
        self.pages.setCurrentIndex(0)
        self._retranslate()

    def _ui_changed(self) -> None:
        self.ui = self.ui_box.currentData()
        self.settings.setValue("ui", self.ui)
        self._retranslate()

    def _language_changed(self, setting: str, box: QComboBox) -> None:
        self.settings.setValue(setting, box.currentData())
        box.fit()
        self._refresh()

    # --- installing the cable (Mac only) ---
    def _needs_cable(self) -> bool:
        return MAC and self.cable is None

    def _install_cable(self) -> None:
        if self.listener:  # the device list cannot be refreshed while it plays
            self.listener.stop()
        self._installing, self._status = True, ("cable_installing", "")
        self._refresh()
        threading.Thread(target=lambda: self.events.cable.emit(*virtual_mic.install_cable()), daemon=True).start()

    def _on_cable(self, code: str, detail: str) -> None:
        self._installing, self._status = False, (code, detail)
        self.cable = virtual_mic.find_cable()
        for box, devices in ((self.mic, microphones()), (self.speaker, speakers())):  # the numbers have changed
            chosen = box.currentText() if box.currentIndex() else ""
            while box.count() > 1:
                box.removeItem(1)
            for index, name in devices:
                box.addItem(name, index)
            box.setCurrentIndex(max(0, box.findText(chosen)) if chosen else 0)
        self._refresh()

    # --- running ---
    def _mode(self) -> str:
        return next(m for m, b in self.mode_buttons.items() if b.isChecked())

    def _mode_changed(self) -> None:
        if self.interpreter:
            self.interpreter.set_mode(self._mode())
        self._refresh()

    def _toggle(self) -> None:
        if self.interpreter:
            self.interpreter.stop()
            return
        if self._needs_cable():
            self._install_cable()
            return
        key = self._key()
        if not key:
            self._status = ("need_key", "")
            self._refresh()
            self._open_settings()
            return
        self.interpreter = Interpreter(
            key, self.their_language.currentData(), self.mic.currentData(),
            status=self.events.status.emit, text=self.events.text.emit, stopped=self.events.stopped.emit,
        )
        self.interpreter.mode = self._mode()
        self.interpreter.start()
        self._refresh()

    def _toggle_listener(self) -> None:
        if self.listener:
            self.listener.stop()
            return
        key = self._key()
        if not key:
            self._listen_status = ("need_key", "")
            self._refresh()
            self._open_settings()
            return
        self.listener = Listener(
            key, self.my_language.currentData(), self.speaker.currentData(), self.aloud.isChecked(),
            status=self.events.listen_status.emit, text=self.events.text.emit,
            stopped=self.events.listen_stopped.emit,
        )
        self.listener.start()
        self._refresh()

    def _aloud_changed(self, on: bool) -> None:
        self.settings.setValue("aloud", "1" if on else "0")
        if self.listener:
            self.listener.set_aloud(on)
        self._refresh()

    def _on_status(self, code: str, detail: str) -> None:
        self._status = (code, detail)
        self._refresh()

    def _on_listen_status(self, code: str, detail: str) -> None:
        self._listen_status = (code, detail)
        self._refresh()

    def _on_stopped(self) -> None:
        self.interpreter = None
        if self._status[0] in ("ready", "connecting"):
            self._status = ("off", "")
        self._refresh()

    def _on_listen_stopped(self) -> None:
        self.listener = None
        if self._listen_status[0] in ("ready", "connecting"):
            self._listen_status = ("off", "")
        self._refresh()

    def _on_text(self, who: str, chunk: str) -> None:
        box = {"me": self.me, "sent": self.sent, "them": self.them}[who]
        cursor = box.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(chunk)
        box.setTextCursor(cursor)
        box.ensureCursorVisible()

    def _tick(self) -> None:
        mine = self.interpreter.level if self.interpreter and self._mode() != MUTED else 0.0
        self.seam.add(mine, self.listener.level if self.listener else 0.0)
        if self.listener:
            self.listener.level *= 0.6  # a silent computer sends nothing, so the last level must fade

    def closeEvent(self, event) -> None:
        for engine in (self.interpreter, self.listener):
            if engine:
                engine.stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    if not MAC:
        app.setFont(QFont("Segoe UI", 10))
    window = Window()
    window.show()
    return app.exec()
