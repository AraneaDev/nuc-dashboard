# Settings

Pull down the shade and tap **Settings**. Nothing changes until you tap **Save changes**.

![Settings, Display: how long pages and stories stay, large text, and the hours of the dark screen](../images/settings-display.webp)

| Tab | What you set there |
| --- | --- |
| **Alerts** | From which processor load, memory use, disk use and temperature you get an alert, and how soon it may repeat |
| **Display** | How long a page and a story stay, large text, and the dark screen |
| **Assistant** | What it points out by itself, the briefing, the [voice](../use/voice.md), the AI agents, and how early it tells about an appointment |
| **Refresh** | How often it asks for weather, news and prices |
| **Data** | The place for the weather, Celsius or Fahrenheit, the coins, and the news feeds |
| **Music** | The radio [stations](../use/media.md#choose-your-stations), and the folders with [your own music](../use/media.md#play-your-own-music) |
| **Phones** | Paired phones, and use [away from home](../use/away.md) |
| **Lock** | The PIN |

## News feeds

Each line is a topic, a name and an address. The topics are `world`, `tech` and `ai`:

```text
tech Example https://example.com/feed.xml
```

Remove every line to get the standard list back.

## Photos

Put pictures in `~/.nuc-dashboard/photos`, or send them from a phone. The Photos [widget](own-pages.md) shows them one after the other.

## The file behind it

Everything is kept in `~/.nuc-dashboard/config.json`. The dashboard writes to that file, so stop it before you edit it by hand. The [command line](command-line.md) can change it while the dashboard runs.
