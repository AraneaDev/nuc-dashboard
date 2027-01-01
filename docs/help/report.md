# Report a problem

A report says which version and system you have, what the dashboard found there, and its last warnings and errors. Nothing is sent: you read it and post it yourself.

## Make one

On the screen, open Settings and tap **Report a problem**. When something goes wrong in the program itself, a message leads there too. Scan the code to open a new issue on GitHub.

![The whole report at the left, a code to scan at the right](../images/report.webp)

- **Save** writes exactly what you see to `~/.nuc-dashboard/report.md`.
- A paired phone can copy the text: **Everything else**, **Report**. It is there once the report was made on the screen.

When the dashboard doesn't start, use a terminal:

```bash
cd ~/nuc-dashboard
scripts/nucdash report
```

It prints the report and saves it in the same file. It also tries whether the program loads, as what goes wrong there isn't in the log. Does it still not say why? Then look at what systemd kept, and take out what is private yourself: `journalctl --user -u dashboard.service -n 50`.

## What is in it

- The version of the dashboard, Python, Qt and the system, the size of the screen, and how much memory there is.
- Which of Docker, the phone app, rebooting and updates work.
- Which settings you changed. For a switch also whether it is on, and for the rest nothing about what you put there.
- The last warnings and errors, and where in the program they came from.

## What stays out

The report only takes what it knows. A line of the log counts when it is a message of the dashboard itself, and what was filled in there becomes a number such as ‹1›. The same value gets the same number. Only three things stay as they are: numbers up to 999, the kind of a mistake such as `ConnectionError`, and the system's own words for one, such as "Permission denied". What another program wrote is left out as a whole.

So names of people, machines, containers and places stay out, as do addresses, links, keys and logins. Read it all the same before you post it, because an issue is public.
