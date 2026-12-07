"""Spring Aero presentation, scoped to Workspace; no native blur dependency."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget


STYLE = """
QMainWindow { background: #e5f3f5; }
QDialog { background: #e8f6f1; }
QWidget { color: #193f4b; font-size: 14px; }
QLabel { background: transparent; border: none; }
QLabel#eyebrow { color: #3c6871; font-size: 12px; font-weight: 600; }
QLabel#brand { color: #153d49; font-size: 30px; font-weight: 600; }
QLabel#muted { color: #446671; }
QLabel#section { color: #355e68; font-size: 13px; font-weight: 600; }
QLabel#status {
    color: #195460; background: #e0f4ed; border: 1px solid #b7d8cc;
    border-radius: 14px; padding: 7px 14px; font-size: 13px;
}
QFrame#glass {
    background: qlineargradient(x1:0, y1:0, x2:0.6, y2:1,
        stop:0 rgba(255,255,255,235), stop:1 rgba(247,253,255,215));
    border: 1px solid #ffffff; border-radius: 26px;
}
QLabel#badge {
    color: #65400c; background: #fff1cc; border: 1px solid #ddbc77;
    border-radius: 16px; padding: 12px 16px;
}
QComboBox, QLineEdit, QListWidget {
    color: #193f4b; background: #f7fcfd; border: 1px solid #c5dee3;
    border-radius: 12px; padding: 6px; selection-background-color: #b9e5e1;
}
QListWidget::item { padding: 7px 3px; }
QListWidget::item:selected { background: #d7eee8; color: #153d49; border-radius: 8px; }
QPlainTextEdit, QTextBrowser {
    color: #193f4b; placeholder-text-color: #53717a;
    background: #f7fcfd; border: 1px solid #c5dee3;
    border-radius: 18px; padding: 12px; selection-background-color: #b9e5e1;
    selection-color: #153d49;
}
QPlainTextEdit:focus { border: 2px solid #277888; padding: 11px; }
QFrame#composer { background: #f7fcfd; border: 1px solid #a9ced4; border-radius: 22px; }
QPlainTextEdit#composerInput { background: transparent; border: none; padding: 8px; }
QPlainTextEdit#composerInput:focus { border: 1px solid #277888; border-radius: 12px; padding: 7px; }
QRadioButton { background: transparent; spacing: 6px; color: #355e68; }
QRadioButton:disabled { color: #61777e; }
QRadioButton::indicator { width: 15px; height: 15px; border-radius: 8px; border: 1px solid #80aeb6; background: white; }
QRadioButton::indicator:checked { background: #277888; border: 3px solid #c5e8dc; width: 11px; height: 11px; }
QRadioButton:focus { outline: 1px solid #277888; }
QPushButton#sendMessage { color: white; background: #277888; border-color: #277888; }
QPushButton#sendMessage:hover { background: #1e6371; }
QPushButton#sendMessage:disabled { color: #61777e; background: #edf4f4; border-color: #d4e0e3; }
QPushButton {
    color: #204d59;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #ffffff, stop:0.48 #f4fcff, stop:0.5 #e4f3f7, stop:1 #d3ebf1);
    border: 1px solid #9fc6cf; border-radius: 19px;
    padding: 11px 20px; font-weight: 600;
}
QPushButton:disabled { color: #61777e; background: #edf4f4; border-color: #d4e0e3; }
QPushButton:checked { color: #164b45; background: #c5e8dc; border: 2px solid #57978b; padding: 10px 19px; }
QPushButton:hover { background: #effcf6; border-color: #619d96; }
QPushButton:pressed { background: #cce9e5; }
QPushButton:focus { border: 2px solid #277888; padding: 10px 19px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 5px 0; }
QScrollBar::handle:vertical { background: #a3c9d0; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QTabWidget::pane { border: 1px solid #c5dee3; border-radius: 12px; background: #f7fcfd; }
QTabBar::tab { padding: 8px 14px; background: #e4f3f7; color: #204d59; }
QTabBar::tab:selected { background: #c5e8dc; }
QTreeWidget { background: #f7fcfd; border: 1px solid #c5dee3; border-radius: 12px; }
"""


def readable_font():
    """Prefer Windows' humanist UI typeface, with installed offline fallbacks."""
    available = set(QFontDatabase.families())
    for family in ("Segoe UI Variable Text", "Segoe UI", "Noto Sans", "DejaVu Sans"):
        if family in available:
            return QFont(family, 11)
    return QFontDatabase.systemFont(QFontDatabase.GeneralFont)


class AeroBackground(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, QColor("#e7f6ff"))
        gradient.setColorAt(0.5, QColor("#e8f6f1"))
        gradient.setColorAt(1, QColor("#f6f3db"))
        painter.fillRect(self.rect(), gradient)
        painter.setPen(Qt.NoPen)
        for x, y, radius, colour in (
                (0.94, 0.06, 170, QColor(255, 255, 255, 110)),
                (0.07, 0.95, 200, QColor(189, 227, 240, 80)),
                (0.94, 0.8, 95, QColor(255, 255, 255, 90))):
            painter.setBrush(colour)
            painter.drawEllipse(QRectF(self.width()*x-radius, self.height()*y-radius,
                                      radius*2, radius*2))


class SpringMark(QWidget):
    """A small vector daisy, drawn at device resolution rather than an emoji font."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(58, 58)
        self.setAccessibleName("Spring daisy")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#c8e8df"))
        painter.drawEllipse(QRectF(0, 0, 58, 58))
        painter.translate(29, 29)
        painter.setBrush(QColor("#ffffff"))
        for _ in range(8):
            painter.drawEllipse(QRectF(-5, -22, 10, 18))
            painter.rotate(45)
        painter.setBrush(QColor("#ebc363"))
        painter.drawEllipse(QRectF(-8, -8, 16, 16))
