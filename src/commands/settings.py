"""
Settings by their name, with the same limits as on the Settings sheet.
"""

from options import OPTIONS, option, value_of, value_text

from .topic import Topic


class Settings(Topic):
    """Reading and changing them."""

    def rows(self) -> list[tuple]:
        """See Topic."""
        return [
            ('read', "get [setting]", "All settings, or one", self._get),
            ('change', "set <setting> <value...>", "Change a setting", self._set),
            ('change', "reset <setting>", "Back to the standard value", self._reset),
        ]

    def _get(self, key=None):
        if key:
            value = value_of(self._config, key)
            return "\n".join(value) if option(key).line else value_text(value), value
        values = {k: value_of(self._config, k) for k in OPTIONS}
        lines = [f"{k:<34}{f'{len(v)} lines' if OPTIONS[k].line else value_text(v) or '–':<34}{OPTIONS[k].about}, {OPTIONS[k].limits}"
                 for k, v in values.items()]
        return "\n".join(lines), {k: {'value': v, 'about': OPTIONS[k].about, 'limits': OPTIONS[k].limits}
                                  for k, v in values.items()}

    def _set(self, key, *words):
        value = option(key).read(list(words))
        shown = f"{len(value)} lines" if option(key).line else value_text(value)
        return self._change(f"{key} is {shown}", lambda: self._config.set_nested(*key.split("."), value=value))

    def _reset(self, key):
        usual = option(key).usual
        section, name = key.split(".")
        # A list isn't written down, so the standard one can improve with the dashboard
        return self._change(f"{key} is back to the standard" + ("" if isinstance(usual, list) else f": {value_text(usual)}"),
                            lambda: self._config.put_back(section, name, None if isinstance(usual, list) else usual))
