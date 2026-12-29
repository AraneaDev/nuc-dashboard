# Contributing

Bug reports, fixes and ideas are welcome. For something large, open an issue first, so nobody works for nothing.

```bash
python3 -m venv venv
venv/bin/pip install -r requirements-dev.txt
NUCDASH_HOME=/tmp/nucdash ./run.sh --window     # In a window, with its own settings
venv/bin/pytest                                 # Draws off-screen, touches nothing of your machine
venv/bin/ruff check .
```

- How the code is put together is in [CLAUDE.md](CLAUDE.md). Read the part about what you change.
- The screen is 8 inches, 1280x720 and touched with a finger: big type, few boxes, buttons of 64 px high, and sheets that fit without
  scrolling, also with Large text. The tests check most of that.
- New behaviour gets a test, and so does every bug.
- Everything public has a docstring: a short plain sentence about what isn't obvious.
- Did the look change? `venv/bin/python scripts/screenshots.py` makes the pictures in `docs/` again from made-up figures. Never put pictures of
  your own dashboard in an issue without looking at what is on them.
