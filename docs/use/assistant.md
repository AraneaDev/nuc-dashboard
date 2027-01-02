# The assistant

Tap anywhere with two fingers, and ask. The assistant sees the page or sheet you are looking at, answers about it, and changes the dashboard for you.

![The assistant beside Home: a question, an answer, a change with Undo, and a container that waits for a yes](../images/chat.webp)

**About Home** sends along what the page shows. **Just chat** sends only your words.

## Give it an agent

The assistant is a program you already have, with your own subscription: [Claude Code](https://code.claude.com), Codex or Antigravity. Install one and run it once in a terminal to log in. The dashboard finds it within five minutes.

Settings, **Assistant**, **AI agents** shows what each one still needs:

![AI agents: Claude is ready, Codex isn't logged in, Antigravity isn't installed](../images/agents.webp)

Codex and Antigravity run in a sandbox and need [bubblewrap](../help/permissions.md#the-sandbox).

## What it may do

It has one tool: the [commands](../customize/command-line.md) of the dashboard. It gets no shell and no files.

| It wants to | What happens |
| --- | --- |
| Look something up | It does |
| Change the dashboard | It does, and you can undo it |
| Act on the server or a TV, such as restarting a container | It waits for your yes |
| Show what [a command](../customize/views.md#commands) says on a page | It waits for your yes to that command, and you see all of it |
| Keep [an eye on something](../customize/orders.md) | It does, and you can undo it. To change or stop that later, it waits for your yes |
| Reboot, change the PIN or pair a phone | It can't |

Try "put News and Calendar together under Reading", or "take AI out of Server". It can also [design a page](../customize/views.md): "make a page with my disk and the network of the last day", or [keep an eye on something](../customize/orders.md): "tell me when the NAS has less than 1 TB left".

## What it gets to see

Your question, and the page you ask about, go to the company behind the agent. Your calendar stays out of it until you allow that agent to read it: tap the calendar, then **Calendars**.

With **Let the agent help** on, it also writes a few sentences for the briefing. When something goes wrong, it gets what may explain that, such as the end of a log, to [look for the cause](causes.md). Passwords and keys that the dashboard recognizes are taken out first. Turn it off in Settings, **Assistant**.

On a [view](../customize/views.md) it reads the same figures as you, except your calendar and who logged in on this machine. To let it read those logins, turn on **Let it read who logged in** in Settings, **Assistant**. What a [command](../customize/views.md#commands) on a view says stays private too, until you tap its block and turn on **The assistant may read the result**. The same goes for a command in an order.

## Let it remember something

Say "remember that the backup runs at night". It asks for your yes, because every agent reads this from then on. Settings, **Assistant**, **What it remembers** shows the list.
