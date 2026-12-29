# Changelog

## Unreleased
- Installing and updating take one line, which also fetches the program.

## 1.0.0

The first version meant for other people's machines.

### New
- `install.sh` installs everything for one user, brings an installed version up to date, and can take it out again.
- The first start shows how to get around, what this machine offers, and asks where the weather is for. `nucdash checkup` shows the same.
- Choose a place by its name, on Home or in Settings, and Fahrenheit and miles for who wants those.
- Markets shows the coins you follow, by name or ticker, instead of three fixed ones.
- Screens of another size: everything is drawn larger or smaller to fill them.
- `./run.sh --window` opens it in a window, to try it on a desktop. `NUCDASH_HOME` gives it another folder for its data.
- Radio stations are a list you can touch: search a public one by name or kind of music, add an address, or remove some.
- The dashboard finds Claude Code, Codex and Antigravity while it runs, and says what each still misses.
- What is left of the AI agents' limits also shows on the phone.

### Changed
- Settings moved from `config.json` in the program's folder to `~/.nuc-dashboard/config.json`. An existing file is copied there once.
- Only services that are installed are watched, unless you list others yourself. The database counts only where there is one.
- Docker may start after the dashboard, or be installed later.
- Restarting the network works with NetworkManager and systemd-networkd too.
- Lines that say the same stand together on the Logs page.

### For who ran it before 1.0
Run `./install.sh` once: it renews the systemd service. Your settings, history and paired phones stay.
