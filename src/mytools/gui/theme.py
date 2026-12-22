"""Dark theme for the GUI."""

ACCENT = "#e5322d"
ACCENT_HOVER = "#f2524d"
BG = "#1b1c21"
SURFACE = "#24262c"
SURFACE_2 = "#2c2f36"
BORDER = "#363941"
TEXT = "#ebebee"
MUTED = "#9a9ca5"

QSS = f"""
* {{
    color: {TEXT};
    font-size: 10pt;
}}
QMainWindow, QWidget#Page, QScrollArea, QScrollArea > QWidget > QWidget#Grid {{
    background: {BG};
}}
QFrame#Sidebar {{
    background: #15161a;
    border-right: 1px solid {BORDER};
}}
QLabel#AppTitle {{
    font-size: 17pt;
    font-weight: 700;
    padding: 4px 2px 10px 2px;
}}
QLabel#AppTitle[accent="true"] {{ color: {ACCENT}; }}
QLabel#Muted, QLabel#Version {{ color: {MUTED}; }}
QLabel#PageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#SectionTitle {{ font-size: 11pt; font-weight: 600; color: {MUTED}; padding-top: 6px; }}
QLabel#Warning {{
    background: #3a2a14; color: #ffcf8a; border: 1px solid #6b4a1c;
    border-radius: 8px; padding: 8px 10px;
}}

QPushButton {{
    background: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background: #353841; }}
QPushButton:pressed {{ background: #2a2c33; }}
QPushButton:disabled {{ color: #666; background: {SURFACE}; }}
QPushButton#Primary {{
    background: {ACCENT}; border: none; color: white;
    font-size: 12pt; font-weight: 700; padding: 11px 20px;
}}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: #6b2c2a; color: #d9b3b2; }}
QPushButton#Link {{ background: transparent; border: none; color: {MUTED}; padding: 4px 0; text-align: left; }}
QPushButton#Link:hover {{ color: {TEXT}; }}

QPushButton#Category {{
    background: transparent; border: none; border-radius: 8px;
    text-align: left; padding: 9px 12px; font-size: 10.5pt;
}}
QPushButton#Category:hover {{ background: {SURFACE}; }}
QPushButton#Category:checked {{ background: {SURFACE_2}; color: white; font-weight: 600; }}

QFrame#ToolCard {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#ToolCard:hover {{ background: {SURFACE_2}; border-color: #4a4e58; }}
QLabel#CardTitle {{ font-size: 11pt; font-weight: 600; background: transparent; }}
QLabel#CardDesc {{ color: {MUTED}; font-size: 9pt; background: transparent; }}
QLabel#Badge {{
    border-radius: 9px; color: white; font-weight: 700; font-size: 12pt;
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 6px 8px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT}; outline: none;
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 17px; height: 17px; border-radius: 4px;
    border: 1px solid #555963; background: {SURFACE};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QListWidget {{
    background: {SURFACE};
    border: 2px dashed #3f434c;
    border-radius: 12px;
    padding: 6px;
    outline: none;
}}
QListWidget::item {{ padding: 7px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: #3a2423; color: white; }}
QListWidget::item:hover {{ background: {SURFACE_2}; }}
QListWidget#Results {{ border: 1px solid {BORDER}; }}

QFrame#Panel {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#Panel QLabel {{ background: transparent; }}

QProgressBar {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 7px;
    text-align: center; height: 18px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #41444d; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #555963; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px; }}
QSplitter::handle {{ background: transparent; }}
QDialog {{ background: {BG}; }}
"""
