# The phone app

The phone app is a remote control for the dashboard and for your TVs and speakers. It is a web page that you can install like an app, on Android, iPhone and tablets.

![Three screens of the phone app: Screen, Media and Chat](../images/phone.webp)

- **Screen** shows the page that is on the dashboard. Swipe it, and the dashboard follows.
- **Media** has playback, volume, radio and the TV remote.
- **Chat** is the same conversation with the assistant as on the dashboard.

## Pair a phone

Only paired phones can see or control anything.

1. Open `https://<address of the machine>:8081` on the phone. The Network page shows the address.
2. The phone warns about the certificate. Go on; the [next part](#trust-the-certificate) makes that warning go away.
3. Give the phone a name and tap **Show the code**.
4. Type the six digits that appear on the dashboard.

The phone stays paired until you remove it in Settings, **Phones**. Keep port 8081 inside your own network; [Away from home](away.md) is the way in from outside.

## Install it as an app

A phone only installs the app when it trusts the certificate of your dashboard.

### Trust the certificate

Open `https://<address of the machine>:8081/ca.crt` on the phone.

**Android**

1. Open **Settings**, **Security & privacy**, **More security settings**, **Encryption & credentials**, **Install a certificate**, **CA certificate**. The words differ a little between phones.
2. Tap **Install anyway** and pick `nuc-dashboard-ca.crt`.

**iPhone and iPad**

1. Open the address in Safari and allow the download.
2. Open **Settings**, **General**, **VPN & Device Management**, **NUC Dashboard local CA**, and tap **Install**.
3. Open **Settings**, **General**, **About**, **Certificate Trust Settings**, and turn on **NUC Dashboard local CA**.

That certificate only counts for the addresses of your own network and `localhost`.

### Add it to the home screen

Close the tab and open the app again. In Chrome, tap **⋮** and **Install app**. In Safari, tap **Share** and **Add to Home Screen**.

## What you can do with it

![Three more screens: the containers, the calendar, and everything else behind the three dots](../images/phone-pages.webp)

- **Type for the screen:** tap a text field on the dashboard and type on the phone.
- **Trackpad:** slide to move a pointer, tap to press, scroll with two fingers.
- **Share to the screen:** on Android, share a link, text or photo from another app and choose **NUC**. On any phone, use **Show there** behind the three dots.
- **Everything else:** the three dots also have reminders, the timer, the note, photos and calendars, and the buttons for the server. Those ask before they interrupt anything.

## On a tablet

![The app on a tablet: the screen on the left, the chat beside it](../images/tablet.webp)

A tablet on its side shows the chat beside the screen. Pair it like a phone.

## Renew the certificate

The certificate lasts 397 days. Make a new one when it ends, or when the machine gets another address:

```bash
~/nuc-dashboard/scripts/make-certs.sh
systemctl --user restart dashboard.service
```

Phones don't need anything new. Only when the machine moves to a network with other addresses do they: delete `~/.nuc-dashboard/ca` first, and install the new `ca.crt` on each phone. Keep `ca.key` in that folder to yourself.
