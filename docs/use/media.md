# Music, TV and radio

The Remote page finds Chromecasts, TVs with Google Cast and speakers on your network by itself. A device appears when it turns on.

![Remote: what plays in the kitchen, with large controls, volume and fourteen radio stations](../images/remote.webp)

Tap a device at the top to choose it. The controls work for whatever plays there, also when you started it on a phone.

## Listen to the radio

Tap a station and it plays on the chosen device. A TV that is idle needs a few seconds to open its player.

### Choose your stations

Open Settings, **Radio**, or hold a station on the Remote page.

![Settings, Radio: fourteen stations, each with a button to remove it](../images/settings-radio.webp)

**Add a station** searches the public list of [Radio Browser](https://www.radio-browser.info) by name or by kind of music:

![Add a station: a search for jazz with six results, and fields for an address of your own](../images/add-station.webp)

Is your station missing? Give its name and the address of its stream at the bottom. There is room for 15 stations. To give them another order, carry them on the Remote page.

### Listen on the NUC itself

Plug a speaker into the machine the dashboard runs on and choose **NUC** at the top. It plays the same stations, through the output your system uses. Its volume works within the volume of the system. The music stops when the dashboard restarts.

**NUC** also shows with nothing plugged in, as long as the machine has a sound output.

## Use a TV remote

An Android or Google TV gets arrows, volume and apps. The first time, the TV shows a code of six characters. Type it on the dashboard once.

## A device is missing

It has to be on the same network, and your firewall has to let its announcements in: `sudo ufw allow 5353/udp`.
