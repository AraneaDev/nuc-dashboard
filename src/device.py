"""
What the Remote page knows of a TV or speaker, wherever its sound comes from.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    """A TV or speaker as it was at one moment. Never changed: news about it makes a new one."""

    id: str
    name: str
    model: str = ""
    host: str = ""
    kind: str = ""          # "speaker" for ones without a screen
    online: bool = False
    app: str = ""           # What runs on it, "" when idle
    state: str = ""         # PLAYING, PAUSED, BUFFERING, IDLE or ""
    title: str = ""
    artist: str = ""
    image: str = ""
    volume: int = 0         # Percent
    muted: bool = False
    fixed_volume: bool = False
    can_pause: bool = False
    can_skip: bool = False
    song: int = 0            # Of people's own music (music.py); 0 for anything else
    starting: str = ""       # The station on its way
    tv_remote: bool = False  # Takes an Android TV remote as well

    @property
    def playing(self) -> bool:
        """Also while it fetches the first seconds."""
        return self.state in ("PLAYING", "BUFFERING")

    @property
    def busy(self) -> bool:
        """Whether anything is open on it, playing or not."""
        return bool(self.app)
