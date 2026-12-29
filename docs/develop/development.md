# Work on the code

## Run it beside your own dashboard

Two variables keep a second copy away from your settings:

```bash
git clone https://github.com/AraneaDev/nuc-dashboard.git && cd nuc-dashboard
./install.sh --no-start
NUCDASH_HOME=/tmp/nucdash NUCDASH_SOCKET=/tmp/nucdash.sock ./run.sh --window
```

## Test it

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/pytest
venv/bin/ruff check .
```

The tests draw off-screen and use stand-ins for devices, agents and the system. They change nothing on your machine.

## Make the pictures again

```bash
venv/bin/pip install playwright
venv/bin/python scripts/screenshots.py
```

This makes every picture in this manual from made-up data. The phone app needs Chrome and `playwright`; without them you get the pictures of the screen. Name one to make only that: `scripts/screenshots.py home`.

## See the documentation

```bash
npm --prefix website ci
npm --prefix website run dev
```

The build stops at a dead link, and at a page that [the index](../README.md) doesn't list.

## Read more

- [CLAUDE.md](../../CLAUDE.md) describes how the code is put together and why.
- [CONTRIBUTING.md](../../CONTRIBUTING.md) has the rules for a pull request, and how a release comes about.
