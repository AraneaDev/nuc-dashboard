"""
Everything one can hear: TVs and speakers, people's own music, and the voice. Hearing what somebody says belongs to it.
"""



from pagebook import Refused
from voices import choices

from .topic import Topic

REMOTE_ACTIONS = ('play-pause', 'next', 'previous', 'stop', 'volume', 'station')


class Sound(Topic):
    """Everything one can hear."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('change', "remote <device> <play-pause|next|previous|stop|volume|station> [value...]",
             "Control a TV or speaker; volume takes 0 to 100, station a name from “show remote”", self._remote),
            ('read', "voice", "How the voice stands, and the ones to choose from", self._voice),
            ('change', "voice test", "Let the chosen voice say something", self._voice_test),
            ('act', "voice install", "Download what the chosen voice needs", self._voice_install),
            ('read', "hearing", "Whether phones can talk to the dashboard", self._hearing),
            ('act', "hearing install", "Download what it takes to understand speech", self._hearing_install),
            ('read', "music", "Your own music: how many songs there are, and where they come from", self._music),
            ('read', "music find <words...>", "Look for artists, albums and songs", self._music_find),
            ('change', "music play <words...>", "Play an artist, an album or a song on this machine's speaker", self._music_play),
            ('change', "music shuffle [words...]", "The same in any order; without words, everything", self._music_shuffle),
            ('change', "music look", "Look for new music in the folders now", self._music_look),
        ]

    def _remote(self, device, action, *value):
        state, value = self._state()['remote'], " ".join(value)
        found = next((d for d in state['devices'] if device.lower() in (d['name'].lower(), d['id'].lower())), None)
        if not found:
            names = ", ".join(f"“{d['name']}”" for d in state['devices'])
            raise Refused(f"There is no “{device}” that is on. " + (f"There is {names}." if names else "Nothing is on now."))
        if action not in REMOTE_ACTIONS:
            raise Refused("Choose play-pause, next, previous, stop, volume or station.")
        if action == 'volume' and not (value.isascii() and value.isdigit() and int(value) <= 100):
            raise Refused("Give a volume from 0 to 100.")
        if action == 'station':
            names = {s['name'].lower(): s['name'] for s in state['stations']}
            if value.lower() not in names:
                raise Refused(f"There is no station “{value}”. Choose from {', '.join(names.values())}.")
            value = names[value.lower()]
        self._app.control_device(found['id'], action, value)
        return f"{found['name']}: {action} {value}".rstrip(), None

    def _voice(self):
        voice = self._app.voice
        engine = voice.chosen.engine
        names = choices(engine, voice.folder)
        text = [voice.state] + ([f"Voices of {engine}: {', '.join(names)}"] if names else [])
        return "\n".join(text), {'state': voice.state, 'ready': voice.ready, 'engine': engine, 'voice': voice.chosen.voice, 'voices': names}

    def _voice_test(self):
        if not self._app.voice.ready:
            raise Refused("The voice isn't there yet. “nucdash voice install” downloads it.")
        self._app.voice.sample()
        return "Listen…", None

    def _voice_install(self):
        self._app.voice.install()
        return "Downloading. That can take some minutes; “nucdash voice” says how it stands.", None

    def _hearing(self):
        hearing = self._app.hearing
        return hearing.state, {'state': hearing.state, 'ready': hearing.ready, 'enabled': hearing.enabled}

    def _hearing_install(self):
        self._app.hearing.install()
        return "Downloading. That can take some minutes; “nucdash hearing” says how it stands.", None

    def _music_there(self):
        library = self._app.library
        if not library.enabled:
            raise Refused("Your own music is off. Turn it on in Settings, Music, or with “nucdash set music.enabled on”"
                          + ("." if library.shelves else ", and give it a folder there or with “set music.folders”."))
        return library

    def _music(self):
        library = self._app.library
        text = [library.state] + [f"{name}: {path}" for name, path in library.shelves]
        return "\n".join(text), {'state': library.state, 'songs': library.count, 'enabled': library.enabled, 'folders': [n for n, _ in library.shelves]}

    def _music_find(self, *words):
        rows = self._music_there().browse(('search', " ".join(words))).rows
        if not rows:
            raise Refused(f"There is nothing like “{' '.join(words)}”.")
        return "\n".join(f"{r.name} ({r.note})" if r.note else r.name for r in rows[:30]), [{'name': r.name, 'about': r.note} for r in rows[:30]]

    def _music_play(self, *words, shuffle=False):
        library, words = self._music_there(), " ".join(words)
        name = library.match(words)[0] if words else "everything"
        count = self._app.play_music(('search', words) if words else (), 0, shuffle)
        if not count:
            raise Refused(f"There is nothing like “{words}”." if words else "There is no music yet.")
        return f"{'Shuffling' if shuffle else 'Playing'} {name}" + (f", {count:,} songs" if count > 1 else ""), None

    def _music_shuffle(self, *words):
        return self._music_play(*words, shuffle=True)

    def _music_look(self):
        self._music_there().look()
        return "Looking. “nucdash music” says how it stands.", None
