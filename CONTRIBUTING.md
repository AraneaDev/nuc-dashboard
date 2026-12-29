# Contributing

Bug reports, fixes and ideas are welcome. For something large, open an issue first, so nobody works for nothing.

## Getting set up

```bash
git clone https://github.com/AraneaDev/nuc-dashboard.git
cd nuc-dashboard
./install.sh --no-start
venv/bin/pip install -r requirements-dev.txt
cp .githooks/* .git/hooks/
NUCDASH_HOME=/tmp/nucdash NUCDASH_SOCKET=/tmp/nucdash.sock ./run.sh --window
```

The last line opens it in a window, with its own settings. The hooks refuse a commit or push straight to `master`, a style error, and a commit
message that release-please can't read. Copy them; a tracked hook would be missing on every branch from before it existed.

## Working on it

- How the code is put together is in [CLAUDE.md](CLAUDE.md). Read the part about what you change.
- The screen is 8 inches, 1280x720 and touched with a finger: big type, few boxes, buttons of 64 px high, and sheets that fit without
  scrolling, also with Large text. The tests check most of that.
- New behaviour gets a test, and so does every bug.
- Everything public has a docstring: a short plain sentence about what isn't obvious.
- Did the look change? `venv/bin/python scripts/screenshots.py` makes the pictures again from made-up data. Never put pictures of your own
  dashboard in an issue without looking at what is on them.

## Checks

```bash
venv/bin/pytest
venv/bin/ruff check .
node scripts/check-doc-kit.mjs      # The README and the documentation
npm --prefix website ci && npm --prefix website run build
```

Work on a branch and open a pull request. `master` takes nothing else: it needs these checks to pass on Python 3.11, 3.12 and 3.14, a branch
that is up to date, a linear history, and every conversation resolved.

## Commit messages

[Conventional commits](https://www.conventionalcommits.org), because release-please builds the changelog and the next version from them:

```text
feat: add a widget for photos
fix: keep the timer after a restart
docs: say how to pair a phone
```

`feat` and `fix` move the version and show in the changelog. `docs`, `test`, `ci`, `style`, `build` and `chore` don't. A `!` after the type marks a
break. No em dashes. Pull requests are squashed, so the **title** of the pull request is what counts.

## Documentation

The pages are in `docs/`, and `docs/README.md` is the index and the menu of the site. The banner, the top and end of the README and `website/kit/`
come from the [doc-kit](https://ui-kit.aranea.dev/doc-kit) and are not changed here. Write by its [rules](https://ui-kit.aranea.dev/writing).

## Releases

release-please keeps a pull request open with the next version and its changelog. Merging it tags the release, raises `VERSION` in
`src/version.py` and publishes the documentation of that version.

GitHub starts no checks on a pull request that a workflow opened. With the secret `RELEASE_PLEASE_TOKEN`, a personal access token, they start by
themselves. Without it, close that pull request and open it again once.
