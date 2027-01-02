# Background, colours and corners

One file decides how the dashboard looks: `~/.nuc-dashboard/look.json`. It isn't there until you make it, and without it everything looks as it comes. To start from an example, go to [Styles to copy](#styles-to-copy).

![Home in four looks: amber, blue, with a picture of its own, and grey](../images/looks.webp)

## Change it

1. Make the file, with the colours and corners as they are now:

   ```bash
   cd ~/nuc-dashboard
   scripts/nucdash look new
   ```

2. Change what you like in `~/.nuc-dashboard/look.json`. Leave out what may stay as it is. This is enough to turn everything blue:

   ```json
   {
     "colors": { "accent": "#5cc8ff" }
   }
   ```

3. See whether everything in it can be used:

   ```bash
   scripts/nucdash look
   ```

4. Restart the dashboard, with **Controls** in the shade or with `systemctl --user restart dashboard.service`.

Phones follow when you open the app again.

## Backgrounds to choose from

Eleven come with the dashboard. Put the name of one in the file:

```json
{
  "background": "aurora"
}
```

![The eleven backgrounds with their names, as dark as they are behind the pages](../images/backgrounds.webp)

| Name | What you see |
| --- | --- |
| `black-signal` | A monolith in a desert |
| `plates` | Panes of glass with your corners |
| `contours` | The lines of a map |
| `aurora` | Northern lights over hills |
| `web` | A spider web with drops |
| `circuit` | A chip and its traces, which bend like your corners |
| `racks` | Cabinets full of servers |
| `horizon` | A plain with a low sun |
| `pulse` | Measurements, line behind line |
| `skyline` | A city at night by the water |
| `orbits` | Rings around a planet |

`black-signal` is the usual one, a picture of [Aranea Desktop](https://github.com/AraneaDev/aranea-desktop). The dashboard paints the others itself, for this screen: in your `accent` and
`second` colour, and quiet where Home has its words. In `plates`, `circuit`, `racks` and `skyline` you also see your [corners](#the-corners). All of them are as dark as it takes to read text on them.

## A picture of your own

Copy a JPEG, PNG or WebP picture to `~/.nuc-dashboard` itself, not a link to it, and put its name in the file:

```json
{
  "background": "hills.jpg",
  "dim": 0.3
}
```

The picture fills the screen, and what doesn't fit is cut off at the sides or at the top and bottom. A picture of 1280x720 or larger looks best. A bright one
is darkened until you can read text on it; small lights, such as stars, stay. `dim` makes it, or one of the backgrounds above, darker than that, from 0 to 0.9.

Only paired phones get to see the picture.

## The colours

Write a colour as `#rrggbb`. There are seven, and all others move along with them:

| Name | What it is for |
| --- | --- |
| `accent` | What is on, chosen or healthy |
| `second` | The other end of a lit edge, and the second line in a chart |
| `ground` | Behind everything |
| `glass` | Sheets, tiles and messages |
| `text` | What you read |
| `warning` | What needs attention |
| `fault` | What is broken |

When you leave `ground` and `glass` as they come, the ground, the glass and the usual picture take on its hue. Keep `accent` well apart from `warning` and `fault`, or you can't tell
a healthy container from a stopped one.

The dashboard stays dark: `ground` and `glass` can't be light, and `text` can't be dark. A colour that would be hard to read isn't used. The
dashboard says so when it starts, and `scripts/nucdash look` names each one.

Calendars keep the colours you gave them, and stations those of their logos. A station without one follows yours.

## The corners

Buttons and sheets come with the top left and bottom right corner cut off. Each corner can be `cut`, `round` or `square`:

![The same sheet with four kinds of corners: all round, the other two cut, all square, and round and cut in turn](../images/corners.webp)

```json
{
  "corners": {
    "top_left": "round",
    "top_right": "round",
    "bottom_right": "round",
    "bottom_left": "round",
    "size": 1.2
  }
}
```

A corner you leave out stays as it comes. `size` makes all of them smaller or larger, from 0.5 to 1.5; those of a sheet are always larger than those of a button.

They count for everything you press and everything that slides over the pages, also on phones. Two things differ: fields you type in on the screen can have
round corners, but not cut ones, and the ring of the TV remote stays round.

## Styles to copy

Six examples of a background, colours and corners together. Put the lines of one in `look.json`, in place of what is there.

### Amber terminal

Square and warm, on the lines of a map.

![Amber terminal: Home and the Settings sheet](../images/style-amber-terminal.webp)

```json
{
  "background": "contours",
  "colors": {
    "accent": "#ffb454",
    "second": "#ff8a3d"
  },
  "corners": {
    "top_left": "square",
    "top_right": "square",
    "bottom_right": "square",
    "bottom_left": "square"
  }
}
```

### Northern lights

Round and blue.

![Northern lights: Home and the Settings sheet](../images/style-northern-lights.webp)

```json
{
  "background": "aurora",
  "colors": {
    "accent": "#5cc8ff",
    "second": "#b58cff"
  },
  "corners": {
    "top_left": "round",
    "top_right": "round",
    "bottom_right": "round",
    "bottom_left": "round",
    "size": 1.4
  }
}
```

### Graphite

Almost without colour, so what needs attention stands out.

![Graphite: Home and the Settings sheet](../images/style-graphite.webp)

```json
{
  "background": "plates",
  "colors": {
    "accent": "#e6e6e6",
    "second": "#8a8a8a",
    "glass": "#202224",
    "ground": "#0b0c0d"
  },
  "corners": {
    "top_left": "round",
    "top_right": "round",
    "bottom_right": "round",
    "bottom_left": "round",
    "size": 0.7
  }
}
```

### Rose

The cut on the other two corners.

![Rose: Home and the Settings sheet](../images/style-rose.webp)

```json
{
  "background": "web",
  "colors": {
    "accent": "#ff9ecb",
    "second": "#8fb8ff",
    "glass": "#2a2038"
  },
  "corners": {
    "top_left": "square",
    "top_right": "cut",
    "bottom_right": "square",
    "bottom_left": "cut"
  }
}
```

### Night city

Round and cut in turn.

![Night city: Home and the Settings sheet](../images/style-night-city.webp)

```json
{
  "background": "skyline",
  "colors": {
    "accent": "#4fe3d6",
    "second": "#4a8cff"
  },
  "corners": {
    "top_left": "round",
    "top_right": "cut",
    "bottom_right": "round",
    "bottom_left": "cut"
  }
}
```

### Circuit

The usual colours and corners, with another background.

![Circuit: Home and the Settings sheet](../images/style-circuit.webp)

```json
{
  "background": "circuit"
}
```

## Back to how it was

Remove `~/.nuc-dashboard/look.json` and restart the dashboard. A [backup](../help/backup.md) holds your colours, your corners and the name of the picture, but not the picture itself.
