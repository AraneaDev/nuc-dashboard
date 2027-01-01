# Reminders, briefing and night

## Reminders

Pull down the shade and tap **Reminders**, or say it to the assistant or a terminal:

```bash
scripts/nucdash remind tomorrow 8:00 Bins out
scripts/nucdash remind in 20m Tea
scripts/nucdash remind every thursday 19:00 Bins out
```

![Reminders: three of them, one every week](../images/reminders.webp)

A reminder stays on the screen until you tap **Done** or **Later**. Appointments from your calendar show 30 minutes ahead; Settings, **Assistant** changes that.

## The morning briefing

The first touch after the night opens it: your day, the weather, and what happened while you slept.

![The briefing: a sentence about the day, today's appointments, the weather, and what happened at night](../images/briefing.webp)

A [voice](voice.md) can read it to you, and say your reminders.

## What it points out

An **alert** comes when the processor is too hot or too busy, when memory or a disk is too full, and when a service stops. Set the limits in Settings, **Alerts**. The dashboard can also [look for the cause](causes.md).

A **remark** is less urgent, and there are at most three new ones a day: a disk that will be full within a month, a container that keeps using more memory, a reboot that waits. Tell it which kind you don't want to hear about again.

Other disks than the system disk, such as a NAS, are judged by the room they have left: 95% full can still be months of room on a large one. You get a remark when less than 10% and less than 500 GB is free, and an alert, at most once a day, when it is less than 5% and 100 GB. Both sizes are in Settings, **Alerts**. To tell how fast a disk fills up it needs figures of four days. A NAS that is off says nothing.

You can also [ask for something to be watched](../customize/orders.md) yourself.

These messages show on the screen and in the phone app while it is open. Phones get no notifications.

## The dark screen

Between 23:00 and 7:00 the screen goes dark after ten minutes without a touch. A dim clock stays, and moves slowly to spare the screen.

![The dark screen: a dim green clock and the sentence about the server](../images/night.webp)

Something urgent lights it up for a moment. A touch wakes it, and opens the page of what is wrong. Change the hours in Settings, **Display**.
