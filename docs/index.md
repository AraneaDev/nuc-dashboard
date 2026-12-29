---
layout: home
title: NUC Dashboard
titleTemplate: false
hero:
  name: NUC Dashboard
  text: "Your home server on a small touch screen."
  tagline: "One sentence says whether anything needs you. Behind it are your containers, calendar, music and an AI assistant, and your phone is the remote control."
  actions:
    - theme: brand
      text: Install it
      link: /get-started/install
    - theme: alt
      text: See the pages
      link: /use/pages
---

<div class="kn-frame">

![Home: a large clock, the weather, and the sentence "Everything is running normally" above four figures](images/home.webp)

</div>
<div class="kn-caption">Every picture in this manual shows made-up data.</div>

## Install it with one line

On Ubuntu 24.04 or Debian 12, or newer:

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash
```

[Install](get-started/install.md) says what that does, and how to try it in a window first.

## Use your phone as the remote control

![Three screens of the phone app: the page the dashboard shows, the music with radio stations, and the conversation with the assistant](images/phone.webp)

Swipe a page on the phone and the screen on the wall follows. [The phone app](use/phone.md) works at home, and [away from home](use/away.md) through WireGuard.

## Ask what is going on

![The assistant beside Home. It answers a question about the server and waits for a yes before it starts a container](images/chat.webp)

Tap anywhere with two fingers. [The assistant](use/assistant.md) uses the agent you already have: Claude Code, Codex or Antigravity. What acts on your server waits for your yes.
