# The phone app

The phone app is a remote control for the NUC's screen and its TVs and speakers, and the place to talk with its assistant. It is a
Progressive Web App (PWA): a web page that you can install like an app. `install.sh` made the certificate it needs; without one there is no
phone app (`scripts/make-certs.sh`, then restart the dashboard).

## Features

Three places, at the bottom of the screen. What plays and "Ask or tell me…" stay within reach above them.

### Screen
- **The card** shows what the NUC shows. Swipe it and the NUC turns its page at once; the row of names under it opens a page
  directly.
- **Turning / Stays** keeps the page there or lets the pages turn, and **Dark** puts the screen out. Tap the dark card to light it.
- **Under it** is what belongs to that page: the next story or reading it (there or here), containers with Restart, Stop and
  Logs, the period of a chart, a speed test, which quote is large, or the filter of the logs.
- **An open sheet** on the NUC can be closed or paged through here. Anything with a PIN or a pairing code can't be reached.
- **Typing:** tap a text field on the NUC and a text box appears on the phone. What you type there appears on the NUC as you go.
- **Trackpad** (under ⋯): slide to move a pointer, tap to press, two fingers to scroll.
- **Something wrong** stands on top, with what to do about it. So do reminders, with **Later** and **Done**.

### Media
Volume, playback and radio stations for the chosen TV or speaker, and a TV remote with large keys. Arrows and volume go on while you
hold them.

### On a tablet
The same app, with room for more. Upright, lists stand in two columns. On its side, the places are on a rail at the left and the chat stays
next to the screen or the media. Pair it like a phone.

### Chat
The same conversation as on the NUC, with suggestions for the page it shows. **About …** sends along what is on the screen. What
needs a yes can be answered here too. A tap with two fingers opens and closes the chat anywhere.

### Everything else (⋯)
Reminders, timer, note, photos, calendars and containers, and installing updates, restarting or shutting down. Anything
disruptive asks first.

### Sharing to the NUC
Share a link, a text or a photo from another app and choose **NUC** (on Android, once the app is installed), or use **Show there**
under ⋯. A link opens as an article, a photo fills the screen, and a text shows in large letters.

### API

Everything answers only to a paired phone. The app listens to `GET /api/live`, which sends an event as soon as something changes, and
reads `GET /api/state` for the rest now and then; `GET /api/stats` gives the raw figures. The rest:

| Request | What it does |
|---------|--------------|
| `POST /api/control/page/{id or number}` | Shows a page on the NUC |
| `POST /api/control/{next, prev, restart, quit}` | Turns a page there, or restarts or closes the dashboard |
| `POST /api/screen/{action}` with `{"value": …}` | Uses what the NUC shows: `pause`, `dark`, `close`, `scroll`, `story`, `read`, `range`, `quote`, `filter`, `open`, `type`, `enter`, `move`, `tap`, `wheel` |
| `POST /api/share` | Shows a `text`, a `link` or a `photo` that was sent before |
| `POST /api/reminders/{add, done, later, remove}` | Reminders |
| `POST /api/docker/{start, stop, restart}/{id}` | Controls a container |
| `GET /api/docker/logs/{id}` | The last lines of a container |
| `POST /api/remote/{device}/{play-pause, next, previous, stop, volume, station, key, app}?value=` | Controls a TV or speaker |
| `POST /api/speedtest` | Measures the NUC's connection |
| `POST /api/system/{reboot, shutdown, update, restart-docker, restart-app}` | Does this to the server, without asking again |
| `GET /api/chat`, `POST /api/chat/{send, answer, undo, agent, stop, new}` | The conversation with the assistant |
| `POST /api/desk/{timer, add, pause, resume, stop, note}` | The timer (in seconds) and the note |
| `POST /api/calendar/{add, remove, paint, agent}` | Adds, removes and colours calendars, and says which agent may read them |
| `GET` and `POST /api/photos`, `GET /api/photos/{id}`, `POST /api/photos/{id}/remove` | Lists, adds, shows and removes photos |

## Pairing

Only paired phones can see or control the NUC. Each phone pairs once:

1. Open the app and give the phone a name, then tap **Show the code**.
2. Type the six digits that appear on the NUC's screen.

The phone stays paired until you remove it in **Settings** on the NUC. Requests from a phone that
isn't paired are refused. Port 8081 is still meant for your LAN or a VPN, not the open internet.

## Accessing the Mobile Dashboard

The dashboard serves the app on port **8081**: `https://<YOUR-NUC-IP>:8081` (for example
`https://192.168.1.50:8081`).

## Installing as an App (PWA)

Browsers only install the app when they trust the NUC's certificate. The certificate comes
from a small local CA on the NUC, so each phone needs that CA installed **once**.

### 1. Trust the NUC's certificate

Open `https://<YOUR-NUC-IP>:8081/ca.crt` on the phone. The first time you'll get a privacy
warning; tap **Advanced → Proceed** so the file can download. The app also shows a
**Get the certificate** link at the top while the phone doesn't trust it yet.

**Android**
1.  **Settings → Security & privacy → More security settings → Encryption & credentials →
    Install a certificate → CA certificate** (the wording varies a little by phone).
2.  Tap **Install anyway** and pick `nuc-dashboard-ca.crt` from Downloads.

**iOS**
1.  Open the link in **Safari** and allow the profile download.
2.  **Settings → General → VPN & Device Management → NUC Dashboard local CA → Install**.
3.  **Settings → General → About → Certificate Trust Settings** → turn on
    **NUC Dashboard local CA**.

The CA is limited to your LAN's addresses and `localhost`. It can't vouch for any other
website, so installing it doesn't let anyone impersonate other sites on your phone.

### 2. Install the app

Close the tab, open `https://<YOUR-NUC-IP>:8081` again (no warning this time), then:

- **Android (Chrome):** **⋮ → Install app** (or accept the install banner).
- **iOS (Safari):** **Share → Add to Home Screen → Add**.

If you installed an earlier version, remove it from the home screen first so the new icon
shows up.

## Certificates

`scripts/make-certs.sh` manages the certificates in `~/.nuc-dashboard/`:

- `ca/ca.crt`, `ca/ca.key`: the local CA (10 years). Keep `ca.key` private; it never
  leaves the NUC.
- `certs/cert.pem`, `certs/key.pem`: the dashboard's certificate. It lasts 397 days, the
  longest iOS accepts.

Re-run the script when the certificate is close to expiring or the NUC's IP address changes,
then restart the dashboard:

```bash
scripts/make-certs.sh            # detects the LAN address; or pass it: scripts/make-certs.sh 192.168.1.50
systemctl --user restart dashboard.service
```

Renewing doesn't touch the CA, so phones don't need anything new. Only if you move the NUC
to a different subnet do you need a new CA: delete `~/.nuc-dashboard/ca`, run the script,
and install the new `ca.crt` on each phone. The previous self-signed certificate is kept
as `certs/*.selfsigned`.

## Troubleshooting

- **"Connection Refused":** Ensure the dashboard service is running (`systemctl --user status dashboard.service`), that there is a certificate (`scripts/make-certs.sh`; without one the log says "No phone app") and that the firewall allows port 8081 (`sudo ufw allow 8081/tcp`).
- **"Insecure Resources":** Ensure you are accessing via `https://` and not `http://`.
- **Privacy warning even after installing the CA:** On iOS, check that full trust is turned on (step 3). If the NUC's IP changed, re-run `scripts/make-certs.sh`.
- **"Can't reach the dashboard…" stays:** Check if your phone is on the same Wi-Fi network as the NUC.

## Away from home

The phone app itself is never open to the internet. A phone comes in through WireGuard, a VPN that reaches this one app and nothing else on
your network. You need a public address of your own; if your provider shares one between customers this can't work.

1. On your router, forward **UDP port 51820** to the NUC. Don't forward port 8081.
2. On the NUC: Settings, **Phones**, **Use away from home**, and turn it on. `wireguard-tools` has to be installed
   (`sudo apt install wireguard-tools`).
3. Tap **Show code** next to your phone. In the WireGuard app on that phone: **+**, **Scan from QR code**. Name it NUC and turn it on.
4. Open the app as always. Try it with Wi-Fi off.

- **PIN:** Coming in this way, everything that interrupts the server asks for the PIN: rebooting, updates, stopping a container, saying yes to
  the assistant, and tapping with the trackpad. It counts for ten minutes. Without a PIN these are refused. It also asks at home
  while WireGuard is on.
- **Lost phone:** Remove it in Settings, Phones. Its key stops working too.
- **Another address:** When your internet address changes the NUC says so, and phones need a new code. A name that follows your address
  (like `home.example.com`) avoids that: fill it in on the same sheet.
- **Pairing** a new phone only works at home, with WireGuard off.
