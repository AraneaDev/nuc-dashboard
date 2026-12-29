# Your own pages

Add up to four pages with the widgets you choose.

![A page of its own with four widgets: a clock, the weather, a note and three websites](../images/own-page.webp)

## Make one

Pull down the shade, tap **Arrange**, and add a page. Choose a layout, then a widget for every place. To swap a widget later, hold it.

| Widget | What it shows |
| --- | --- |
| AI usage | What is left of the limits of your AI agents |
| Server | The sentence of Home, with the figures |
| Clock, Weather, Calendar | What their pages show, smaller |
| Containers, Processor, Network | The figures of the server |
| News, Markets | The latest story, or the quotes |
| Timer | A countdown that also survives a restart |
| Note | One note, to write on the screen or a phone |
| Websites | Whether your websites answer; it looks every minute |
| Photos | Your pictures, one after the other |

## Order and times

**Arrange** also has the order of all pages, how long each one stays, and which one is the main page. The dashboard starts with that page and comes back to it. A page with the time "only when opened" doesn't turn up by itself; hidden pages leave the bar as well.

Holding the bar with the names of the pages opens **Arrange** as well. Carry a page there to another place.

## The same from a terminal

```bash
scripts/nucdash widgets
scripts/nucdash page add Kitchen quarters clock weather note sites
scripts/nucdash page time news 5m
scripts/nucdash page main calendar
```
