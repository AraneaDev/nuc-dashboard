# Why something went wrong

A message tells what is wrong. The dashboard can also look for the cause, with the [AI agent](assistant.md#give-it-an-agent) you chose for the chat.

![A container that stopped, with the likely cause under it and a button to start it again](../images/cause.webp)

## Ask for it

- Tap what the dashboard points out on Home, then **Find out why**
- Or pull down from the top edge and tap a past message with **Why?** beside it. That works for three days
- Or ask in the chat: "why was the processor so busy this afternoon?"

It takes up to a few minutes. Close the sheet if you like: the cause is there when you open it again.

**Likely** means that the figures and logs point to it. **Not clear** means that they don't; you then read what they do show. It can be wrong, so look before you remove something.

Sometimes there is a button for what helps, such as starting a container. Nothing happens until you tap it.

## When it looks by itself

For real problems, at most five times a day, and three times for the same kind:

- A container or a service that stopped. Containers of a build or a job, and those that are thrown away after their work, don't count
- A website that has been down for five minutes
- A disk, other than the system disk, that is nearly full
- An [order](../customize/orders.md) that you asked to hear aloud

A cause it is sure of shows under the problem on Home and in the briefing. Turn this off with **Let the agent help** in Settings, **Assistant**.

## What it looks at

The dashboard gathers what may explain the problem: the busiest programs, the containers, the end of a log, or the folders that grew. The agent gets that text and no tools. When it isn't enough, it may pick up to three more things from a list, once.

**What I looked at** shows the exact text that was sent to the company behind the agent. Passwords and keys that the dashboard recognizes, and lines about who logged in, are taken out first. Your calendar and orders with a private command never go along.

## Folders that grow

To tell what fills a disk, the dashboard measures its folders once a night, between two and six. It only does so for a disk that is 80% full, or that you gave an order about, so other drives can sleep. It reads sizes, two levels deep, and writes nothing on the disk. After two nights it can compare.

The names of those folders go along when the agent looks into that disk. The names of files never do.

## On the command line

```bash
scripts/nucdash why                       # What was found, and what you can ask about
scripts/nucdash why facts cpu             # What the dashboard knows, without asking an agent
scripts/nucdash why facts cpu 15:00       # The same about an earlier moment, up to three days back
scripts/nucdash why look disk:/mnt/nas    # Let the agent look for the cause
```
