# Settings

Pull down the shade and tap **Settings**. Nothing changes until you tap **Save changes**. **Set up again** goes through the steps of the [first start](../get-started/first-steps.md) once more.

![Settings, Display: how long pages and stories stay, large text, and the hours of the dark screen](../images/settings-display.webp)

| Tab | What you set there |
| --- | --- |
| **Alerts** | From which processor load, memory use, disk use and temperature you get an alert, and how soon it may repeat |
| **Display** | How long a page and a story stay, large text, and the dark screen |
| **Assistant** | What it points out by itself, the briefing, the [voice](../use/voice.md), the AI agents, and how early it tells about an appointment |
| **Refresh** | How often it asks for weather, news and prices |
| **Data** | The place for the weather, Celsius or Fahrenheit, the coins, the news feeds, and [backups](../help/backup.md) |
| **Music** | The radio [stations](../use/media.md#choose-your-stations), and the folders with [your own music](../use/media.md#play-your-own-music) |
| **Phones** | Paired phones, and use [away from home](../use/away.md) |
| **Lock** | The PIN, and [what the dashboard may do](../help/permissions.md) on this machine |

## When you get an alert

![Settings, Alerts: four sliders, how soon an alert may repeat, and the room other disks need](../images/settings-alerts.webp)

The sliders are for this machine and its system disk. Other disks go by the [room they have left](../use/reminders.md#what-it-points-out).

## What it does by itself

![Settings, Assistant: switches for remarks, the briefing, help from the agent and reading who logged in, and buttons for the voice, the agents and what it remembers](../images/settings-assistant.webp)

**What it remembers** also has the [orders](orders.md) you gave it.

## News feeds

Each line is a topic, a name and an address. The topics are `world`, `tech` and `ai`:

```text
tech Example https://example.com/feed.xml
```

Remove every line to get the standard list back.

## Photos

Put pictures in `~/.nuc-dashboard/photos`, or send them from a phone. To see them, add the page [Photos](own-pages.md#make-one) in **Arrange**, or put the Photos widget on a page of your own. They show one after the other. Until there is one, you see the [backgrounds](look.md#backgrounds-to-choose-from) that come with the dashboard.

## The file behind it

Everything is kept in `~/.nuc-dashboard/config.json`. The dashboard writes to that file, so stop it before you edit it by hand. The [command line](command-line.md) can change it while the dashboard runs.
