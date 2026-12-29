# Security

## Reporting a problem

Please don't open a public issue for something that could harm people who run this. Use
[Report a vulnerability](https://github.com/AraneaDev/nuc-dashboard/security/advisories/new). Only the newest version gets fixes.

## What it can do, and who can ask for it

The dashboard runs as an ordinary user and can stop containers and, if you allow it, reboot the machine. So it matters who can reach it.

| Way in | Who gets through |
|--------|------------------|
| The screen | Anyone who can touch it. With a PIN, rebooting and shutting down ask for it, and so does the lock screen |
| Port 8081 (HTTPS) | Only phones you paired with a code from the screen. Meant for your own network: don't forward this port |
| Away from home | Paired phones, through a WireGuard tunnel that reaches only the dashboard. Interrupting the server then asks for the PIN |
| `~/.nuc-dashboard/control.sock` | Programs of the same user: the command line |
| `~/.nuc-dashboard/agent.sock` | The AI agent of the chat. It can look and change the dashboard; anything that acts on the server waits for a person's yes |

- **sudo:** Allow only the commands in [Allow it more](docs/help/permissions.md#rebooting-and-updates). The dashboard works without any of them.
- **Docker:** Who may use Docker can become root. That goes for this user as soon as it is in the group `docker`.
- **AI agents** get no shell, no files and no other tools. News and logs they read were written by others, which is why.
- **Kept private:** calendar links, the PIN (as a hash), device tokens and keys are in `~/.nuc-dashboard`, readable by you alone, and
  never go to a phone, an agent or the log.
