# Background, colours and corners

One file decides how the dashboard looks: `~/.nuc-dashboard/look.json`. It isn't there until you make it, and without it everything looks as it comes.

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

## A picture of your own

Copy a JPEG, PNG or WebP picture to `~/.nuc-dashboard` itself, not a link to it, and put its name in the file:

```json
{
  "background": "hills.jpg",
  "dim": 0.3
}
```

The picture fills the screen, and what doesn't fit is cut off at the sides or at the top and bottom. A picture of 1280x720 or larger looks best. A bright one
is darkened until you can read text on it; small lights, such as stars, stay. `dim` makes it darker than that, from 0 to 0.9.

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

Calendars keep the colours you gave them, and stations those of their logos.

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

## Back to how it was

Remove `~/.nuc-dashboard/look.json` and restart the dashboard. A [backup](../help/backup.md) holds your colours, your corners and the name of the picture, but not the picture itself.
