# Your own pages

Add up to eight pages with the widgets you choose. For figures, charts and buttons of your own, [let the assistant design one](views.md).

![A page of its own with four widgets: a clock, the weather, a note and three websites](../images/own-page.webp)

## Make one

Pull down the shade, tap **Arrange**, then **Add page**. Tap a ready-made page and it is there:

![Add a page: Photos, Family, Desk, Morning and Health as they would look now, and a card to make your own](../images/add-page.webp)

| Page | What is on it |
| --- | --- |
| Photos | Your pictures, over the whole page |
| Family | Clock, weather, calendar and photos |
| Desk | A note, a timer and the clock |
| Morning | News, weather and calendar |
| Health | Processor, network, containers and websites |

Hold a widget to swap it. With **Make your own** you choose the name, the layout and then a widget for every place. These are the widgets:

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

![Arrange: the pages with their times, and switches to hide them](../images/arrange.webp)

**Arrange** also has the order of all pages, how long each one stays, and which one is the main page. The dashboard starts with that page and comes back to it. A page with the time "only when opened" doesn't turn up by itself; hidden pages leave the bar as well.

## Groups in the bar

System, Controls, Containers, Network, Logs and AI share one name in the bar: **Server**. Tap it for their own names, and the arrow for the others. The word turns amber or red when something on one of those pages needs attention. A swipe comes past all pages, one after the other.

A group gets one turn when the pages turn by themselves, for its first page that has a time. The bar keeps the name of the group then. To see another page of the group as well, give that page a time of its own in **Arrange**.

![Containers: the bar shows an arrow back and the names of the pages under Server](../images/containers.webp)

You can have four groups. In **Arrange**, open **Groups** to add one, give it another name or delete it:

![Arrange, Groups: two groups, each with the names of its pages](../images/groups.webp)

To put a page in a group or take it out, tap that page. The pages of a deleted group go back in the bar.

The bar has room for 15 names, and a group for 14 pages. When the bar is full, put a page in a group first.

Server is a group like the others: rename it, or delete it when you want all names in the bar. A group with one page shows the name of that page.

Holding the bar with the names of the pages opens **Arrange** as well. Carry a page there to another place.

## The same from a terminal

```bash
scripts/nucdash widgets
scripts/nucdash group add Reading news calendar
scripts/nucdash group list
scripts/nucdash page group markets reading
scripts/nucdash page group ai none     # AI in the bar itself
scripts/nucdash page move reading 2    # All pages of the group
scripts/nucdash page move ai after reading
scripts/nucdash page add Kitchen quarters clock weather note sites
scripts/nucdash page time news 5m
scripts/nucdash page main calendar
```
