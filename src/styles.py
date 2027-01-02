"""
The board's stylesheet: the type scale and the stock controls. Buttons, charts
and dialog sheets paint themselves (ui/board/draw.py, ui/board/kit.py).
"""

from look import CORNERS
from theme import (
    BG,
    BG_DEEP,
    BORDER,
    DIM,
    FAULT,
    FONT,
    FONT_MONO,
    HIGHLIGHT,
    LIGHT,
    LOOK,
    MINT,
    MUTED,
    SECONDARY,
    SELECTION,
    SMALL_CUT,
    SURFACE,
    TEXT,
    VIOLET,
    VIOLET_TEXT,
    WARN,
    px,
    rgba,
)

# Mint to violet, the light along a lit edge
EDGE = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {MINT}, stop:1 {VIOLET})"
CONTROL = rgba(MINT, 0.38)  # The outline of whatever takes input


def board_theme() -> str:
    """The stylesheet at the chosen text size."""
    # A stylesheet can't cut a corner, only make it round
    places = (name.replace('_', '-') for name, shape in zip(CORNERS, LOOK.shapes, strict=True) if shape == 'round')
    rounded = "".join(f" border-{place}-radius: {round(SMALL_CUT * LOOK.size)}px;" for place in places)
    return f"""
/* ---------------------------------------------------------------- base */
QMainWindow, QDialog {{ background-color: {BG}; }}

QWidget {{
    font-family: "{FONT}";
    font-size: {px(20)}px;
    color: {TEXT};
}}

QLabel {{ background: transparent; border: none; padding: 0px; }}

/* ------------------------------------------------------ board type scale */
QLabel[role="story"]     {{ font-size: 50px;  font-weight: 700; color: {TEXT}; }}
QLabel[role="figure"]    {{ font-size: 44px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="lead"]      {{ font-size: {px(32)}px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="text"]      {{ font-size: {px(23)}px;  font-weight: 400; color: {LIGHT}; }}
QLabel[role="note"]      {{ font-size: {px(20)}px;  font-weight: 500; color: {SECONDARY}; }}
QLabel[role="hero"]      {{ font-size: 60px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="headline"]  {{ font-size: {px(30)}px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="value"]     {{ font-size: {px(28)}px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="title"]     {{ font-size: {px(25)}px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="section"]   {{ font-size: {px(22)}px;  font-weight: 600; color: {TEXT}; }}
QLabel[role="body"]      {{ font-size: {px(22)}px;  font-weight: 400; color: {TEXT}; }}
QLabel[role="meta"]      {{ font-size: {px(20)}px;  font-weight: 400; color: {SECONDARY}; }}
QLabel[role="label"]     {{ font-size: {px(20)}px;  font-weight: 400; color: {MUTED}; }}
QLabel[role="mono"]      {{ font-family: "{FONT_MONO}"; font-size: {px(19)}px; color: {LIGHT}; }}

QLabel[tone="paper"] {{ color: {TEXT}; }}
QLabel[tone="mist"]  {{ color: {SECONDARY}; }}
QLabel[tone="dim"]   {{ color: {DIM}; }}
QLabel[tone="live"]  {{ color: {MINT}; }}
QLabel[tone="ice"]   {{ color: {VIOLET_TEXT}; }}
QLabel[tone="warn"]  {{ color: {WARN}; }}
QLabel[tone="fault"] {{ color: {FAULT}; }}
QLabel[tone="rise"]  {{ color: {MINT}; }}

/* Dialog sheets paint themselves */
QFrame#Sheet {{ background: transparent; border: none; }}

QWidget#Line {{ border-bottom: 1px solid {rgba(TEXT, 0.12)}; }}

/* Board rows: separated by hairlines; a pressed row takes the lit selection */
QFrame#BoardRow {{
    background: transparent; border: none; border-bottom: 1px solid {rgba(TEXT, 0.14)};
}}
QFrame[pressed="true"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {rgba(MINT, 0.26)},
    stop:1 {rgba(MINT, 0.03)}); }}

/* Buttons paint themselves; this sets their type and size */
QPushButton#BoardButton, QPushButton#Chip {{ background: transparent; border: none; font-size: {px(21)}px; font-weight: 600; }}
QPushButton#BoardButton {{ padding: 0px 20px; }}
QPushButton#Chip {{ padding: 0px 18px; }}

/* ------------------------------------------------------------- scrolling */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 4px; margin: 0; border: none; }}
QScrollBar::handle:vertical {{ background: {BORDER}; min-height: 40px; border-radius: 2px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 4px; margin: 0; border: none; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; min-width: 40px; border-radius: 2px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}

/* ------------------------------------------------------- stock controls */
QTextEdit, QPlainTextEdit {{
    background: {rgba(BG_DEEP, 0.75)}; color: {LIGHT}; border: 1px solid {CONTROL};
    font-family: "{FONT_MONO}"; font-size: {px(19)}px; padding: 10px;{rounded}
    selection-background-color: {SELECTION}; selection-color: {TEXT};
}}
QLineEdit, QSpinBox, QComboBox {{
    background: {rgba(BG_DEEP, 0.75)}; color: {TEXT}; border: 1px solid {CONTROL};
    padding: 4px 12px; min-height: 54px; font-size: {px(22)}px;{rounded}
    selection-background-color: {SELECTION}; selection-color: {TEXT};
}}
QLineEdit:focus, QSpinBox:focus, QTextEdit:focus {{ border-color: {MINT}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; border: none; }}
QSlider {{ min-height: 64px; }}  /* kit.Slider paints it; the handle here is the part you can grab */
QSlider::groove:horizontal {{ height: 4px; background: {HIGHLIGHT}; }}
QSlider::sub-page:horizontal {{ background: {EDGE}; }}
QSlider::handle:horizontal {{ background: {MINT}; width: 40px; height: 40px; margin: -18px 0; border-radius: 20px; }}

"""
