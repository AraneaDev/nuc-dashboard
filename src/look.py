"""
Somebody's own background, colours and corners, out of ~/.nuc-dashboard/look.json. It is read when the dashboard starts.

Seven colours can be chosen. All the others belong to one of those, and move along with it: a darker glass, a softer text.
What would make the screen hard to read is left out and named. Nothing here needs Qt, so `nucdash look` works without the dashboard.
"""

import colorsys
import contextlib
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from functools import cached_property

from files import kept, write_private

FILE = kept("look.json")
# What can be chosen, and everything that follows it. The first of each is the one people change
FAMILY = {
    'accent': ("#3bff9e",),
    'second': ("#7a5cff", "#b3a1ff"),
    'ground': ("#06120e", "#050d0a", "#030907"),
    'glass': ("#122f25", "#081e16", "#0b1d17", "#1d3d33", "#2c5245", "#245a44", "#103e2e", "#849a90", "#6f8a80",
              "#10261e", "#0b1b15", "#152b23", "#1f4a38", "#123526", "#17332a", "#173a2e", "#1b4a38", "#1b5a40", "#2a7a57"),     # These on the phone
    'text': ("#edf3f6", "#c7d0db", "#9aa8b0"),
    'warning': ("#ffbd2e",),
    'fault': ("#ff5f56", "#ff8a80", "#2a1a18", "#0d1512", "#2a1513", "#170d0c", "#321a18", "#5a2521"),
}
BASE = {name: colors[0] for name, colors in FAMILY.items()}
SMALL = ("#c7d0db", "#9aa8b0", "#849a90", "#b3a1ff", "#ff8a80")       # Words are written in these
WORDS = {'accent': "what is on, chosen or healthy", 'second': "the other end of a lit edge, second lines in charts", 'ground': "behind everything",
         'glass': "sheets, tiles and messages", 'text': "what you read", 'warning': "needs attention", 'fault': "broken"}
ALERTS = ("#2a1a18", "#0d1512", "#2a1513", "#170d0c", "#321a18", "#5a2521")        # Behind words, so these only take the hue of fault
DARK = {'ground': 0.03, 'glass': 0.06}         # The most light each may give
LIGHT = {'text': 0.5, 'accent': 0.18, 'second': 0.1, 'warning': 0.18, 'fault': 0.18}     # And the least
SEEN = 3                # The least contrast of accent, warning and fault on the glass
MOST_DIM = 0.9
CORNERS = {'top_left': 'cut', 'top_right': 'square', 'bottom_right': 'cut', 'bottom_left': 'square'}       # As it comes, clockwise
SHAPES = ('cut', 'round', 'square')
SIZES = (0.5, 1.5)      # How much smaller or larger corners can be
# That shape in the styles of the phone's page: how much goes off, and the other side of it
SIGNATURE = re.compile(r"polygon\((?P<off>[^;{}]+?) 0, 100% 0, 100% (?P<rest>[^;{}]+?), (?P=rest) 100%, 0 100%, 0 (?P=off)\)(?=;)")
LIT = "left: var(--c); right: 0;"       # There, the line along the top of a sheet
LARGEST = 64_000        # Bytes of look.json
STANDARD = "/assets/img/black-signal.jpg"
USUAL = "black-signal"
# What comes with the dashboard, by the name for look.json: pictures of Aranea Desktop, and ones that are painted (ui/board/scenes.py)
PAINTED = {'plates': "Plates", 'contours': "Contours", 'aurora': "Aurora", 'web': "Web"}
BACKGROUNDS = {USUAL: "Black Signal", 'neural-deck': "Neural Deck", 'silent-vault': "Silent Vault", 'deep-current': "Deep Current",
               'polar-freight': "Polar Freight", 'echo-basin': "Echo Basin", 'glass-tide': "Glass Tide", 'vector-garden': "Vector Garden",
               'quiet-singularity': "Quiet Singularity", 'ghost-weaver': "Ghost Weaver", **PAINTED}
OURS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "backgrounds")
PICTURES = (b"\xff\xd8\xff", b"\x89PNG\r\n", b"RIFF")


def rgb(color: str) -> tuple[int, int, int]:
    """#rrggbb as three numbers."""
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def hexed(red: int, green: int, blue: int) -> str:
    """Three numbers as #rrggbb."""
    return f"#{red:02x}{green:02x}{blue:02x}"


def luminance(color: str) -> float:
    """How much light a colour gives, 0 to 1, as the eye sees it (WCAG)."""
    red, green, blue = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (part / 255 for part in rgb(color)))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """From 1, the same, to 21, black on white. Text needs about 4.5."""
    low, high = sorted((luminance(one), luminance(other)))
    return (high + 0.05) / (low + 0.05)


def _moved(color: str, old: str, new: str, hue_only: bool = False) -> str:
    """The colour that is to new what this one is to old. hue_only keeps how light it is, and never makes it richer."""
    (hue, light, rich), (old_hue, old_light, old_rich), (new_hue, new_light, new_rich) = (
        colorsys.rgb_to_hls(*(v / 255 for v in rgb(c))) for c in (color, old, new))
    light += 0 if hue_only else new_light - old_light
    rich *= min(new_rich / old_rich, 1) if hue_only else new_rich / old_rich
    parts = colorsys.hls_to_rgb((hue + new_hue - old_hue) % 1, min(max(light, 0.01), 1), min(rich, 1))
    return hexed(*(round(v * 255) for v in parts))


def _readable(color: str, glass: str) -> str:
    """The same colour, as much lighter as it takes to read it on the glass."""
    while contrast(color, glass) < 4.5 and color != "#ffffff":
        color = hexed(*(min(255, v + max(1, (255 - v) // 12)) for v in rgb(color)))
    return color


@dataclass(frozen=True)
class Look:
    """How everything looks. Without a file it is the usual one."""

    chosen: dict[str, str] = field(default_factory=dict)        # One of FAMILY, and its colour
    background: str = ""            # The path of a picture, one of PAINTED, or nothing for the usual one
    dim: float = 0.0                # How much darker than it has to be
    corners: dict[str, str] = field(default_factory=dict)       # One of CORNERS, and its shape
    size: float = 1.0               # Of the corners
    wrong: tuple[str, ...] = ()     # What couldn't be used, for a person
    _colors: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        base, chosen = {**BASE, **self.chosen}, {name for name, color in self.chosen.items() if color != BASE[name]}
        for one, other in (('glass', 'ground'), ('ground', 'glass')):       # Together they follow the accent, or the one that was chosen
            if one not in chosen:
                lead = other if other in chosen else 'accent'
                if base[lead] != BASE[lead]:
                    base[one] = _moved(BASE[one], BASE[lead], base[lead], hue_only=True)
        for name, colors in FAMILY.items():
            for color in colors:
                new = color if base[name] == BASE[name] else _moved(color, BASE[name], base[name], hue_only=color in ALERTS)
                if color in SMALL and base != BASE:
                    new = _readable(new, base['glass'])
                self._colors[color] = new
        _ = self.mark       # Of the picture as it is now: one that is changed later only shows after a restart

    @property
    def usual(self) -> bool:
        """Whether nothing is different from how it comes."""
        return (not self.background and not self.dim and self.size == 1 and self.shapes == tuple(CORNERS.values())
                and all(BASE[name] == color for name, color in self.chosen.items()))

    @property
    def own(self) -> bool:
        """Whether the background is somebody's own picture."""
        return bool(self.background) and self.background not in PAINTED and os.path.dirname(self.background) != OURS

    @cached_property
    def shapes(self) -> tuple[str, ...]:
        """What each corner looks like, clockwise from the top left."""
        return tuple({**CORNERS, **self.corners}.values())

    def of(self, color: str) -> str:
        """What one of our own colours has become."""
        return self._colors[color]

    @property
    def ink(self) -> str:
        """Words and signs on the accent."""
        return max((self.of("#06120e"), "#ffffff"), key=lambda color: contrast(color, self.of("#3bff9e")))

    @cached_property
    def mark(self) -> str:
        """Changes with everything that changes the background, so a phone fetches it again."""
        try:
            changed = os.stat(self.background).st_mtime_ns if self.background else 0
        except OSError:
            changed = 0
        return hashlib.sha256(repr((self.background, changed, self.dim, self.of("#3bff9e"), self.of("#050d0a"),
                                    self.of("#7a5cff"), self.shapes, self.size)).encode()).hexdigest()[:12]

    def paint(self, text: str) -> str:
        """A drawing or stylesheet with each of our colours as it has become."""
        return re.sub(r"#[0-9a-f]{6}\b", lambda m: self._colors.get(m[0], m[0]), text)

    def page(self, text: str) -> str:
        """The phone's page, or its manifest, in these colours and with these corners. In the page only the styles: the rest has colours of calendars."""
        if self.usual:
            return text
        styles, end, rest = text.partition("</style>")
        styles = self.paint(styles)

        def shade(found) -> str:
            color = hexed(*(int(v) for v in found.groups()))
            return "rgba({}, {}, {}".format(*rgb(self._colors[color])) if color in self._colors else found[0]
        styles = re.sub(r"rgba\((\d+), (\d+), (\d+)", shade, styles)
        styles = SIGNATURE.sub(lambda m: self._polygon(m['off']), styles)
        ends = ("0" if shape == 'square' else self._off("var(--c)") for shape in self.shapes[:2])
        styles = styles.replace(LIT, "left: {}; right: {};".format(*ends))
        return styles.replace(STANDARD, f"/api/background?{self.mark}") + end + rest

    def _off(self, length: str) -> str:
        """How much of a corner goes off on the phone."""
        return length if self.size == 1 else f"calc(({length}) * {self.size:g})"

    def _polygon(self, length: str) -> str:
        """The shape of a part on the phone. A round corner is a row of short lines, as a style can't mix the two."""
        off, points = self._off(length), []
        sides = ((False, False), (True, False), (True, True), (False, True))        # Whether a corner is at the right, and at the foot
        for n, (shape, (right, foot)) in enumerate(zip(self.shapes, sides, strict=True)):
            steps = {'square': [(0.0, 0.0)], 'cut': [(1.0, 0.0), (0.0, 1.0)],
                     'round': [(1 - math.sin(a), 1 - math.cos(a)) for a in (math.pi / 2 * i / 8 for i in range(9))]}[shape]
            for x, y in steps[::1 if n % 2 else -1]:        # Clockwise, each corner is walked the other way round
                points.append(" ".join(self._from(off, share, far) for share, far in ((x, right), (y, foot))))
        return f"polygon({', '.join(points)})"

    @staticmethod
    def _from(off: str, share: float, far: bool) -> str:
        """A place at this share of a corner, from the near side or the far one."""
        share = round(share, 3)
        if not share:
            return "100%" if far else "0"
        length = off if share == 1 else f"({off}) * {share:g}"
        return f"calc(100% - {length})" if far else length if share == 1 else f"calc({length})"


def _shown(name) -> str:
    """A name out of the file as it can be printed."""
    return str(name)[:60].encode('utf-8', 'replace').decode()


def _color(name: str, value) -> str:
    """The colour as #rrggbb. Raises ValueError, in words, when it can't be used."""
    if name not in FAMILY:
        raise ValueError(f"{_shown(name)} isn't a colour you can set. These are: {', '.join(FAMILY)}.")
    if not isinstance(value, str) or not re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", value):
        raise ValueError(f"{name} has to be a colour like {BASE[name]}.")
    color = value.lower() if len(value) == 7 else "#" + "".join(v * 2 for v in value[1:].lower())
    if luminance(color) > DARK.get(name, 1):
        raise ValueError(f"{name} {color} is too light: text would be hard to read on it.")
    if luminance(color) < LIGHT.get(name, 0):
        raise ValueError(f"{name} {color} is too dark to see on the screen.")
    return color


def read_picture(name, folder: str = ".") -> str:
    """One of ours by its name, or the path of a picture in the dashboard's own folder. Only there: a drive that is off would hold up the start."""
    if isinstance(name, str) and name in BACKGROUNDS:
        return "" if name == USUAL else name if name in PAINTED else os.path.join(OURS, f"{name}.jpg")
    if not isinstance(name, str) or not name or os.path.basename(name) != name or name in ('.', '..'):
        raise ValueError(f"background has to be the name of a picture in {folder}, without a path.")
    path = os.path.join(folder, name)
    if os.path.islink(path):
        raise ValueError(f"The background {_shown(name)} is a link. Copy the picture itself to {folder}.")
    try:
        if not os.path.isfile(path):
            raise ValueError(f"The background {_shown(name)} isn't in {folder}, and isn't the name of one that comes with the dashboard. “nucdash look” lists those.")
        with open(path, 'rb') as f:
            if not f.read(12).startswith(PICTURES):
                raise ValueError(f"The background {_shown(name)} isn't a JPEG, PNG or WebP picture.")
    except OSError:
        raise ValueError(f"The background {_shown(name)} can't be read.") from None
    return path


def _corners(told) -> tuple[dict[str, str], float, list[str]]:
    """Which corners look different, how large they are, and what couldn't be used."""
    if not isinstance(told, dict):
        return {}, 1.0, ["corners has to hold names and shapes between { and }."]
    found, size, wrong = {}, 1.0, []
    for name, value in told.items():
        if name == 'size':
            if type(value) in (int, float) and SIZES[0] <= value <= SIZES[1]:
                size = float(value)
            else:
                wrong.append("The size of corners has to be a number from {} to {}.".format(*SIZES))
        elif name not in CORNERS:
            wrong.append(f"{_shown(name)} isn't a corner. These are: {', '.join(CORNERS)}. And size, for all of them.")
        elif value not in SHAPES:
            wrong.append(f"{name} has to be one of: {', '.join(SHAPES)}.")
        else:
            found[name] = value
    return found, size, wrong


def read(path: str | None = None) -> Look:
    """The look someone chose. What is wrong in the file is left out, and named in `wrong`."""
    path = path or FILE
    try:
        if not os.path.lexists(path):
            return Look()
        if not os.path.isfile(path) or os.path.getsize(path) > LARGEST:       # A pipe would hold up the start for good
            return Look(wrong=("It isn't a file with text, or it is much too large.",))
        with open(path, encoding='utf-8') as f:
            told = json.load(f)
    except (OSError, ValueError, RecursionError) as e:
        where = f" at line {e.lineno}" if isinstance(e, json.JSONDecodeError) else ""
        return Look(wrong=(f"The file can't be read{where}.",))
    if not isinstance(told, dict):
        return Look(wrong=("The file has to hold names and values between { and }.",))
    wrong, chosen, background, dim = [], {}, "", 0.0
    wrong += [f"{_shown(name)} means nothing here. You can set background, dim, colors and corners."
              for name in told if name not in ('background', 'dim', 'colors', 'corners')]
    colors = told.get('colors', {})
    if isinstance(colors, dict):
        for name, value in colors.items():
            try:
                chosen[name] = _color(name, value)
            except ValueError as e:
                wrong.append(str(e))
    else:
        wrong.append("colors has to hold names and colours between { and }.")
    if told.get('background') is not None:
        try:
            background = read_picture(told['background'], os.path.dirname(path))
        except ValueError as e:
            wrong.append(str(e))
    if type(told.get('dim', 0)) in (int, float) and 0 <= told.get('dim', 0) <= MOST_DIM:
        dim = float(told.get('dim', 0))
    else:
        wrong.append(f"dim has to be a number from 0 to {MOST_DIM}.")
    corners, size, odd = _corners(told.get('corners', {}))
    wrong += odd
    found = Look(chosen, background, dim)
    for name in ('accent', 'warning', 'fault'):
        if name in chosen and contrast(found.of(BASE[name]), found.of(BASE['glass'])) < SEEN:
            wrong.append(f"{name} {chosen.pop(name)} is too close to the glass to see on it.")
    return Look(chosen, background, dim, corners, size, tuple(wrong))


def for_backup(told: dict) -> dict:
    """What of a look.json goes in a backup: colours and corners that are right, and the name of the picture, which itself stays behind."""
    dim, colors = told.get('dim', 0), {}
    for name, value in told.get('colors', {}).items():
        with contextlib.suppress(ValueError):
            colors[name] = _color(name, value)
    name = told.get('background')
    picture = {'background': name} if isinstance(name, str) and re.fullmatch(r"\w[\w .()@+-]{0,120}", name) else {}
    corners, size, _ = _corners(told.get('corners', {}))
    corners |= {'size': size} if size != 1 else {}
    shapes = {'corners': corners} if corners else {}
    return {'colors': colors, **picture, **shapes, **({'dim': dim} if type(dim) in (int, float) and 0 < dim <= MOST_DIM else {})}


def main(words: list[str]) -> int:
    """`nucdash look` shows what is used and what is wrong, `nucdash look new` makes a file to change."""
    if words == ['new']:
        if os.path.lexists(FILE):
            print(f"There is already one: {FILE}", file=sys.stderr)
            return 1
        write_private(FILE, {'background': None, 'dim': 0, 'colors': BASE, 'corners': {**CORNERS, 'size': 1}})
        print(f"Made {FILE}\nChange it, then restart the dashboard. Without the file everything looks as it did.")
        return 0
    if words:
        print("Use: nucdash look, or nucdash look new", file=sys.stderr)
        return 1
    found = read()
    print(FILE if os.path.exists(FILE) else "Everything looks as it comes. To change it: nucdash look new")
    print(f"\n{'background':<12}{os.path.basename(found.background) if found.own else os.path.splitext(os.path.basename(found.background))[0] or USUAL}")
    for name, words_for in WORDS.items():
        print(f"{name:<12}{found.of(BASE[name])}  {words_for}")
    print()
    for name, shape in zip(CORNERS, found.shapes, strict=True):
        print(f"{name:<14}{shape}")
    print(f"{'size':<14}{found.size:g}  of all corners")
    print("\nBackgrounds to choose from, by name or with a picture of your own:")
    print(f"  pictures  {', '.join(name for name in BACKGROUNDS if name not in PAINTED)}")
    print(f"  painted in your colours  {', '.join(PAINTED)}")
    for line in found.wrong:
        print(f"\nNot used: {line}")
    return 1 if found.wrong else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
