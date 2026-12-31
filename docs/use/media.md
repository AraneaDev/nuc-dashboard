# Music, TV and radio

The Remote page finds Chromecasts, TVs with Google Cast and speakers on your network by itself. A device appears when it turns on.

![Remote: what plays in the kitchen, with large controls, volume and fourteen radio stations](../images/remote.webp)

Tap a device at the top to choose it. The controls work for whatever plays there, also when you started it on a phone.

## Listen to the radio

Tap a station and it plays on the chosen device. A TV that is idle needs a few seconds to open its player.

### Choose your stations

Open Settings, **Music**, or hold a station on the Remote page.

![Settings, Music: fourteen stations, each with a button to remove it](../images/settings-radio.webp)

**Add a station** searches the public list of [Radio Browser](https://www.radio-browser.info) by name or by kind of music:

![Add a station: a search for jazz with six results, and fields for an address of your own](../images/add-station.webp)

Is your station missing? Give its name and the address of its stream at the bottom. There is room for 15 stations. To give them another order, carry them on the Remote page.

### Listen on the NUC itself

Plug a speaker into the machine the dashboard runs on and choose **NUC** at the top. It plays the same stations and [your own music](#play-your-own-music), through the output your system uses. Its volume works within the volume of the system. The music stops when the dashboard restarts.

**NUC** also shows with nothing plugged in, as long as the machine has a sound output.

## Play your own music

Have a folder with music, on this machine or on a drive in your network? Open Settings, **Music**, **Your own music**. Tap **Add a folder**, walk to it, tap **Use this one**, and turn on the switch. Then choose **NUC** on the Remote page and tap **Music**.

![Remote, Music: a list of artists with the letters A to Z above it, and the song that plays](../images/remote-music.webp)

- Tap an artist, an album and a song. The rest of the album follows.
- Slide along the letters to get through a long list.
- The magnifying glass searches artists, albums and songs. The crossed arrows play what you see in any order.

### Which folders to choose

It expects folders like `Artist/Album/Artist - Title.mp3`. Choose the folder that holds the artists. A folder with a folder for each song becomes one list. You can add six folders, and each one can hold MP3, FLAC, Ogg, Opus, M4A, AAC, WAV and WMA files.

Folders with samples or backups in between? Give their names under **Leave out folders with these names**.

A drive in your network has to be mounted by your system first. The dashboard opens files the way any program on this machine does.

### How it finds new music

The first look takes about a minute for 30,000 songs on a network drive, and then you can start. After that it reads what the files say about themselves, for the order of the songs on an album. That can take a few hours, and goes on by itself after a restart.

It looks for new music at night. **Look again** does it now. When the drive is off, the list stays, and songs play again once the drive is back. Your files are only read, never changed.

Your own music plays on this machine only, not on a TV or another speaker.

## Use a TV remote

An Android or Google TV gets arrows, volume and apps. The first time, the TV shows a code of six characters. Type it on the dashboard once.

## A device is missing

It has to be on the same network, and your firewall has to let its announcements in: `sudo ufw allow 5353/udp`.
