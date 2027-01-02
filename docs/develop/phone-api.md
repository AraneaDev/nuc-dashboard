# Phone API

The phone app talks to the dashboard over HTTPS on port 8081. There is no promise that these requests stay the same between versions.

Everything answers only to a paired phone. The app listens to `GET /api/live`, which sends an event as soon as something changes, and
reads `GET /api/state` for the rest now and then; `GET /api/stats` gives the raw figures. The rest:

| Request | What it does |
| --- | --- |
| `POST /api/control/page/{id or number}` | Shows a page on the NUC |
| `POST /api/control/{next, prev, restart, quit}` | Turns a page there, or restarts or closes the dashboard |
| `POST /api/screen/{action}` with `{"value": …}` | Uses what the NUC shows: `pause`, `dark`, `close`, `scroll`, `story`, `read`, `range`, `quote`, `filter`, `open`, `type`, `enter`, `move`, `tap`, `wheel` |
| `POST /api/share` | Shows a `text`, a `link` or a `photo` that was sent before |
| `POST /api/reminders/{add, done, later, remove}` | Reminders |
| `POST /api/docker/{start, stop, restart}/{id}` | Controls a container |
| `GET /api/report` | The [report](../help/report.md) that was made on the screen, or 404 |
| `GET /api/docker/logs/{id}` | The last lines of a container |
| `POST /api/remote/{device}/{play-pause, next, previous, stop, volume, station, key, app}?value=` | Controls a TV or speaker |
| `POST /api/speedtest` | Measures the NUC's connection |
| `POST /api/system/{reboot, shutdown, update, restart-docker, restart-app}` | Does this to the server, without asking again |
| `GET /api/chat`, `POST /api/chat/{send, answer, undo, agent, stop, new}` | The conversation with the assistant |
| `POST /api/desk/{timer, add, pause, resume, stop, note}` | The timer (in seconds) and the note |
| `POST /api/calendar/{add, remove, paint, agent}` | Adds, removes and colours calendars, and says which agent may read them |
| `POST /api/hear/ready`, `POST /api/hear` | Loads the model for speech; then takes at most 30 seconds of sound, 16,000 samples of 16 bits a second, and says what it heard and did |
| `GET` and `POST /api/photos`, `GET /api/photos/{id}`, `POST /api/photos/{id}/remove` | Lists, adds, shows and removes photos |
| `GET /api/background` | The picture behind everything, as a JPEG, in the colours of `look.json` |

A request from a phone that isn't paired gets status 401. Coming in [from outside](../use/away.md), a request that interrupts the server also needs the PIN.
