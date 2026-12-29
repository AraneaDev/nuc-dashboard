"""
NUC Dashboard - Theme Constants and Style Helpers

Centralized color definitions and style generation functions
to eliminate inline styles throughout the codebase.
"""

# ============================================================================
# Colours from the Aranea desktop theme (AraneaDev/aranea-desktop design/tokens.toml).
# Type sits straight on the wallpaper; mint marks what is active or healthy, violet
# the second line in a chart, amber and red what needs attention.
# ============================================================================

BG = "#06120e"             # Behind everything (darker_background)
BG_DEEP = "#050d0a"        # Behind the backdrop image
SURFACE = "#0b1d17"        # Inputs and placeholders
SHEET = "#122f25"          # Top of the glass that sheets, tiles and toasts are made of
SHEET_LOW = "#081e16"      # and its foot
HIGHLIGHT = "#1d3d33"      # Meter tracks, pressed rows
BORDER = "#2c5245"         # Outlines of inputs
TEXT = "#edf3f6"           # Primary names, values and decisions
LIGHT = "#c7d0db"          # Secondary emphasis
MUTED = "#9aa8b0"          # Labels
SECONDARY = "rgba(237, 243, 246, 0.78)"  # Captions and hints (secondary_opacity)
DIM = "#849a90"            # Tertiary text, axis labels
FAINT = "#6f8a80"          # Hollow marks and disabled controls; not for reading text
MINT = "#3bff9e"           # Active, ready, healthy
VIOLET = "#7a5cff"         # Identity: lines and fills
VIOLET_TEXT = "#b3a1ff"    # Violet readable as text
WARN = "#ffbd2e"           # Needs attention
FAULT = "#ff5f56"          # Broken or critical
FAULT_TEXT = "#ff8a80"     # Red readable as small text
SELECTION = "#245a44"

CUT = 26                   # Corners cut off a sheet: top left and bottom right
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
