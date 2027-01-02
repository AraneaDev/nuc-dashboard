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

4. Restart the dashboard, on its Controls page or with `systemctl --user restart dashboard.service`.

Phones follow when you open the app again.

## Backgrounds to choose from

Fourteen come with the dashboard. Put the name of one in the file:

```json
{
  "background": "aurora"
}
```

![The fourteen backgrounds with their names, as dark as they are behind the pages](../images/backgrounds.webp)

| Name | What you see |
| --- | --- |
| `black-signal` | The usual one: a monolith in a desert |
| `neural-deck` | A control room at night |
| `silent-vault` | An archive under the ground |
| `deep-current` | A city under water |
| `polar-freight` | A ship in the ice |
| `echo-basin` | Radio dishes by a salt lake |
| `glass-tide` | A cave with a lit sea |
| `vector-garden` | Wind turbines over dark hills |
| `quiet-singularity` | An experiment in a dark hall |
| `ghost-weaver` | The Aranea spider in a rock |
| `plates` | Painted: panes of glass with your corners |
| `contours` | Painted: the lines of a map |
| `aurora` | Painted: northern lights over hills |
| `web` | Painted: a spider web with drops |

The painted ones are drawn in your `accent` and `second` colour, so they go with everything, and `plates` also takes your [corners](#the-corners). The pictures come from
[Aranea Desktop](https://github.com/AraneaDev/aranea-desktop) and take on the hue of another `accent`. All of them are as dark as it takes to read text on them.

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

### Deep water

Round and cut in turn.

![Deep water: Home and the Settings sheet](../images/style-deep-water.webp)

```json
{
  "background": "deep-current",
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

### Spider

The usual colours and corners, with another picture.

![Spider: Home and the Settings sheet](../images/style-spider.webp)

```json
{
  "background": "ghost-weaver"
}
```

## Back to how it was

Remove `~/.nuc-dashboard/look.json` and restart the dashboard. A [backup](../help/backup.md) holds your colours, your corners and the name of the picture, but not the picture itself.
