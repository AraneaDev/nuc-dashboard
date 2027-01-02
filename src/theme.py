"""
The colours, fonts and sizes of everything on the screen. Someone can have colours and corners of their own: look.py reads which.
"""

import look

# ============================================================================
# Colours from the Aranea desktop theme (AraneaDev/aranea-desktop design/tokens.toml).
# Type sits straight on the wallpaper; mint marks what is active or healthy, violet
# the second line in a chart, amber and red what needs attention. The names say what
# they are as the dashboard comes; a new colour also goes in look.FAMILY.
# ============================================================================

LOOK = look.read()


def rgba(color: str, strength: float) -> str:
    """A colour at this strength, for a stylesheet."""
    return "rgba({}, {}, {}, {})".format(*look.rgb(color), strength)


BG = LOOK.of("#06120e")           # Behind everything (darker_background)
BG_DEEP = LOOK.of("#050d0a")      # Behind the backdrop image
SURFACE = LOOK.of("#0b1d17")      # Inputs and placeholders
SHEET = LOOK.of("#122f25")        # Top of the glass that sheets, tiles and toasts are made of
SHEET_LOW = LOOK.of("#081e16")    # and its foot
HIGHLIGHT = LOOK.of("#1d3d33")    # Meter tracks, pressed rows
BORDER = LOOK.of("#2c5245")       # Outlines of inputs
TEXT = LOOK.of("#edf3f6")         # Primary names, values and decisions
LIGHT = LOOK.of("#c7d0db")        # Secondary emphasis
MUTED = LOOK.of("#9aa8b0")        # Labels
SECONDARY = rgba(TEXT, 0.78)      # Captions and hints (secondary_opacity)
DIM = LOOK.of("#849a90")          # Tertiary text, axis labels
FAINT = LOOK.of("#6f8a80")        # Hollow marks and disabled controls; not for reading text
MINT = LOOK.of("#3bff9e")         # Active, ready, healthy
VIOLET = LOOK.of("#7a5cff")       # Identity: lines and fills
VIOLET_TEXT = LOOK.of("#b3a1ff")  # Violet readable as text
WARN = LOOK.of("#ffbd2e")         # Needs attention
FAULT = LOOK.of("#ff5f56")        # Broken or critical
FAULT_TEXT = LOOK.of("#ff8a80")   # Red readable as small text
SELECTION = LOOK.of("#245a44")

ALERT = LOOK.of("#2a1a18")        # Top of the glass of an alert
ALERT_LOW = LOOK.of("#0d1512")    # and its foot
INK = LOOK.ink                    # Type and signs on mint

CUT = 26                   # How much goes off the corners of a sheet; LOOK says which, and how
SMALL_CUT = 11             # The same on buttons and tiles

FONT = "Inter"             # Interface: names, headings, body
FONT_MONO = "JetBrains Mono"  # Logs, addresses and commands

TOUCH = 64                 # The least height of anything you press: 9 mm on the 8" screen
TEXT_SIZES = {'normal': 1.0, 'large': 1.15}
_scale = 1.0


def set_text_size(name: str):
    """name: a key of TEXT_SIZES. Texts that are already on the screen need new styles after this."""
    global _scale
    _scale = TEXT_SIZES.get(name, 1.0)


def px(size: int) -> int:
    """A text size with the chosen "Text size" applied. Display sizes are large enough as they are."""
    return round(size * _scale) if size < 44 else size
