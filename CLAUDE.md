# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

NUC Dashboard is a fullscreen, touch-friendly PyQt6 dashboard for small home servers with a screen, made for an Intel NUC. It monitors system resources, manages Docker containers, displays weather/news/crypto data, and provides system control capabilities.

### Target Display
- **Screen:** 8" touch display
- **Resolution:** 1280x720. Other screens get the same drawing, scaled (`fitting.scale_for`), so everything is laid out for this size
- **Input:** Touch-primary (no keyboard/mouse expected)
- UI elements should be touch-friendly: tap targets are 64 px high (`theme.TOUCH`, about 9 mm on this screen)

## Commands

### Run the application
```bash
./run.sh
# Or manually:
source venv/bin/activate && PYTHONPATH=$PYTHONPATH:$(pwd)/src python3 src/main.py
```

Data goes to `~/.nuc-dashboard`, or to `NUCDASH_HOME`. To try something beside a dashboard that runs, give both that and
`NUCDASH_SOCKET` another place, and add `--window`.

### Run tests and check the style
```bash
source venv/bin/activate
pytest                           # All tests, about 3 minutes
pytest tests/test_logic.py       # One file
ruff check .                     # Rules in pyproject.toml (pip install -r requirements-dev.txt)
```

### Install dependencies
```bash
./install.sh --no-start       # System packages, venv, certificate; without --no-start also the systemd service
```

## Architecture

### Directory Structure
```
src/
├── main.py              # Where the program starts: the log, fonts, and mistakes that may not end it
├── window.py            # DashboardApp: builds the window, starts the rest, hands out each snapshot, night mode
├── fitting.py           # The same drawing on a screen of another size
├── sheets.py            # Sheets (`app.sheets`): opens every sheet, with what it needs
├── actions.py           # Actions (`app.actions`): what someone does to the server, and how it went
├── measures.py          # Measures (`app.measures`): histories for the charts, and the speed test
├── rights.py            # Rights (`app.rights`): what the dashboard may do as root, in the window
├── first_start.py       # FirstStart (`app.first_start`): the first start, and the certificate for phones
├── rotation.py          # Rotation: pages turning by themselves, and a touch that holds one
├── phone_link.py        # PhoneLink: does in the window what phones ask
├── bridge.py            # RemoteBridge between the window and the phone app, and ApiServerThread, which loads that later
├── api_server.py        # PhoneApp: the phone app and its API (FastAPI on 8081)
├── phone_state.py       # build_state(): the snapshot a phone (and an agent) gets
├── workers.py           # AsyncActionWorker and DataLoaderWorker: one job on a thread of its own; and starting an agent's program
├── version.py           # VERSION; what changed is in CHANGELOG.md
├── upgrade.py           # Bringing settings along from before 1.0
├── checkup.py           # What this machine offers, for the first start and `nucdash checkup`
├── files.py             # ~/.nuc-dashboard: kept() and write_private() (0600, swapped in whole)
├── refusal.py           # Refused: saying no in words for people
├── pagelist.py          # The built-in pages, and the layouts, widgets and ready-made pages people can choose from
├── pagebook.py          # PageBook: the pages by id, their order, time and the main page
├── readings.py          # Every figure by a name ("disk /"), from a snapshot; Probes asks programs for the rest
├── views.py             # Views: checking a page described in JSON, giving its blocks a place
├── sandbox.py           # A closed box for one line of shell
├── backup.py            # One file with what people chose: making, reading and restoring it, without Qt
├── backups.py           # Backups: the weekly one, the folder and its password, each on a thread of its own
├── report.py            # A report without anything private in it, without Qt and without the running program
├── permissions.py       # What may run as root: the file for sudo, asking for it with a password, and reading what is allowed
├── approved.py          # Which commands a person said yes to, and which folders one may never read
├── outputs.py           # Outputs: runs those commands, one at a time, and keeps what they said
├── orders.py            # Standing orders: the rule, judging it on a snapshot, and what went off
├── options.py           # Every setting with its limits, for the command line
├── commands/            # Commands: what the dashboard can be told in words
│   ├── core.py          # Commands: the table, running one, what needs a yes, buttons on a view
│   ├── topic.py         # Topic: what the commands about one subject share
│   ├── changes.py       # Changes: remembering what a command changed, and undo
│   ├── pages.py, descriptions.py, watching.py    # Pages and groups, views, standing orders
│   └── assisting.py, settings.py, sound.py, server.py
├── control.py           # The sockets: one for the command line, one for AI agents
├── agents.py            # Claude, Codex and Antigravity: how each is found, run and kept to our commands
├── context.py           # What a page tells an agent when someone asks about it
├── chat.py              # Chat: the conversation, and what waits for a person's yes
├── pairing.py           # Phone pairing: codes, device tokens, limits
├── away.py              # Phones away from home: the WireGuard tunnel, its filter, and the PIN there
├── desk.py              # Desk: the timer and the note, kept in ~/.nuc-dashboard/desk.json
├── calendars.py         # Calendars through private iCal links: CalendarBook, CalendarMonitor
├── photos.py            # The pictures in ~/.nuc-dashboard/photos
├── night.py             # When the screen goes dark (NightWatch)
├── screen_remote.py     # ScreenRemote: the phone as a remote control for the screen, and sharing to it
├── reminders.py         # Reminders: keeping them, being due, appointments ahead
├── moments.py           # Times in words: reading “tomorrow 8:00” and writing it, and when something comes round again
├── wording.py           # Figures and states in words, for the screen and the phones
├── assistant.py         # Assistant: reminders, remarks, the briefing and the dark screen, tied to the window
├── remarks.py           # The rules for what is worth pointing out: each gives a Remark
├── attention.py         # Attention: which of those show, how often, and what people don't want to hear
├── briefing.py          # What the morning briefing says
├── causes.py            # What may explain a problem: the file for an agent, the list it may pick from, and reading its answer
├── finder.py            # Finder: gathers that, asks at most twice, and keeps what was found
├── folders.py           # How large the folders on a full disk are, measured at night
├── errands.py           # Single questions the dashboard asks an agent by itself, without any tool
├── memory.py            # What people asked the assistant to remember
├── cast.py              # CastHub: TVs, Chromecasts and speakers on the network
├── device.py            # Device: what the Media page knows of a TV or speaker
├── speaker.py           # Speaker: radio and people's own music on this machine's own output, in CastHub's list as `here`
├── songs.py             # Song, and what a path and a file tell about it
├── covers.py            # Covers: the pictures of that music, kept small
├── music.py             # Library: people's own music, its index and what stands where in it
├── voice.py             # Voice: what is said aloud, when, and what is made ahead
├── lines.py             # What the voice says in the same words each time
├── voices.py            # The voices to choose from, and downloading one
├── hearing.py           # Hearing: what someone says to a phone as text, by a model on this machine
├── spoken.py            # From a spoken sentence to a command, in English and Dutch, without Qt
├── listener.py          # Listener: carries that out, or hands the sentence to the agent in the chat
├── tvremote.py          # TvRemote: Android TV remote control and its pairing
├── lock.py              # PinStore: the PIN, kept as a hash
├── logic/               # Core business logic
│   ├── system.py        # SystemMonitor, SystemControl (CPU, RAM, disk, processes, pending updates)
│   ├── docker.py        # DockerManager (containers, stats, logs)
│   ├── network.py       # NetworkMonitor (connections, interfaces, ping, services), run_speedtest()
│   ├── probes.py        # Services, sensors, drives and logins, from this machine's programs
│   ├── usage.py         # What is left of the AI agents' limits (UsageMonitor)
│   ├── sites.py         # Are people's websites up? (SiteMonitor)
│   ├── coins.py         # The coins people follow: names, tickers, quotes
│   ├── shelves.py       # A folder with music, as a line in the settings
│   ├── radio.py         # Radio stations: the standard ones and finding others
│   ├── news.py          # News feeds, choosing stories, article text
│   └── external.py      # InfoManager (weather, crypto, FX; news through news.py)
├── config.py            # ConfigManager: config.json, one for the whole program
├── database.py          # DatabaseManager: SQLite, its tables and how long each keeps its rows
├── look.py              # Somebody's own background, colours and corners, out of look.json, without Qt
├── styles.py            # QSS stylesheet (board_theme())
├── theme.py             # Colours, fonts, corner radius, touch size, text size (px())
├── services/
│   ├── data_worker.py       # DataWorker: the loop that collects everything into one snapshot
│   ├── alert_service.py     # Which figures give an alert, and how often
│   ├── external_data.py     # Downloads, each source at its own pace
│   └── history_manager.py   # The live charts' series, and what the database still had of them
└── ui/
    ├── layers.py        # Slab: everything that slides over the pages, and what lies on top of what
    ├── base.py          # TouchDialog, the sheet every dialog is built on
    ├── gestures.py      # TouchRouter: decides what each drag moves
    ├── pager.py         # Pager: the pages, following the finger
    ├── scrolling.py     # Kinetic: scrolling with a flick
    ├── sorting.py       # SortGrid: hold and carry to another place
    ├── shade.py         # The shade under the top edge
    ├── chat.py          # ChatPanel: the assistant, on the right half of the screen
    ├── keyboard.py      # Keyboard and number pad
    ├── lock.py          # Lock screen, PIN pad, ask_pin()
    ├── reminder.py      # The card of a reminder that is due
    ├── pointer.py       # The pointer of a phone used as trackpad
    ├── boot.py          # Start screen
    ├── alerts.py        # AlertOverlay (toasts, in turn) and Notices (past ones)
    ├── board/           # The ten pages and their parts (see below)
    ├── dialogs/         # Modal dialogs; shared parts in parts.py, ConfirmDialog in confirm.py
    └── templates/       # Phone app: mobile.html, sw.js, manifest.json; phone/ has the style and the scripts of that page, by subject
install.sh               # Installs, updates and removes the service; piped from the internet it fetches the program first
scripts/
├── nucdash              # The command line (`scripts/nucdash help`)
├── nucdash-mcp          # The one tool an AI agent gets: it passes commands on
├── speak.py             # Text to sound, in a process with Python packages of its own (voice.py starts it)
├── listen.py            # Sound to text, in a process of its own (hearing.py starts it)
├── screenshots.py       # The pictures in docs/images/, of the screen and the phone, with made-up data
├── check-doc-kit.mjs    # From the doc-kit: is the README whole, and do the texts follow its rules
├── try-permissions.sh   # Tries permissions.py with the real sudo, in throwaway containers
├── compact-db.py        # Back up and thin out the database (dashboard stopped)
└── make-certs.sh        # Local CA and certificate for the phone app
```

### UI Carousel (10 pages, big and calm)
The owner asked for one large main item per page, big type, few or no boxes and details on tap. Type sits
straight on the "Black Signal" wallpaper of their desktop theme
([AraneaDev/aranea-desktop](https://github.com/AraneaDev/aranea-desktop)), whose colours are in `theme.py`:
mint is active or healthy, violet the second chart line, amber and red need attention. The pages themselves have no
panels. Inter everywhere; JetBrains Mono only for logs, addresses, commands, readouts and the name of a sheet.

Everything you press and everything that slides over the pages is "Straylight", the language of that desktop theme
(its `docs/develop/visual-language.md`): green glass with the top left and bottom right corner cut, a mint outline, a
top edge lit from mint to violet, a web in the corner, and a name like `SYSTEM // Processes`. No round corners, unless someone asks for them in `look.json`.

| Page | Module | Content |
|------|--------|---------|
| 0 Home | `home.py` | Giant clock, weather with rain outlook, verdict on the server with four figures (tap to drill in) |
| 1 Media | `remote.py` | Its id is `remote`. What plays on the chosen TV or speaker, large controls, radio stations, TV remote. Only when opened |
| 2 System | `system.py` | CPU, memory, temperature and disk figures, one chart (10 min, 24 h, 7 days), busiest programs |
| 3 Containers | `containers.py` | Two-column list, stopped ones first; a tap opens `ContainerDialog` with Restart / Stop-Start / Logs |
| 4 Network | `network.py` | Down and up figures, traffic chart (same ranges), addresses, speed test |
| 5 Markets | `markets.py` | One large quote with its chart, the quotes to choose from (up to three coins and the euro), a crypto headline |
| 6 News | `news.py` | One story at a time over its full-screen photo, 30 s each, with the next three to tap |
| 7 Logs | `logs.py` | Journal with severity filter, lines alike as one row (`wording.group_logs`). Only when opened |
| 8 AI | `own.py` | What is left of the AI agents' limits, the server and a clock: a page of widgets that can't be changed |
| 9 Calendar | `calendar.py`, painted in `calendar_faces.py` | Today large with a bar of its hours, beside it the coming days on which something begins (empty ones are left out); a button shows a month (up to six ahead) with only dots and lines, and the chosen day written out beside it. The owner found titles in the squares too crowded. A tap on a day opens it. Without a calendar, how to add one |

Controls was a page until 1.6 and is a sheet now (`dialogs/controls.py`, behind the shade): whether updates wait, and seven tiles that each ask first. `pagelist.SHEETS` keeps its name for
`page open controls`, messages and spoken words, so no page or group can be called that. `Sheets.controls` does what got a yes, after the PIN for power.

People can add up to eight pages of their own (`own.py`), each a layout with a widget (`widgets.py`) in every place; the
widgets and layouts are listed in `pagelist.py`. In the pager they come after the built-in ones, whose numbers never
change. `DashboardApp._place_own_pages` rebuilds them when the page book says something else. A new widget is a `Part` that
fits every place of every layout (`test_every_widget_in_every_place`); a tap opens what is behind it, holding it swaps it.
`pagelist.READY` has the ready-made ones that Add page offers (`NewPageDialog`), each drawn as it would look now.

- `board/draw.py` has the painted basics (`cut_path`, `plate`, `paint_glass`, `paint_web`, `Sheet`, `Button`, `Switch`,
  `EmptyState`, `text_font`, `draw_text`), `board/signs.py` the signs, `board/controls.py` `SignButton` and `Tile`; `board/kit.py` adds
  `Figure`, rows, labels and `button()`, `board/charts.py` the charts and meters. System and Network share `board/measured.py`. Use those rather than styling a `QFrame`.
- `wording.py` has everything that turns figures into words (`fmt_bytes`, `stale_note`, `weather_text`), without Qt.
  The phone uses the same ones, so both screens say the same.
- Inter's figures stand in line, which makes its hyphen as wide as a digit. `lbl()` and `draw_text` set a narrow one while painting
  (`draw.typeset`); `text()` stays as it was. On the phone only figures get `tabular-nums`, for the same reason.
- `styles.board_theme()` sets the type scale through `QLabel[role=...]`. Reading text is at least 20 px, and pages
  keep a `SIDE` margin. `FAINT` is too dim for reading text.
- Layouts come from `ui.utils.hbox()` and `vbox()` (the space between, the widget they fill, the edges), text of more lines from `lbl(wrap=True)`.
- Set button heights through `button()`, not with `min-height` in QSS, which overrides them.
- Pages have loading, empty and stale states: `EmptyState`, and `stale_note()` when a source hasn't
  answered for a while.
- Fonts (OFL) are bundled in `src/assets/fonts/` and loaded by `main.load_fonts()`.
- `status.assess()` turns a DataWorker snapshot into the findings on Home and in the bar.
- The phone app (`src/ui/templates/`) mirrors the tokens in the `:root` of `phone/style.css`. `mobile.html` puts the parts together on the server, so a phone still gets one page; tests read it with `phone_page()` of `tests/app.py`. Bump `CACHE_NAME` in `sw.js` when its cached assets change.

### Somebody's own colours and corners
`look.py` reads `~/.nuc-dashboard/look.json` once, when `theme.py` is imported; a change needs a restart. Seven colours can be chosen and the others follow: `look.FAMILY` lists every colour
of ours under the one it belongs to, also those that only the phone uses. So never write a colour of ours in another file: take it from `theme.py` (`rgba()` for a stylesheet), and put a new one in `FAMILY`
(tests check both, also for the phone's page, where the server swaps them in `Look.page`). Names like `MINT` say what a colour is as the dashboard comes. What would be hard to read is refused, and small text is made lighter
until it can be read. A picture lies in `~/.nuc-dashboard` itself, as a drive that is off would hold up the start; `backdrop.artwork` darkens a bright one. Phones get it at `/api/background`, so only paired ones.
What comes with the dashboard is in `look.BACKGROUNDS`: the usual picture, the only one shared with Aranea Desktop on purpose, and `PAINTED` ones, which `board/scenes.py` draws in the chosen colours and corners.
They keep dark at the left and where Home has words (`_quiet`), and take less than 0.3 s. The Photos widget shows them until there are photos.

Each corner can be cut, round or square (`look.CORNERS`), one set for all. `draw.cut_path` is the only place that knows the shape: draw anything with corners through it or `plate`, and a line along the top between `lit_part`.
In `phone/style.css` a shape is written as our usual `polygon(...)`, in the same order as the others; `Look.page` swaps what fits `SIGNATURE`. A stylesheet of Qt can only make corners round (`styles.board_theme`).

### News
`logic/news.py` reads 17 feeds (world, tech and AI only) side by side and keeps the 8 best per topic: recent, with
a picture, at most two per source and no story twice. The topics take turns. Feeds without pictures get the
article's preview picture. `article_text()` fetches the full text when a story is opened; some sites refuse, and
then the reader shows the summary. `news.feeds` in the config holds lines like `tech Wired https://...`; empty
means the standard list.

### Usage of the AI agents
`UsageMonitor` asks each agent's own program every 10 minutes, on a side thread; that costs no tokens and must leave no
files behind. They only give percentages. Antigravity runs in the chat's sandbox, else it looks for its login in the desktop's
keyring. Claude's tokens are counted from its conversations on this machine. A limit that drops under 20 or 5 percent gives
a message once. Tests never run the real programs (`conftest.py`).

### Timer, note and websites
`Desk` holds one timer and one note. A timer survives a restart;
when it is over the message stays until someone touches it, also at night. Widgets get it as `data['desk']`, added in
`update_ui`; the phone gets what is left in seconds, as its clock may differ. `undo` also works for a note (`Undo.back`).
`SiteMonitor` looks at the addresses in `sites.list` every minute on a side thread. A site is down after two misses in a
row; without internet only addresses on the home network are judged, and there the certificate isn't checked.

### Calendar and photos
A private iCal link opens a whole calendar, so links live only in `~/.nuc-dashboard/calendars.json` (0600) and never go to a
phone, an agent, `config.json` or the log: log the kind of an exception, not its text, which holds the link. An agent may
read events only when `CalendarBook.may_read` says so (off by default); `Chat.from_agent` guards `show calendar` and
`looking_at` leaves it out of what a page tells. Anything new that shows events to an agent needs the same check.
`CalendarMonitor` reads from last month to six months ahead (`read_span`), repeats written out, every 10 minutes on a side thread.
`Photos` looks in its folder every 30 seconds. Phones send photos there and can remove only those (`phone-*.jpg`); other files
are somebody's own. Phones get a smaller copy without what the camera wrote in it. `photo_now` picks the same photo everywhere.

### Layers and sheets
Nothing opens a window of its own: sheets, shade, keyboard, toasts, lock, night and start screen are children of the
main window with a `layer` number, and `layers.restack()` keeps them in order. A `Slab` slides in from an edge and
follows the finger; `TouchDialog` is the sheet version, with `exec()`, `accept()` and `reject()` as in a `QDialog`.

Sheets must fit this small screen without scrolling, also with Large text; `test_fits_the_screen_without_scrolling`
checks it. So: the name and the close button share one row (`add_header_button` adds to it), there is no Close button
at the foot (a sheet whose content changes while open calls `refit()`, and `LEAST` keeps a short list from being a strip), tabs stand on a rail at the left (`parts.with_tabs`), content goes side by side, and lists become compact
rows in columns (`parts.line`, `in_columns`). A sheet without a height is as high as its content. Only text of any
length (articles, logs) scrolls; `PageTurner` then shows by itself in the header.

Don't name anything in a subclass like one of Slab's own (`_place`, `_animate`, `_move`, `_landed`, `rest`, `panel`).

Pages and slabs move as pictures of themselves (`utils.picture_of`, not `grab()`, which fills with white), which
keeps a frame under 16 ms. Painted widgets on `charts.Drawing` cache their picture: call `redraw()`, not `update()`.
What goes on by itself paints only its own part (`NavRail.set_progress`, `NextStory.set_progress`), and charts only draw again for other figures.

### Taps and drags
`DashboardApp.eventFilter` hands every press to `TouchRouter`, which decides once what a drag moves: a slab, a list,
the page or something carried. A press that became a drag never counts as a tap. Widgets take part through
attributes: `owns_drag = True` (volume bar, arrow ring, keyboard) keeps drags to itself, `on_hold(point)` answers a
long press. On News only the words open a story, so the photo is free to swipe on.

### Arranging
`SortGrid` holds things that can be carried elsewhere: containers, stations, quotes, pages and the figures on Home.

The phone turns through them in the same order (`shown` in its state).

Pages can stand in groups (`PageBook.groups`, at most four, with `MOST_IN_GROUP` pages each; the bar holds `MOST_IN_BAR` names), which share one name in the bar. Server is the first, with System, Containers, Network, Logs
and AI; it is read from the older `ui.server` until someone changes a group, and then everything goes into `ui.groups`. A page is in one group at most, Home in none, and no page and group share a name.
On a page of a group `NavRail.items` is an arrow back and the names of that group; elsewhere group number k stands there as `GROUP - k`. `PageBook.order` keeps each group together, so a swipe comes past it
in one go, and trouble on one of its pages colours the name. The phone turns through the same order without groups. On screen they are arranged in `dialogs/arrange.py` and `dialogs/groups.py`.

Pages go by id (`news`) in the config, the phone API and the commands; `PageBook` in `pagebook.py` is the only place
that reads or changes their order, time and main page. A page's number is its place in `PageBook.ids` and only counts
inside the running window. Home is always first and always there. Hidden pages can still be opened by a phone or a command.

### Views and readings
A view is an own page with `blocks` in place of a layout. An agent or a person describes it in JSON; `views.check` refuses with every problem at once, `views.kept` writes
down the place each block got, and `board/view.py` (`ViewPage`) draws it. The grid is 6 by 4. The description never says anything about colours, sizes or markup, and
its text is painted, not put in a label that reads markup. What the config holds may make no sense any more: `views.read` then gives a block with `wrong`, never an exception.

A reading is a kind with maybe a name. A new one is a `Kind` in `readings.KINDS`; when it needs a program it also goes in `ASK` and `LOOK`, with its command in `logic/probes.py`:
fixed arguments, no shell, and only names that `look()` found on this machine. `DataWorker` asks only for views that turn by and the one that is open. What stands on a chart and
isn't in `HISTORIES` is kept once a minute in the table `readings`. `views.values` is what an agent hears: no events, and logins only with `assistant.logins`.

A block can also show what a command says that an agent wrote (`command`, `folders`, `every`, `unit`). It runs only after a yes for exactly that `Ask`, kept in
`~/.nuc-dashboard/approved.json` and never in the config. `Outputs` asks `Approvals` again right before each run. The yes comes from `CommandDialog` (a tap on the block) or from
`view allow <page> <mark>`, which has level `act`; the mark stands for what waits, so a view that changed meanwhile gets nothing. `Commands.details` puts the whole command in the
question, and `kit.code()` shows it without the ligatures of JetBrains Mono. `sandbox.run` has bwrap, a seccomp filter that refuses every socket and a systemd scope for memory; where one
of them doesn't work commands aren't offered. systemd-run fills in variables in its arguments, so the command and the folders reach bwrap through open files, never there. Whether something still
lives is asked of the scope, as bwrap ends while what waits for a dead drive goes on. Never add a weaker way. What a command says is private to an agent until the person turns that on, also why it failed, and never goes to
the log, the database or a phone. Nothing looks at a folder on the screen's thread. Tests get a `sandbox.run` that refuses; only `test_sandbox.py` uses the real one.

A standing order (`assistant.orders` in the config) is one reading or approved command, a test (`over`, `under`, `is`, `is not`) and how long it has to be so. `orders.judge` says True,
False, or None when it can't be told: what is gone is no alarm and no end of one, and after a day it says so. `Orders` keeps in `~/.nuc-dashboard/orders.json` what went off, never what
a command said. `Attention.ordered` shows them past the three a day and with remarks off; they are `warn`, never `fault`, as faults go on to an agent. With a command that only the person
may read the remark is `secret`: no agent may hear that it went off, so anything new that shows remarks or past messages to an agent leaves out what is `secret` (`Notice.order`, `brief['secret']`,
`sheet.secret`). Agents add orders at once, and need a yes to change, pause or remove one; an undo that touches them is the person's.

A button holds a command out of `commands.topic.BUTTONS`. `DashboardApp.press` checks it again, and what acts on the server asks with words from `Commands.question`, never with
the button's own title.

### Command line
`scripts/nucdash` sends words to the running dashboard over `~/.nuc-dashboard/control.sock`, which only this user can
open. `Commands` runs them on the screen's thread, saves the config and calls `DashboardApp.apply_settings()`, so a
change shows at once; `undo` takes back only what the command changed. A new setting goes into `options.OPTIONS`, with
the same limits as on the Settings sheet (a test compares them). Each command has a level (`read`, `change`, `act`);
a new one is a line in `rows()` of its `Topic`, with `True` at the end when an agent needs a yes although the level alone doesn't ask for it.
Rebooting, the PIN and pairing are left out on purpose. Tests set `NUCDASH_SOCKET`, so they never reach the real one.

### Assistant
`Chat` runs an agent's program once per message (`agents.py`), resuming its session; the conversation itself lives in
memory. The agent gets one tool, `scripts/nucdash-mcp`, which talks to `agent.sock`. Everything on that socket goes through
`Chat.from_agent`: looking and changing happen at once (with Undo), `Commands.needs_yes()` decides what waits for a
person's yes: level `act`, and lists with web addresses. Never let an agent near `control.sock`, a shell or files: it reads
news and logs that others wrote, and this user has sudo without a password. Claude runs without any built-in tools; Codex
and Antigravity run in `bwrap` with only their own folder. A new agent needs the same proof before it goes in the list.
`agents.look()` says of each whether it is installed, logged in and can be kept in its sandbox, every five minutes and on the "AI agents" sheet
(`DashboardApp.look_for_agents`); `Chat.set_agents` keeps the conversations of one that is gone for a while.
A tap with two fingers opens and closes the chat on any page or sheet, also on the phone (`gestures.TwoFingers`). Then "About
<page>" is chosen: what the page shows (`context.about_page`, or `about()` of a `parts.Readable` sheet) goes along with the
message; "Just chat" sends only the words. Sheets marked `private` (PIN, pairing) and the lock screen keep it closed.
The phone holds the same conversation through `/api/chat`. Tests use a stand-in program and never call a real agent.

### Speaking up by itself
`Assistant` ties four things to the window. Rules decide *when* there is something to say; an agent only writes sentences or looks
for a cause (`Errands`, `Agent.once`): it has no tools, gets everything in the question, and can only choose from what we offer.
What helps is a button for a person.
- `Reminders` stay due until Done or Later; their card lies over the pages and under sheets. Repeats keep their own times.
- `Attention` holds remarks (`filling_disk`, `growing_memory`, …): at most three new ones a day, `mute` and `put_away` by key or by
  kind. A container, service or website that stops is a problem: shown, and looked into.
  A container first has to stay stopped for `SETTLE_S`, and those of builds and jobs (`PASSING`) never count; the problem ends when the container is gone. A new rule is a
  function that gives a `Remark`; with `private=True` when it comes from a calendar. Disks other than `/` go by the room they have left and the pace at which that
  goes (`little_room`, `full_in`, out of the table `disk_room`), not by a percentage: `status.assess` leaves them out, and a red one gives an alert once a day (`Attention.low`).
- `Finder` looks for causes: by itself for problems, a nearly full disk and loud orders (`LOOKS_A_DAY`, `LOOKS_A_KIND`), else on a tap. `causes.case` says per kind what comes first and what else there is;
  a new item is one more on `_Shelf`. The agent answers with numbers and words out of our lists, never a name, path or command that is used. Items run off the screen's thread, and each goes through
  `redact()`; logs also through `without_logins()`. Nothing of a `secret` order, a calendar or a login may be in an item, its title or the alerts. A cause it is sure of goes to `Attention.explain`,
  and ends with its problem; `Remark.cause` is for the screen only, not for the voice, the lock screen or the briefing's question. Nothing of it is written to disk or the log.
- `folders.measure` runs `du` with fixed arguments at the lowest priority, in `DataWorker._measure_folders`. Half a measurement is none: sizes of a drive that went away would look like files that were removed.
- The briefing comes with the first touch between `night.end` and noon. `briefing.question` leaves appointments out unless the
  agent may read them, and sheets that hold any set `tells_events`.
- Logs go through `redact()` before an agent gets them. `Memory` speaks to every agent, so an agent adds to it only with a yes.
These things show on the NUC; phones get no notifications.

### Voice
`Voice` repeats aloud what the screen shows already: reminders, the briefing, a finished timer and urgent alerts (`say(text, kind, at_night)`).
Making a sentence takes as long as saying it on this machine, so nothing that waits for an answer is spoken: the chat was tried and taken out.
What is said in the same words each time stands in `lines.py`; `Voice.keep()` makes those one by one and keeps them in `~/.nuc-dashboard/voice/lines`.
`Assistant._look_at_clock` also has reminders and the briefing made ahead; those stay a day in `voice/said`. Nothing is said when the dashboard or the machine starts, stops or restarts: that was tried and taken out.
A line there is a tuple of ways to say it; `{name}` is `voice.name`. `answer()` acknowledges what a phone asks: only when it is made already, one in 20 seconds, never for volume or page turns. The model runs in `scripts/speak.py`, in a process with a venv of its own that ends when idle: never add its
packages to `requirements.txt`. Files are pinned by sum in `voices.py`. Off by default. What the room may not hear stays out: appointments only with
`voice.appointments` (also through the agent's sentences, `_said_events`), nothing personal over the lock screen. An agent needs a yes for
`commands.core.ASKS`: a speech server gets every sentence. Tests never load a model, download or make a sound (`conftest.py`).

### Talking to it
`Hearing` turns what a phone sends to `/api/hear` into text with Parakeet, in `scripts/listen.py`, a process with a venv of its own under `~/.nuc-dashboard/hearing`;
files are pinned by sum. Off by default. Sound only goes through memory: never write it to a file or the log. `spoken.understand` only answers when it understood the whole
sentence (`fullmatch`, or nothing left over); everything else goes to the agent as a message, with its usual limits. So nothing with level `act` belongs in `spoken.py`, and
`Listener._do` asks `needs_yes` once more. A new sentence goes in both languages, with a line in `test_hearing.py`. The phone sends plain samples, so nothing here decodes files.
A microphone on the machine itself can use the same three parts later.

### Lock
The PIN is optional and lives as a salted hash in `~/.nuc-dashboard/pin.json`. Reboot and shutdown on the screen go
through `ask_pin()`. The phone app has its own pairing and doesn't ask for it.

### Page turning
Pages turn by themselves (`Rotation.turn`, `PageBook.following`), each with its own time; Media and
Logs only show when opened unless someone gives them one. A group gets one turn, for its first page with a time; the usual time of its others is 0
(`PageBook.usual_seconds`), and the bar doesn't go into a group by itself (`NavRail.set_current(by_itself)`). The dashboard starts with the main page and returns to it when a
hold ends, and with `between` on also between all other pages. Any touch, or a page chosen
on the phone, holds the page for `hold_minutes`; a story someone taps is held as long. The shade can pause it for good. The kiosk never opens
other programs: there is no way back from them.

### Media page
`CastHub` finds cast devices by their own announcements (mDNS) and holds a connection to each; a device shows
while that connection stands, so it appears when it turns on. Library callbacks come from other threads: they only
replace a frozen `Device` and emit `changed`, and commands run one by one on the hub's own thread. `Speaker` (`speaker.py`) plays radio on this machine
itself with Qt's player, on the screen's thread; `CastHub` passes on what is asked of `HERE`. Qt says a dead stream still plays, so only a
position that moves counts. `TvRemote` speaks
Google's TV remote protocol; the TV shows a six-character code once, and the certificate stays in
`~/.nuc-dashboard/tv-*.pem`. Radio starts on its own
thread (`_start_station`): an idle TV refuses the first request to open its player, so it is asked again after a
pause; `Device.starting` shows meanwhile and `failed` puts a message on screen. The page's painted controls are in
`board/controls.py`, the TV remote in `board/tvpanel.py`, station logos in `logic/radio.py`. Stations are chosen on Settings' Music tab: `StationDialog` searches radio-browser.info
and keeps only what every cast device plays. An untouched list is saved as empty, so it improves with the dashboard. The phone has the same
page through `/api/remote/{device}/{action}`. Tests never touch real devices; don't start or change anything on them without asking.

### People's own music
`Library` (`music.py`) keeps an index of the folders in `music.folders` in `~/.nuc-dashboard/music.db`; off by default. File names come first, so there is something to
choose within a minute; what the files say follows one by one on its own thread. New songs are looked for at night, or with `look()`. A folder that is gone or suddenly empty
is a drive that is off: the index stays. Nothing ever writes in those folders. The screen, the phone (`/api/music`) and the commands walk through the same places,
tuples such as `('album', band, album)`: `browse(place)` gives the lines, `queue(place, song, shuffle)` what plays. A folder with a folder per song is one flat list.
`Shelves` (`board/shelves.py`) paints its lines, as there can be thousands. Never open one of these files on the screen's thread: a drive that is off holds it up for a minute, so
`Speaker._reach` tries each file on a side thread before Qt gets it. Phones get names, notes and covers, never a path. FFmpeg's chatter about each file is silenced (`speaker.hush`).

### Night mode
Between `night.start` and `night.end` the screen goes dark after `night.idle_minutes` without a touch
(`night.NightWatch` decides). `board/night.py` draws a dim, slowly moving clock with `NightNews` under it: the verdict, the figures of
Home, due reminders and what went wrong and is over. Urgent alerts and reminders light it up for a moment (`flare`). A touch wakes it
and opens the page of what is wrong. Over the lock screen it shows nothing personal.

### Backup
`backup.py` makes a zip of what stands in `OPEN` and `SECRET`, and nothing else. What is secret goes along only behind a password, sealed in one part; logins inside addresses in the
settings count as secret. A new file in `~/.nuc-dashboard` needs a decision: a name in one of those lists with a shape in `_shaped`, or staying out (keys for the tunnel, approvals, what the
assistant said). A new setting that isn't in `OPTIONS` needs a line in `SHAPES`, or a restore drops it. Reading trusts nothing in the file. Restoring is put ready in `restore/` and `bring_back()`
moves it in place at the next start, before anything is loaded; what was there goes to `before-restore/`. `Backups` keeps the folder, the weekly switch and the key that comes out of the password
in `backup.json`, outside the settings, as a restore replaces those, and four signs that tell this machine's files from those of another with the same name. The folder may be on a machine that is off: never touch it on the screen's thread, never make it, and refuse the empty
place of a drive that isn't there (`mount`). An agent can't make a backup or restore one, not even with a yes (`Chat.from_agent`).

### Reporting a problem
`report.py` only lets in what it knows: it reads the texts of every `logger.*` call out of the source with `ast`, and a line of the log counts when it fits one. What was filled in becomes `‹1›`, apart
from small numbers, known exceptions and the system's own words for an error. Never add a text there that comes from outside; anything new comes out of a fixed set. So keep names out of the fixed part
of a log message, and give a message fixed words (`logger.info(text)`, `logger.log` and texts joined with `+` can't be known). It imports nothing heavy at the top, as it also has to work with a broken installation, and each part may fail by
itself. `scripts/nucdash report` runs that file and never the socket. `main.stay_up` tells the window about a mistake (`WHO_TELLS`), once an hour. Nothing is ever sent.

### What may run as root
`permissions.py` has the kinds (`power`, `updates`, `services`, `drives`, `docker`) and the whole commands of each. `PermissionsDialog` gives and takes them with the
user's password, which goes only to the input of one `sudo -S` and never into a log, an argument, a file or the text of an exception. A fixed script then writes
`/etc/sudoers.d/nuc-dashboard` and has `visudo` check it. No wildcards, and a name only when `NAME` fits it. Something new that runs as root needs a place in `commands()`, asks
`permissions.allowed()` right before, and runs with `sudo -n`; its button asks `Rights.allowed(kind)`. The sheet shows every name that goes in: an agent can suggest
what is watched. What is allowed comes from the list of `sudo -n -l`, where the last rule that fits decides: with a command behind it,
it also says yes to what still asks for a password. Tests never run `sudo`; `scripts/try-permissions.sh` tries the real one in containers, also Ubuntu's own (`sudo-rs`). Away from home needs full sudo.

### Other people's machines
Nothing may be taken for granted: `permissions.look`, `network.is_installed`, `DockerManager` (asks again every minute) and `agents.look`
find out what there is, and the page says what is missing. There is no place until someone chooses one (`external.place_of`); `PlaceDialog` finds it.
`SetupDialog` (`dialogs/setup.py`) is the first start: a `Step` per question (`setup_steps.py`), which gets everything through `Offers` and never knows the window.
What someone chooses counts at once. `ui.setup` is the step they are at, `ui.welcomed` that it is over; a new step fits the sheet in both text sizes. Weather comes in the units of `location.units`: use `wording.wind_text` and `wording.freezing`
rather than a unit or a number of degrees. Coins go through `logic/coins.py`, never by a fixed name. No name, address or place of our own in the code.

### Phone access
`bridge.ApiServerThread` loads `api_server.py` only once the screen stands there, as FastAPI takes longer to load than all the rest; packages few people need are imported
where they are used (`test_what_takes_long_to_load_waits_until_it_is_needed`).
The server needs the certificate from `scripts/make-certs.sh`; without one, or with its port taken, it logs why and the dashboard goes
on. Nothing may leave `ApiServerThread.run`: an exception that leaves a QThread ends the whole program.
Every phone pairs once: it asks for a code, the code appears on the NUC's screen, and the phone gets a
long-lived cookie. All of `/api/` except pairing answers 401 without it. Paired phones are listed, and can
be removed, in Settings.

Away from home a phone comes in through WireGuard (`away.py`), never straight to 8081: don't forward that port. The tunnel is
`wg-quick@nucdash0`, turned on in Settings, Phones; both `ufw` and `firewalld` run here and both have to open its UDP port. An nftables
filter in front of Docker's rules lets tunnel addresses (10.86.53.x) reach 8081 on this machine and nothing else; systemd loads it before the
tunnel, as AppArmor keeps `wg-quick` and `wg` from most files. The kept file (`~/.nuc-dashboard/away.json`) holds this machine's key; a
phone's own key is only in the code it scans. `Away.lets_in` ties a phone's pairing to its own tunnel address. Whatever interrupts the
server calls `PhoneApp._needs_pin`, also a yes to an agent and a tap of the trackpad: a new route that does so needs it too, and a
place in `test_away.INTERRUPTS`. It is left out of `options.OPTIONS` and the commands on purpose. Tests never touch the real system.

The phone is a remote control, not a second way to look at the same things: Screen, Media and Chat in `mobile.html`. `/api/live`
(server-sent events) carries what changes from moment to moment (`phone_state.build_live`), `/api/state` the rest. The page turns
its own card at once and expects the NUC to follow (`expect()`). From 600 px wide it is laid out for a tablet, from 900 px with a rail and the
chat alongside; `--gutter` keeps everything on one line. What a phone can do with the screen is in
`screen_remote.SCREEN_ACTIONS`; a new page needs a part in `PARTS`. `ScreenRemote` refuses everything while the screen is locked or a
`private` sheet is open, except closing it (or a phone could lock itself out), and never types in a password field. What another app shares goes through `sw.js` to a sheet that asks
first, as any website can open that address. The template is read from disk: changing it reaches phones at once, also with an older
dashboard running.

### Threading Model
- **DataWorker (QThread):** Main loop every 2 seconds, emits `data_ready` with a snapshot that nobody changes afterwards
- **Side threads in DataWorker (`_aside`):** downloads, the apt check, the agents' usage, websites, calendars, photos and the readings that need a program, so a slow
  answer never holds up the live figures; the loop reads what they found
- **AsyncActionWorker (QThread):** Does something to the server (reboot, restart a container) and says how it went; start it through
  `Actions.do`
- **DataLoaderWorker (QThread):** Fetches something (a speed test, logs, a day of history); start it through `DashboardApp.load`,
  which also closes that thread's database connection

Never call `terminate()` on a thread: killed while holding Python's lock, it freezes the process. `closeEvent`
asks the worker to stop and `main()` leaves with `os._exit`.

### Throttle Intervals (in DataWorker cycles, 1 cycle = 2s)
| Operation | Cycles | Interval |
|-----------|--------|----------|
| System metrics | 1 | 2s |
| Container stats | 5 | 10s (`throttle.container_stats_seconds`) |
| Top processes | 5 | 10s |
| Disk details | 15 | 30s |
| Network info | 5 | 10s |
| Connections and listening ports | 15 | 30s |
| Service status (`services.check_list`) | 30 | 60s |
| Ping check | 30 | 60s |
| System logs | 15 | 30s |
| DB save | 15 | 30s |
| Connection counts to the DB | 900 | 30min |
| Pending updates | 1800 | 1 hour |

### External API Throttling (in ExternalDataService)
`throttle.<source>_seconds` in the config changes these; a source that failed is asked again after a minute.

| Source | Interval |
|--------|----------|
| Weather | 30 min |
| News | 10 min |
| Crypto | 5 min |
| Crypto news | 5 min |
| Price histories (CoinGecko, Frankfurter) | 1 and 2 hours |
| FX rates | 1 hour |
| Public IP | 5 min |
| AI agents' usage (UsageMonitor) | 10 min |
| Websites people watch (SiteMonitor) | 1 min |
| Calendars (CalendarMonitor) | 10 min |

## Key Patterns

### UI Widgets
- Charts are painted by `charts.LineChart` and `charts.Sparkline` over 300-point rolling history; longer ranges come from the database
- A `Stepper` in seconds shows "30 min" where it can, and seconds again while someone types; the config keeps seconds
- Touch targets are at least 64 px high; text sizes go through `theme.px()`, so Large text reaches them
- Use `addStretch()` at end of layouts to align content to top

### Data Flow
```
DataWorker (QThread)
    → SystemMonitor, NetworkMonitor, DockerManager (the live figures)
    → ExternalDataService and the other side threads (what they found last)
    → HistoryManager (rolling series) and DatabaseManager (what is kept)
    → AlertService (what is worth a message)
    → data_ready with the snapshot
DashboardApp.update_ui
    → the page that shows, through its update_data()
    → RemoteBridge, for the phones
```

### Docker Containers
- Measuring them takes Docker a second or two, so in between `DockerManager` gives the last figures; everything about each container is asked only then, or when one came, went, started or stopped
- The same goes for programs: `/proc` says for all of them how busy they are, and only the busiest are looked at closely
- Running containers show CPU/memory, stopped show "stopped" label

### Configuration
`~/.nuc-dashboard/config.json` (tests: `tests/config.json`) supports:
- `location`: `name`, `latitude` and `longitude` for the weather, `units` (`metric` or `imperial`)
- `alerts`: CPU/RAM/disk/temp thresholds
- `throttle`: Per-source intervals
- `display`: Seconds per page (`rotation_interval`), `story_seconds`, `hold_minutes`, `paused`
- `ui`: What people arranged on screen: `own` (pages people made, with `layout` and `widgets` or with `blocks`), `pages`, `hidden`, `main`, `groups` (id, name and pages of each; `server` held the pages under Server when that was the only one), `between`, `times` (seconds per page, 0 = only when opened), `figures`, `containers`, `quotes`, `text_size`
- `night`: Night mode on/off, start and end hour, idle minutes
- `assistant`: `remarks`, `briefing`, `ai` (let the agent help) and `logins` (off; the agent may read who logged in), each on or off; `orders`, what people asked to keep an eye on
- `reminders`: `before`, minutes an appointment shows ahead (0 = not)
- `sites`: `list`, lines with a name and an address (at most 10)
- `photos`: `seconds` each photo stays
- `music`: `enabled`, `folders` (lines with a name and a path, at most six), `skip` (names of folders to leave out)
- `radio`: `stations`, lines with a name and an address (empty = standard list)
- `hearing`: `enabled`, whether phones can talk to the dashboard
- `voice`: `enabled`, `muted`, `engine` (`kokoro`, `piper`, `server`), `voice`, `name`, `server`, `volume`, `appointments`
- `crypto`: `coins`, at most three CoinGecko ids. Prices are always in euros
- `services`: `check_list`, the systemd services that give an alert when they stop (of the usual ones only those installed)
- `news`: Feeds, one line each (empty = standard list)
- `database`: Days each table keeps its rows (`database.RETENTION` has the usual ones)

## External APIs
| Service | Purpose | URL |
|---------|---------|-----|
| Open-Meteo | Weather, finding a place | api.open-meteo.com, geocoding-api.open-meteo.com |
| Radio Browser | Finding stations | all.api.radio-browser.info |
| CoinGecko | Crypto prices | api.coingecko.com |
| Frankfurter | FX history | api.frankfurter.app |
| ExchangeRate-API | FX rates | api.exchangerate-api.com |
| Cointelegraph | Crypto news | cointelegraph.com/rss |
| ipify | Public IP | api.ipify.org |
| RSS feeds | News | 17 feeds, listed in `logic/news.py` |

## Testing
Windows made with `make_app` are put away by `conftest.py`. Everything runs on `tests/config.json` and stand-ins; `conftest.py` sees to that. New behaviour gets a test, and so does every bug.
Import modules as the program does (`from logic.system import …`, never `src.logic`): under two names they load twice.
- `test_logic.py`, `test_network_info.py`, `test_system_logs.py`: This machine, its containers and network, and the downloads
- `test_services.py`, `test_alerts.py`: The worker's loop, downloads, histories and alerts
- `test_database.py`, `test_config.py`: What is kept
- `test_foundations.py`: The journal, background loading and `compact-db.py`
- `test_board.py`, `test_design.py`: Pages, dialogs, night mode, touch sizes, contrast
- `test_ui_components.py`, `test_dialog_triggers.py`, `test_settings.py`: Messages, sheets and the Settings sheet
- `test_actions.py`: Containers, updates, speed tests and logs, from a tap to the message
- `test_docs.py`: Everything public has a docstring
- `test_glitches.py`: Things that once went wrong on the pages and sheets
- `test_polish.py`: Times in words, things in line with each other, empty sheets
- `test_controls.py`: The Controls sheet, everything that opens it, and settings from when it was a page
- `test_touch.py`: A finger on the whole window, made by `tests/app.py` with stand-ins: swipes, sheets, shade, keyboard, order, lock
- `test_commands.py`: Page order and turning, settings and their limits, commands, the command line
- `test_two_fingers.py`: Touches made through Qt itself, and what the assistant hears about a page
- `test_desk.py`: The timer, the note and the websites, everywhere they show
- `test_calendar_photo.py`: Calendars and photos, and that links and events stay private
- `test_readings.py`: Every reading, and the programs behind some of them, with a stand-in
- `test_views.py`: Descriptions, places, drawing, the commands and what a button may do
- `test_causes.py`: Folders that grow, the file about a problem, its answer, looking by itself, the sheet and the commands
- `test_orders.py`: Standing orders, from the rule to the sheet, and that an agent doesn't learn what is private
- `test_backup.py`, `test_backups.py`: What goes in the file and what stays out, files nobody should trust, being cut off, every week, and the sheets
- `test_report.py`: Made-up private words in every place a report looks at, broken files, the terminal without our packages, the sheet and the message
- `test_permissions.py`, `test_permissions_sheet.py`: The file for sudo, the password, the sheet and the buttons that lead to it, and every sign on the keyboard
- `test_look.py`: Somebody's own colours and background, on the screen, the phone and the command line
- `test_backgrounds.py`: The backgrounds to choose from, painted ones, the Photos widget without photos, and the styles in the docs
- `test_corners.py`: Corners of somebody's own, in the drawing, on the phone, in fields and in a backup
- `test_small_points.py`: Small things that once went wrong or said too little, in orders, looking for causes and groups
- `test_sandbox.py`, `test_approved.py`, `test_outputs.py`: The box (for real, skipped where there is none), what a yes is for, and running it
- `test_own.py`: Pages people make, widgets in every place, the AI agents' usage
- `test_chat.py`: The chat with a stand-in agent, its limits, the panel and the phone API
- `test_reminders.py`: Times in words, repeating, being due, appointments
- `test_assistant.py`: Remarks and their rules, the briefing, the dark screen, memory, looking into problems
- `test_phone_screen.py`: The phone as a remote control, typing, trackpad, sharing, `/api/live`, and that the page knows the same words
- `test_music.py`: The index with files made on the spot, walking and searching, the queue, a drive that is off, the phone
- `test_speaker.py`: Radio on this machine itself, with a stand-in player
- `test_voice.py`: What is said and when, making it ahead, downloading a voice, speech servers
- `test_hearing.py`: Sentences and what they mean, who carries them out, the model with a stand-in, the phone
- `test_remote.py`: Media page, cast devices, TV pairing (with stand-ins)
- `test_news.py`: Reading feeds, choosing stories, article text
- `test_api.py`, `test_pairing.py`: Phone API and pairing
- `test_setup.py`: The steps of the first start, and when the window opens them
- `test_release.py`: Settings from before 1.0, machines that miss things, places, coins, stations, agents, other screens
- `test_away.py`: Phones away from home: keys, firewalls, who gets in, and what asks for the PIN

### Documentation
`test_docs.py` checks that every module, class and public function has a docstring; an override may lean on the one it overrides. Short plain sentences about what isn't obvious, no lists of arguments. Layout and commands are described here, use in `docs/`: one question per page, listed in `docs/README.md`. `README.md` is the short version.
The site in `website/` is built from the same pages. The banner, the marked top and end of the README and `website/kit/` are made by the doc-kit of
`AraneaDev/aranea-marketplace` (`npm run sync:doc-kit`); never change them here. Its rules for writing are checked: "you" and "I", never "we", no em dashes,
no brochure words. This tool has no page on aranea.dev, on purpose. A change of the look means `scripts/screenshots.py` again.

### GitHub
`master` is protected: work on a branch, open a pull request with a conventional commit as its title (`feat:`, `fix:`, `docs:`, ...), squash it.
release-please writes `CHANGELOG.md`, the tag and `src/version.py` from those titles, so none of them are changed by hand. `CONTRIBUTING.md` has the rest.

## Important Notes
- Database uses WAL mode for concurrent access
- All times are local timezone
- Network speeds calculated from byte deltas between samples