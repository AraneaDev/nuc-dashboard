# Privacy and network

There is no account and no tracking, and nothing is sent to the maker of this dashboard.

## What it asks the internet for

| For | From |
| --- | --- |
| Weather, and finding a place | open-meteo.com, which gets your place |
| Prices | coingecko.com, frankfurter.app, exchangerate-api.com and cointelegraph.com |
| News and its photos | The feeds in Settings, **Data** |
| Your public address | ipify.org |
| Whether the internet answers | A ping to 8.8.8.8 |
| Radio | The stations themselves, and radio-browser.info when you search |
| A [voice](../use/voice.md) you download | github.com, huggingface.co and pypi.org, once. It speaks without the internet |
| [Talking to it](../use/phone.md#talk-to-it) | huggingface.co and pypi.org, once, for the model. What you say stays on this machine, and no sound is kept. Only what goes on to the assistant reaches its AI agent, as text |
| Calendars, websites to watch, the speed test and the assistant | Only once you set them up or start them |

## Where your data is

Everything is in `~/.nuc-dashboard`: settings, history, reminders, photos and keys. Calendar links, the PIN, keys and paired phones are in files that only your user can read. The PIN is kept as a hash.

[Your own music](../use/media.md#play-your-own-music) stays where it is. The dashboard keeps a list of the songs and small copies of covers. A paired phone can look through that list, and the assistant can search it.

What stands on a chart of a [view](../customize/views.md) is kept for seven days. How much room each disk had is kept for ten years, one line a day, and how large the folders on a full disk were for 30 days. What a [command](../customize/views.md#commands) on a view says is only kept until the next time it runs. What a command in an [order](../customize/orders.md) says is not kept either, only when the order went off. The commands you said yes to are in `approved.json`, which only your user can read.

When the assistant [looks for a cause](../use/causes.md), names of programs, containers and folders, figures and the end of a log go to the company behind the AI agent. The sheet **What I looked at** shows that text. It is kept until the problem is over, a day at most.

A private calendar link opens the whole calendar. That is why it never goes to a phone, an agent or the log.

## Who can reach it

| Way in | Who gets through |
| --- | --- |
| The screen | Anyone who can touch it. A PIN protects rebooting, shutting down and the lock screen |
| Port 8081 | Paired phones |
| UDP port 51820, only with [away from home](../use/away.md) | Phones with a key of their own |
| `control.sock` | Your own user |
| `agent.sock` | The AI agent of the chat; what acts on the server [waits for your yes](../use/assistant.md#what-it-may-do) |
