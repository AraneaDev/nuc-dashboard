# What it watches for you

Ask the assistant once, and the dashboard keeps an eye on it from then on. That is an order.

## Give one

Say it in the [chat](../use/assistant.md):

- "Tell me when the NAS has less than 1 TB left"
- "Tell me when Jellyfin has stopped, and say it out loud"
- "Tell me when there is no new backup for two days"

The assistant turns that into a rule. The dashboard checks the rule by itself, so it costs nothing and works without the assistant too.

![The list of orders, each with its rule and how it is now](../images/orders.webp)

Find them in Settings, **Assistant**, **What it remembers**, **What I watch**. Tap one to have it said aloud, to pause it or to remove it. There is room for ten.

## When one goes off

Its name shows on Home and in the briefing until it is over. An order that you asked to hear aloud also gives a message, lights up the dark screen and uses the [voice](../use/voice.md), if that is on. It says so once, not every minute. While the screen is locked you only hear that something needs a look.

- **Not now** keeps it quiet for three days
- **Stop watching** pauses it
- **Show me** opens the order
- **Find out why** lets the assistant [look for the cause](../use/causes.md). For an order that you hear aloud it does so by itself

When the dashboard can't check something for a day, for example because a disk is gone, it tells you that. An order for what is off for a night waits until it is back.

An order that doesn't work any more, for example after a change by hand in the settings file, says so in the list. Tap it to remove it.

Orders go on when you turn **Point things out** off.

## With a command

What the dashboard doesn't know by itself, a command can find out, such as the age of a backup. It works as on a [view](views.md#commands): you read the command and say yes to exactly that one. Orders and views together have room for eight commands.

What a command says is private. The assistant doesn't hear whether such an order went off either, unless you let it read the result. Tell it when something seems wrong.

## Who may change them

The assistant can add an order at once, and you can undo that in the chat. To change, pause or remove one it needs your yes, and it can't undo anything about orders itself. Silence could hide something.

## On the command line

```bash
scripts/nucdash order rules     # How to write one, with everything it can watch
scripts/nucdash order list
scripts/nucdash order add '{"name": "The processor is very busy", "read": "cpu", "when": "over 90", "for": "10m"}'
scripts/nucdash order loud 1
scripts/nucdash order pause 1
scripts/nucdash order pause 1 off
scripts/nucdash order remove 1
```

- `when` is `over 80`, `under 500 GB`, `is running`, `is not running`, `is empty` or `is not empty`
- `for` is how long it has to be so: 5 minutes when you leave it out, and at once with a command. It counts on when the dashboard restarts, unless that takes longer than ten minutes
- `over` and `under` take the first number that a command says, `is` its first line
