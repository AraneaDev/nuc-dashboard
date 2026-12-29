# Install

NUC Dashboard was made for an Intel NUC with an 8 inch touch screen, and runs on any Linux PC with a screen.

## What you need

- Ubuntu 24.04 or Debian 12, or newer. Other systems work when you install the packages yourself and have Python 3.11 or newer.
- A desktop session on the machine itself. The dashboard draws on that screen, not in a browser.
- A user who may use `sudo`, for the system packages.

The dashboard is drawn for 1280x720 and scaled to the screen it finds. A 16:9 screen is filled completely; others get a black edge.

## Install it

Run this as the user who logs in on the screen, not as root:

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash
```

It does four things:

1. It downloads the program to `~/nuc-dashboard`.
2. It installs the system packages that are missing, and the Python packages in a folder of their own.
3. It makes a certificate for the [phone app](../use/phone.md).
4. It starts the dashboard, now and after every login.

To look at the script first, clone the [repository](https://github.com/AraneaDev/nuc-dashboard) and run `./install.sh` in it. For another folder, set `NUCDASH_DIR`.

## Try it in a window

This installs everything without starting it by itself:

```bash
wget -qO- https://raw.githubusercontent.com/AraneaDev/nuc-dashboard/master/install.sh | bash -s -- --no-start
~/nuc-dashboard/run.sh --window
```

## Keep the screen on

For a screen that always shows the dashboard, change three things in the settings of your desktop:

- turn on automatic login
- turn off the lock screen
- turn off the blank screen

The dashboard [goes dark at night](../use/reminders.md#the-dark-screen) by itself.

Next: [First steps](first-steps.md).
