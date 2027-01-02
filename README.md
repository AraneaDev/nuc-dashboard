<!-- aranea-top:start -->
<div align="center">

<h1><picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/banner-light.svg">
  <img src="docs/images/banner.svg" alt="Dashboard: Your home server on a small touch screen." width="100%">
</picture></h1>

[Install](#install) · [Documentation](https://nuc-dashboard.aranea.dev) · [All tools](https://aranea.dev/tools)

[![Release](https://img.shields.io/github/v/release/AraneaDev/nuc-dashboard?label=release&labelColor=191d26&color=00744a)](https://github.com/AraneaDev/nuc-dashboard/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/AraneaDev/nuc-dashboard/ci.yml?branch=master&label=CI&labelColor=191d26)](https://github.com/AraneaDev/nuc-dashboard/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/AraneaDev/nuc-dashboard?label=license&labelColor=191d26&color=5b3fe0)](LICENSE)

</div>
<!-- aranea-top:end -->

This dashboard turns a small touch screen into the face of your home server. One sentence says whether anything needs you, and a tap shows why. The same screen has your calendar, the weather, the news and your music, and it goes dark at night.

![Home: a large clock, the weather, and the sentence "Everything is running normally" above four figures](docs/images/home.webp)

It was made for an Intel NUC with an 8 inch screen, and runs on any Linux PC with a desktop. Every picture here shows made-up data.

## Install

On Ubuntu 24.04 or Debian 12, or newer, as the user who logs in on the screen:

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash
```

This downloads the program to `~/nuc-dashboard`, installs what it needs, and starts it on the screen, now and after every login. Run the same line again to update. [Install](docs/get-started/install.md) says how to try it in a window first.

Docker, rebooting and the sandbox for AI agents need your permission: see [Allow it more](docs/help/permissions.md).

## Look after your server

| | |
| --- | --- |
| ![System: processor, memory, temperature and disk, with a chart](docs/images/system.webp) | ![Containers: twelve names in two columns, the stopped one first](docs/images/containers.webp) |
| ![Network: download and upload with a chart, addresses, and a speed test](docs/images/network.webp) | ![Logs: lines of the system journal, with a bar beside warnings and errors](docs/images/logs.webp) |

Swipe between the pages, or let them turn by themselves. Restart a container, read its logs, install updates, or look back a week. You get an alert when something is too hot, too full or stopped, and a remark when a disk is going to fill up.

## Use your phone as the remote control

![Three screens of the phone app: the page the dashboard shows, the music with radio stations, and the conversation with the assistant](docs/images/phone.webp)

Pair a phone or tablet once with a code from the screen. Swipe a page, type into a field, share a photo to the screen, or change the music. [The phone app](docs/use/phone.md) also works [away from home](docs/use/away.md), through WireGuard.

## Ask the assistant

![The assistant beside Home: a question, an answer, a change with Undo, and a container that waits for a yes](docs/images/chat.webp)

Tap anywhere with two fingers. [The assistant](docs/use/assistant.md) uses the agent you already have: Claude Code, Codex or Antigravity. It answers about what you see and changes the dashboard for you. It gets no shell and no files, and what acts on your server waits for your yes.

| | |
| --- | --- |
| ![A container that stopped, with the likely cause under it and a button to start it again](docs/images/cause.webp) | ![A page with the disk, the network over a day, three containers and a button](docs/images/view.webp) |

When something stops, it can [look for the cause](docs/use/causes.md). Describe a page, and [it makes one](docs/customize/views.md). Or ask it to [keep an eye on something](docs/customize/orders.md): "Tell me when there is no new backup for two days."

## Make it yours

| | |
| --- | --- |
| ![Calendar: today with its hours as a bar, and the coming days beside it](docs/images/calendar.webp) | ![Media: what plays in the kitchen, with large controls and radio stations](docs/images/remote.webp) |
| ![News: one story over its photo, with the next three below](docs/images/news.webp) | ![A page of its own with a clock, the weather, a note and three websites](docs/images/own-page.webp) |

Choose your town, coins, news feeds and radio stations, put the pages in your own order, [build pages](docs/customize/own-pages.md) from widgets, and give it [a background, colours and corners of your own](docs/customize/look.md). Everything can also be done [from a terminal](docs/customize/command-line.md), and taken back:

```bash
scripts/nucdash page time news 5m
scripts/nucdash undo
```

## Find your way

| You want to | Read |
| --- | --- |
| Get around with a finger | [First steps](docs/get-started/first-steps.md) |
| See every page | [The pages](docs/use/pages.md) |
| Hear reminders and the briefing aloud | [The voice](docs/use/voice.md) |
| Play music and radio | [Music, TV and radio](docs/use/media.md) |
| Allow Docker, reboots or the sandbox | [Allow it more](docs/help/permissions.md) |
| Know what goes over the internet | [Privacy and network](docs/help/privacy.md) |
| Fix a problem | [Troubleshooting](docs/help/troubleshooting.md) |
| Work on the code | [Contributing](CONTRIBUTING.md) |

The code is under the MIT license. Fonts, libraries and services have [their own terms](THIRD-PARTY.md).

<!-- aranea-end:start -->

---

[Documentation](https://nuc-dashboard.aranea.dev) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License](LICENSE)

See the other [Aranea tools](https://aranea.dev/tools).

<!-- aranea-end:end -->
