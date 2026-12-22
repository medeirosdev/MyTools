"""Dark theme for the GUI."""

from ..registry import CATEGORY_COLORS

ACCENT = "#ef4444"
BG = "#141519"
SIDEBAR = "#0f1013"
SURFACE = "#1c1d23"
SURFACE_2 = "#24262d"
SURFACE_3 = "#2c2e36"
BORDER = "#2a2c34"
BORDER_2 = "#383b45"
TEXT = "#ececf1"
MUTED = "#8b8e99"
FAINT = "#5d6069"
SUCCESS = "#22c55e"
DANGER = "#f87171"


def _alpha(hex_color: str, a: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {a})"


def category_qss() -> str:
    """Per-category accents: card hover borders, icon tiles, buttons and progress."""
    out = []
    for cat, c in CATEGORY_COLORS.items():
        out.append(f"""
QFrame#ToolCard[cat="{cat}"]:hover {{ border-color: {_alpha(c, 0.55)}; }}
QLabel#IconTile[cat="{cat}"] {{ background: {_alpha(c, 0.14)}; border: 1px solid {_alpha(c, 0.22)}; }}
QLabel#Chip[cat="{cat}"] {{ color: {c}; background: {_alpha(c, 0.12)}; }}
QWidget#Page[cat="{cat}"] QPushButton#Primary {{ background: {c}; }}
QWidget#Page[cat="{cat}"] QPushButton#Primary:hover {{ background: {_alpha(c, 0.85)}; }}
QWidget#Page[cat="{cat}"] QPushButton#Primary:disabled {{ background: {_alpha(c, 0.25)}; color: {_alpha('#ffffff', 0.45)}; }}
QWidget#Page[cat="{cat}"] QProgressBar::chunk {{ background: {c}; }}
QWidget#Page[cat="{cat}"] QListWidget#Files::item:selected {{ background: {_alpha(c, 0.18)}; }}
QWidget#Page[cat="{cat}"] QLineEdit:focus, QWidget#Page[cat="{cat}"] QSpinBox:focus,
QWidget#Page[cat="{cat}"] QDoubleSpinBox:focus, QWidget#Page[cat="{cat}"] QComboBox:focus {{ border-color: {c}; }}
QWidget#Page[cat="{cat}"] QCheckBox::indicator:checked {{ background: {c}; border-color: {c}; }}
QPushButton#Category[cat="{cat}"]:checked {{ background: {_alpha(c, 0.12)}; }}
""")
    return "".join(out)


QSS = f"""
* {{ color: {TEXT}; font-size: 10pt; }}
QMainWindow, QWidget#Page, QScrollArea, QWidget#Grid {{ background: {BG}; }}
QToolTip {{ background: {SURFACE_3}; color: {TEXT}; border: 1px solid {BORDER_2}; padding: 6px 8px; border-radius: 6px; }}

/* ---------- sidebar ---------- */
QFrame#Sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
QLabel#Brand {{ font-size: 16pt; font-weight: 800; }}
QLabel#SideHeading {{ color: {FAINT}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; padding: 14px 6px 4px 6px; }}
QPushButton#Category {{
    background: transparent; border: none; border-radius: 9px; padding: 0; min-height: 38px; text-align: left;
}}
QPushButton#Category:hover {{ background: {SURFACE}; }}
QPushButton#Category:checked {{ background: {SURFACE_2}; }}
QPushButton#Category QLabel {{ background: transparent; }}
QLabel#CatName {{ font-size: 10.5pt; }}
QPushButton#Category:checked QLabel#CatName {{ font-weight: 700; color: white; }}
QLabel#Count {{
    color: {MUTED}; background: {SURFACE_2}; border-radius: 8px; padding: 1px 7px; font-size: 8.5pt;
}}
QPushButton#Category:checked QLabel#Count {{ background: {SURFACE_3}; color: {TEXT}; }}
QLabel#Footer {{ color: {FAINT}; font-size: 8.5pt; }}

/* ---------- typography ---------- */
QLabel#PageTitle {{ font-size: 20pt; font-weight: 800; }}
QLabel#ToolTitle {{ font-size: 19pt; font-weight: 800; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#SectionTitle {{ font-size: 12pt; font-weight: 700; padding-top: 10px; }}
QLabel#SectionCount {{ color: {FAINT}; font-size: 10pt; padding-top: 10px; }}
QLabel#PanelTitle {{ color: {MUTED}; font-size: 8.5pt; font-weight: 700; letter-spacing: 1px; }}
QLabel#Chip {{ border-radius: 9px; padding: 2px 9px; font-size: 8.5pt; font-weight: 700; }}

/* ---------- cards ---------- */
QFrame#ToolCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#ToolCard:hover {{ background: {SURFACE_2}; }}
QFrame#ToolCard QLabel {{ background: transparent; border: none; }}
QLabel#CardTitle {{ font-size: 11pt; font-weight: 700; }}
QLabel#CardDesc {{ color: {MUTED}; font-size: 9pt; }}
QLabel#IconTile {{ border-radius: 12px; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 8px; padding: 7px 9px;
    selection-background-color: {ACCENT};
}}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: #4a4d58; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit#Search {{ background: {SURFACE}; border-color: {BORDER}; padding: 8px 10px; border-radius: 10px; }}
QLineEdit#Search:focus {{ border-color: {BORDER_2}; background: {SURFACE_2}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{{CHEVRON}}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 8px; padding: 4px;
    selection-background-color: {SURFACE_3}; outline: none;
}}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 5px; border: 1px solid #4a4d58; background: {SURFACE_2};
}}
QCheckBox::indicator:hover {{ border-color: #6a6e7a; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{{CHECK}}"); }}

/* ---------- buttons ---------- */
QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 9px; padding: 7px 13px;
}}
QPushButton:hover {{ background: {SURFACE_3}; border-color: #4a4d58; }}
QPushButton:pressed {{ background: {SURFACE}; }}
QPushButton:disabled {{ color: {FAINT}; }}
QPushButton#Primary {{
    background: {ACCENT}; border: none; color: white; font-size: 12pt; font-weight: 700;
    padding: 13px 20px; border-radius: 11px;
}}
QPushButton#Ghost {{ background: transparent; border: none; color: {MUTED}; padding: 6px 8px; }}
QPushButton#Ghost:hover {{ color: {TEXT}; background: {SURFACE}; }}
QPushButton#IconButton {{ padding: 7px; min-width: 20px; }}
QPushButton#Segment {{
    background: transparent; border: 1px solid {BORDER_2}; border-radius: 7px; padding: 4px 11px; color: {MUTED};
    font-size: 9pt;
}}
QPushButton#Segment:hover {{ color: {TEXT}; }}
QPushButton#Segment:checked {{ background: {SURFACE_3}; color: white; border-color: #4a4d58; font-weight: 700; }}
QPlainTextEdit#PreviewText {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px;
    font-family: monospace; font-size: 9pt;
}}
QSplitter::handle:vertical {{ height: 10px; background: transparent; }}
QPushButton#DropButton {{
    background: {SURFACE_3}; border: 1px solid #4a4d58; font-weight: 700; padding: 10px 22px; border-radius: 10px;
}}
QPushButton#DropButton:hover {{ background: #353844; }}

/* ---------- lists ---------- */
QListWidget#Files {{
    background: {SURFACE}; border: 2px dashed {BORDER_2}; border-radius: 16px; padding: 8px; outline: none;
}}
QListWidget#Files[filled="true"] {{ border-style: solid; border-width: 1px; border-color: {BORDER}; }}
QListWidget#Files[dragging="true"] {{ border-color: #6a6e7a; background: {SURFACE_2}; }}
QListWidget#Files::item {{ padding: 6px; margin: 1px 0; border-radius: 9px; }}
QListWidget#Files::item:hover {{ background: {SURFACE_2}; }}
QListWidget#Files::item:selected {{ background: {SURFACE_3}; color: white; }}
QListWidget#Results {{ background: transparent; border: none; outline: none; }}
QListWidget#Results::item {{ padding: 5px 4px; border-radius: 7px; }}
QListWidget#Results::item:hover {{ background: {SURFACE_2}; }}

/* ---------- panels ---------- */
QFrame#Panel {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#Panel QLabel {{ background: transparent; }}
QFrame#Divider {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#Notice {{ background: rgba(245, 158, 11, 0.10); border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 10px; }}
QFrame#Notice QLabel {{ color: #fcd34d; background: transparent; }}
QFrame#ResultOk {{ background: rgba(34, 197, 94, 0.08); border: 1px solid rgba(34, 197, 94, 0.30); border-radius: 12px; }}
QFrame#ResultErr {{ background: rgba(248, 113, 113, 0.08); border: 1px solid rgba(248, 113, 113, 0.30); border-radius: 12px; }}
QFrame#ResultOk QLabel, QFrame#ResultErr QLabel {{ background: transparent; }}
QLabel#ResultTitle {{ font-weight: 700; font-size: 11pt; }}

QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 3px; }}
QScrollBar::handle:vertical {{ background: #34363f; border-radius: 4px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: #464954; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QScrollBar:horizontal {{ height: 0; }}
QDialog {{ background: {BG}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
""" + category_qss()


def stylesheet() -> str:
    """QSS with icon URLs filled in (tinted copies written to the cache folder)."""
    from ..utils import resource_path, user_cache_dir

    folder = user_cache_dir() / "theme"
    folder.mkdir(parents=True, exist_ok=True)
    urls = {}
    for key, name, color, width in (("CHECK", "check", "#ffffff", "3"), ("CHEVRON", "chevron-down", MUTED, "2")):
        src = resource_path("assets", "icons", f"{name}.svg")
        svg = src.read_text(encoding="utf-8").replace('stroke="currentColor"', f'stroke="{color}"')
        svg = svg.replace('stroke-width="2"', f'stroke-width="{width}"')
        dest = folder / f"{name}.svg"
        dest.write_text(svg, encoding="utf-8")
        urls[key] = dest.as_posix()
    return QSS.replace("{CHECK}", urls["CHECK"]).replace("{CHEVRON}", urls["CHEVRON"])
