# Back up and move

One file brings your dashboard back, on the same machine or a new one.

## Make a backup

Open Settings, Data and tap **Backup**.

- **Make one now** writes a file such as `nucdash-nuc-20270103-041000.zip`.
- **One every week** does it by itself. When that fails, the screen says why and it tries again a day later.
- **Folder** is where the files go. Without a choice that is `~/.nuc-dashboard/backups`, which is lost along with the disk. A folder on a NAS or another drive is better. When that drive is off, no backup is made and the screen says so.

The last five of this machine stay. Older ones are removed, and nothing else in that folder is.

`scripts/nucdash backup` makes one from a terminal. The assistant can't make backups or restore them.

## What is in it

| Always | Only with a password | Never |
|--------|----------------------|-------|
| Settings, pages and standing orders | Calendars | [Away from home](../use/away.md) |
| Reminders and the note | Paired phones and the PIN | Commands you said yes to |
| What the assistant remembers | The certificate of the phone app | The history behind the charts |
| Photos from your phones | The pairing with TVs | Your music and downloaded voices |

An address in your settings can hold a login, such as `https://me:password@radio.example`. Without a password the login is left out, and the sheet says so.

Use at least 8 characters for the password and write it down somewhere else. The dashboard only keeps a key made from it. Without the password nobody can open that part, you neither.

## Bring it back

On a new machine, [install the dashboard](../get-started/install.md) and tap **I have a backup** at the first step. Otherwise open Settings, Data, **Backup**.

1. Choose the folder where the file is.
2. Tap the backup. The sheet says what is in it, and what isn't.
3. Type its password if it has one and tap **Open**.
4. Tap **Bring back and restart the dashboard**.

What isn't in the backup stays as it is. What you had before goes to `~/.nuc-dashboard/before-restore`.

Then check these:

- Commands on a page or in an order wait for your yes again.
- Paired phones keep working when the new machine has the same address as the old one. Otherwise run `scripts/make-certs.sh` and pair them again. In another network, remove the folder `~/.nuc-dashboard/ca` first: its certificate only counts for the old one.
- [What the dashboard may do](permissions.md) is a choice for each machine, so make it again.
