# Away from home

The phone app is never open to the internet. A phone comes in through [WireGuard](https://www.wireguard.com), a VPN that here reaches the phone app and nothing else in your network.

## What you need

- A public internet address of your own. Some providers share one between customers, and then this can't work.
- [Full `sudo` without a password](../help/permissions.md#away-from-home), because it sets up a VPN and firewall rules.
- `wireguard-tools` on the machine (`sudo apt install wireguard-tools`), and the WireGuard app on the phone.

## Turn it on

1. Forward **UDP port 51820** on your router to the machine. Don't forward port 8081.
2. On the dashboard, open Settings, **Phones**, **Use away from home**, and turn it on.
3. Tap **Show code** next to your phone.
4. In the WireGuard app, tap **+** and **Scan from QR code**. Name it NUC and turn it on.
5. Turn off Wi-Fi on the phone and open the app.

![Away from home: the switch, the address and the port on the left, and three phones with a button for their code](../images/away.webp)

Pairing a new phone only works at home, with WireGuard off.

## What asks for the PIN

Everything that interrupts the server asks for the PIN of the dashboard: rebooting, updates, stopping a container, saying yes to the assistant, and tapping with the trackpad. The PIN counts for ten minutes. Without a PIN, these are refused.

It also asks at home while WireGuard is on.

## You lost a phone

Remove it in Settings, **Phones**. Its key stops working at once.

## Your internet address changed

The dashboard says so, and each phone needs a new code. To avoid that, fill in a name that follows your address, such as `home.example.com`, on the same sheet.
