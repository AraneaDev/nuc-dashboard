"""
The phone app's server: the page itself, and everything it asks and tells under /api/.

It runs on a thread of its own. RemoteBridge stands between that and the window: the window puts there what phones may
see, and what a phone wants comes out as a signal.
"""

import asyncio
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import Future

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PyQt6.QtCore import QObject, QThread, pyqtSignal

from away import Away
from calendars import CalendarBook
from desk import LONGEST, LONGEST_NOTE, left_of
from files import kept
from hearing import LONGEST as LONGEST_SPEECH
from pagebook import BUILT_IN, Refused
from pairing import PairingError, PairingManager
from phone_state import build_live, build_phone
from photos import LARGEST as LARGEST_PHOTO
from photos import Photos
from reminders import LONGEST_TEXT
from screen_remote import SCREEN_ACTIONS, fits
from ui.board.photo import photo_for_phone

logger = logging.getLogger(__name__)

PORT = 8081
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "ui", "templates")
ASSET_DIR = os.path.join(BASE_DIR, "assets")

COOKIE = "nuc_device"
COOKIE_MAX_AGE = 400 * 24 * 3600  # The longest browsers allow
PUBLIC_API = {'/api/pair/start', '/api/pair/confirm', '/api/pair/cancel'}

ICONS = {'icon', 'icon-192', 'icon-512', 'icon-maskable', 'apple-touch-icon'}
CONTAINER_ACTIONS = {'start', 'stop', 'restart'}
SYSTEM_ACTIONS = {'reboot', 'shutdown', 'update', 'restart-docker', 'restart-app'}
REMOTE_ACTIONS = {'play-pause', 'next', 'previous', 'stop', 'volume', 'station', 'key', 'app'}
TV_KEYS = {'POWER', 'HOME', 'BACK', 'DPAD_UP', 'DPAD_DOWN', 'DPAD_LEFT', 'DPAD_RIGHT', 'DPAD_CENTER',
           'VOLUME_UP', 'VOLUME_DOWN', 'VOLUME_MUTE', 'MEDIA_PLAY_PAUSE'}
# What each chat action needs in its body
CHAT_ACTIONS = {'send': {'text': str}, 'answer': {'id': int, 'yes': bool}, 'undo': {'id': int}, 'agent': {'agent': str},
                'stop': {}, 'new': {}}
REMINDER_ACTIONS = {'add': {'text': str, 'at': str, 'every': str}, 'done': {'id': str}, 'later': {'id': str, 'seconds': int},
                    'remove': {'id': str}}
SHARED = {'title': 200, 'text': 4000, 'link': 2000, 'photo': 40}        # What can be shared, and its longest
DESK_ACTIONS = {'timer': int, 'add': int, 'pause': None, 'resume': None, 'stop': None, 'note': str}      # And what goes with each
LIVE_S, STILL_THERE_S = 0.1, 10      # How often a phone's live connection looks for news, and says that it still is there
# What asks for the PIN when a phone is away: everything that interrupts the server, or leaves nobody to come home to
PIN_CONTAINER, PIN_CONTROL, PIN_SCREEN = {'stop', 'restart'}, {'quit', 'restart'}, {'tap'}     # A tap can press any button
MUSIC_ROWS = 200             # At a time to a phone
HEARD_WAIT_S = 10            # How long the screen may take to act on what someone said
LONGEST_MESSAGE = 4000       # To the assistant


class RemoteBridge(QObject):
    """What phones may see and ask. PhoneLink connects the signals; the attributes are replaced as a whole, never changed,
    because the server reads them from its own threads."""

    sig_turn = pyqtSignal(int)              # 1 for the next page, -1 for the one before
    sig_show_page = pyqtSignal(int)         # A page's number
    sig_screen = pyqtSignal(str, object)    # One of SCREEN_ACTIONS and what goes with it
    sig_quit_app = pyqtSignal()
    sig_system_action = pyqtSignal(str)     # One of SYSTEM_ACTIONS
    sig_container_action = pyqtSignal(str, str)     # One of CONTAINER_ACTIONS, container id
    sig_speedtest = pyqtSignal()
    sig_remote = pyqtSignal(str, str, str)  # Device id, one of REMOTE_ACTIONS, value
    sig_music = pyqtSignal(tuple, int, bool)    # A place in the library, a song in it or 0, and whether to shuffle
    sig_chat = pyqtSignal(str, dict)        # One of CHAT_ACTIONS and its body
    sig_heard = pyqtSignal(str, bool, object)   # What someone said, whether the screen goes along, and a Future for the answer
    sig_desk = pyqtSignal(str, object)      # One of DESK_ACTIONS and what goes with it
    sig_reminder = pyqtSignal(str, dict)    # One of REMINDER_ACTIONS and its body
    sig_share = pyqtSignal(dict)            # Something to show: title, text, link and photo
    sig_pair_code = pyqtSignal(str, str)    # Phone name, code to show on the dashboard
    sig_pair_done = pyqtSignal(bool)        # True when paired, False when given up
    sig_away = pyqtSignal(str)              # Name of a phone that comes in from outside

    def __init__(self, pairing=None):
        super().__init__()
        self.pairing = pairing or PairingManager()
        self.away = None            # Away and the PinStore, set by the app
        self.pin = None
        self.latest_data = {}
        self._lock = threading.Lock()
        # Set by the app: alert thresholds and a blocking container log reader
        self.thresholds = dict
        self.container_logs = None
        self.devices = list   # TVs and speakers that are on
        self.library = None   # People's own music, set by the app
        self.hearing = None   # Hearing, for phones that talk
        self.stations = list  # Radio: names and addresses
        self.kiosk_page = 0
        self.screen = {}            # ScreenRemote.state()
        self.desk = {'note': "", 'timer': {'state': 'idle', 'length': 0, 'ends': 0, 'left': 0}}    # Desk.snapshot()
        self.own = []               # Pages people made: id, layout and widgets
        self.calendars = CalendarBook("")      # The app puts its own ones here
        self.photos = Photos("")
        self.chat = {}              # Chat.snapshot(), replaced as a whole
        self.pages = [(p.id, p.name) for p in BUILT_IN]
        self.order = [p.id for p in BUILT_IN]       # As in the bar on the screen, hidden ones last
        self.hidden = []
        self.reminders = {'due': [], 'all': []}     # Reminders.due() and .all()
        self.speedtest = {'running': False}
        self.action = {'id': 0}

    def update_data(self, data: dict):
        """The newest snapshot of the worker."""
        with self._lock:
            self.latest_data = data

    def get_data(self):
        """None until the worker's first round is over."""
        with self._lock:
            return self.latest_data

    def set_speedtest(self, **fields):
        """running, failed, down, up, ping, when and history; ones that aren't given stay as they are."""
        with self._lock:
            self.speedtest = {**self.speedtest, **fields}

    def set_action(self, message: str, state: str):
        """state: 'busy', 'done' or 'failed'. Each call gets a new id so remotes notice it."""
        with self._lock:
            self.action = {'id': self.action['id'] + 1, 'message': message, 'state': state,
                           'at': time.time()}


class ApiServerThread(QThread):
    """Serves until the dashboard ends."""

    def __init__(self, bridge: RemoteBridge):
        super().__init__()
        self.bridge = bridge
        self.app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.templates = Jinja2Templates(directory=TEMPLATE_DIR)
        self.app.mount("/assets", StaticFiles(directory=ASSET_DIR), name="assets")
        self._guard()
        self._pairing_routes()
        self._file_routes()
        self._dashboard_routes()
        self._assistant_and_desk_routes()
        self._hearing_routes()
        self._photo_routes()
        self._music_routes()
        self._away_routes()

    @staticmethod
    async def _body_of(request: Request) -> dict:
        """What came along, or nothing when that isn't a JSON object."""
        try:
            body = await request.json()
        except ValueError:
            body = None
        return body if isinstance(body, dict) else {}

    def _guard(self):
        @self.app.middleware("http")
        async def require_paired_phone(request: Request, call_next):
            # The page, icons and certificate are public; everything under /api/ is not
            path = request.url.path
            if path.startswith("/api/") and path not in PUBLIC_API and not self.bridge.pairing.check(request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "Pair this phone first"}, status_code=401)
            if path.startswith("/api/") and self._is_away(request):
                if path in PUBLIC_API:
                    return JSONResponse({"detail": "Pair this phone at home, with WireGuard turned off."}, status_code=403)
                device = self.bridge.pairing.who(request.cookies.get(COOKIE))
                if not self.bridge.away or not self.bridge.away.lets_in(request.client.host, device):
                    return JSONResponse({"detail": "This phone has no way in from outside"}, status_code=401)
                if self.bridge.away.arrives(device):
                    self.bridge.sig_away.emit(next((d['name'] for d in self.bridge.pairing.devices() if d['id'] == device), "A phone"))
            return await call_next(request)

    @staticmethod
    def _is_away(request: Request) -> bool:
        return Away.covers(request.client.host if request.client else None)

    def _needs_pin(self, request: Request):
        """Stop here when this phone is away and didn't give the PIN lately. The page then asks for it and tries again."""
        if self._is_away(request) and not self.bridge.away.unlocked(self.bridge.pairing.who(request.cookies.get(COOKIE)) or ""):
            has_pin = bool(self.bridge.pin and self.bridge.pin.is_set)
            raise HTTPException(403, {'pin': has_pin, 'text': "Away from home this needs the PIN." if has_pin
                                      else "Away from home this needs a PIN. Set one on the dashboard first."})

    def _away_routes(self):
        @self.app.post("/api/away/unlock")
        async def unlock(request: Request):
            """The PIN, for ten minutes of everything that interrupts the server."""
            pin = (await self._body_of(request)).get('pin')
            if not self._is_away(request):
                return {"status": "ok"}         # At home nothing asks for it
            if type(pin) is not str or not re.fullmatch(r"[0-9]{4}", pin) or not self.bridge.pin:
                raise HTTPException(422, "That is not a PIN")
            device = self.bridge.pairing.who(request.cookies.get(COOKIE))
            wrong = await run_in_threadpool(self.bridge.away.unlock, device, pin, self.bridge.pin)
            if wrong:
                raise HTTPException(422, wrong)
            return {"status": "ok"}

    def _pairing_routes(self):
        @self.app.post("/api/pair/start")
        async def pair_start(request: Request):
            name = (await self._body_of(request)).get("name")
            try:
                request_id, code = self.bridge.pairing.start(name)
            except PairingError as e:
                raise HTTPException(429, str(e)) from None
            self.bridge.sig_pair_code.emit(str(name or "Phone")[:40], code)
            return {"request": request_id}

        @self.app.post("/api/pair/confirm")
        async def pair_confirm(request: Request):
            body = await self._body_of(request)
            try:
                token = self.bridge.pairing.confirm(body.get("request", ""), body.get("code", ""))
            except PairingError as e:
                raise HTTPException(403, str(e)) from None
            self.bridge.sig_pair_done.emit(True)
            response = JSONResponse({"status": "ok"})
            # Strict SameSite also stops other sites from sending actions through the phone
            response.set_cookie(COOKIE, token, max_age=COOKIE_MAX_AGE, httponly=True,
                                secure=True, samesite="strict")
            return response

        @self.app.post("/api/pair/cancel")
        async def pair_cancel(request: Request):
            request_id = (await self._body_of(request)).get("request")
            if request_id:
                self.bridge.pairing.cancel(str(request_id))
                self.bridge.sig_pair_done.emit(False)
            return {"status": "ok"}

    def _file_routes(self):
        """The app itself, and the certificate to trust."""
        @self.app.get("/", response_class=HTMLResponse)
        async def index(request: Request):
            return self.templates.TemplateResponse(request, "mobile.html")

        @self.app.get("/manifest.json")
        async def manifest():
            return FileResponse(os.path.join(TEMPLATE_DIR, "manifest.json"), media_type="application/manifest+json")

        @self.app.get("/sw.js")
        async def service_worker():
            return FileResponse(os.path.join(TEMPLATE_DIR, "sw.js"), media_type="application/javascript")

        @self.app.get("/ca.crt")
        async def ca_certificate():
            # Public half of the local CA from scripts/make-certs.sh, for installing on phones
            path = kept("ca", "ca.crt")
            if not os.path.exists(path):
                raise HTTPException(404, "No local CA yet. Run scripts/make-certs.sh on the NUC.")
            return FileResponse(path, media_type="application/x-x509-ca-cert", filename="nuc-dashboard-ca.crt")

        @self.app.get("/{name}.png")
        async def icon(name: str):
            if name not in ICONS:
                raise HTTPException(404, "No such icon")
            return FileResponse(os.path.join(TEMPLATE_DIR, f"{name}.png"), media_type="image/png")

        @self.app.get("/favicon.ico")
        async def favicon():
            return FileResponse(os.path.join(TEMPLATE_DIR, "icon.png"), media_type="image/png")

    async def _live(self, request: Request):
        """Events for one phone, until it goes away or is removed."""
        shown, talk, quiet, checked = None, None, 0.0, time.monotonic()
        while not await request.is_disconnected():
            now, chat = build_live(self.bridge), self.bridge.chat
            if now != shown:
                shown, quiet = now, 0.0
                # Clocks differ, so a phone gets what is left instead of when it ends
                timer = {'state': now['timer']['state'], 'length': now['timer']['length'], 'left': left_of(now['timer'], time.time())}
                yield f"event: now\ndata: {json.dumps({**now, 'timer': timer})}\n\n"
            if chat is not talk:
                talk, quiet = chat, 0.0
                yield f"event: chat\ndata: {json.dumps(chat)}\n\n"
            await asyncio.sleep(LIVE_S)
            quiet += LIVE_S
            if time.monotonic() - checked >= STILL_THERE_S:         # However much there is to tell
                checked = time.monotonic()
                if not self.bridge.pairing.check(request.cookies.get(COOKIE)):
                    return
            if quiet >= STILL_THERE_S:
                quiet = 0.0
                yield ": still here\n\n"

    def _dashboard_routes(self):
        """Looking, and what the pages can do."""
        @self.app.get("/api/stats")
        async def get_stats():
            return self.bridge.get_data()

        @self.app.get("/api/state")
        def get_state():
            return build_phone(self.bridge.get_data(), self.bridge)

        @self.app.get("/api/live")
        async def live(request: Request):
            """What changes from moment to moment, sent as soon as it does."""
            return StreamingResponse(self._live(request), media_type="text/event-stream",
                                     headers={'Cache-Control': "no-store", 'X-Accel-Buffering': "no"})

        @self.app.post("/api/screen/{action}")
        async def screen_action(action: str, request: Request):
            if action not in SCREEN_ACTIONS:
                raise HTTPException(404, "Unknown action")
            value = (await self._body_of(request)).get('value')
            if not fits(action, value):
                raise HTTPException(422, "That is not right")
            if action in PIN_SCREEN:
                self._needs_pin(request)
            self.bridge.sig_screen.emit(action, value if SCREEN_ACTIONS[action] else None)
            return {"status": "ok"}

        @self.app.post("/api/control/page/{page}")
        async def show_page(page: str):
            ids = [key for key, _ in self.bridge.pages]
            if page in ids:
                index = ids.index(page)
            elif re.fullmatch(r"[0-9]{1,3}", page) and int(page) < len(ids):
                index = int(page)     # A phone that still has the app from before pages had ids
            else:
                raise HTTPException(404, "No such page")
            self.bridge.sig_show_page.emit(index)
            return {"status": "ok"}

        @self.app.post("/api/control/{action}")
        async def post_control(action: str, request: Request):
            if action in PIN_CONTROL:
                self._needs_pin(request)
            if action in ("next", "prev"):
                self.bridge.sig_turn.emit(1 if action == "next" else -1)
            elif action == "restart":
                self.bridge.sig_system_action.emit('restart-app')
            elif action == "quit":
                self.bridge.sig_quit_app.emit()
            else:
                raise HTTPException(404, "Unknown action")
            return {"status": "ok"}

        @self.app.post("/api/docker/{action}/{container_id}")
        async def docker_control(action: str, container_id: str, request: Request):
            if action not in CONTAINER_ACTIONS:
                raise HTTPException(404, "Unknown container action")
            if action in PIN_CONTAINER:
                self._needs_pin(request)
            self.bridge.sig_container_action.emit(action, container_id)
            return {"status": "ok"}

        @self.app.get("/api/docker/logs/{container_id}", response_class=PlainTextResponse)
        def container_logs(container_id: str):
            if not self.bridge.container_logs:
                raise HTTPException(503, "Container logs are not available")
            return self.bridge.container_logs(container_id) or ""

        @self.app.post("/api/remote/{device}/{action}")
        async def remote_control(device: str, action: str, value: str = ""):
            if action not in REMOTE_ACTIONS or (action == 'key' and value not in TV_KEYS) \
                    or (action == 'volume' and not re.fullmatch(r"[0-9]{1,3}", value)):
                raise HTTPException(404, "Unknown remote action")
            if not any(d.id == device for d in self.bridge.devices()):
                raise HTTPException(404, "That device is off")
            self.bridge.sig_remote.emit(device, action, value)
            return {"status": "ok"}

        @self.app.post("/api/speedtest")
        async def speedtest():
            self.bridge.sig_speedtest.emit()
            return {"status": "ok"}

        @self.app.post("/api/system/{action}")
        async def system_action(action: str, request: Request):
            if action not in SYSTEM_ACTIONS:
                raise HTTPException(404, "Unknown system action")
            self._needs_pin(request)
            self.bridge.sig_system_action.emit(action)
            return {"status": "ok"}

    def _assistant_and_desk_routes(self):
        @self.app.get("/api/chat")
        async def get_chat():
            return self.bridge.chat

        @self.app.post("/api/chat/{action}")
        async def chat_action(action: str, request: Request):
            needs = CHAT_ACTIONS.get(action)
            if needs is None:
                raise HTTPException(404, "Unknown chat action")
            body = await self._body_of(request)
            if any(type(body.get(key)) is not kind for key, kind in needs.items()) or len(str(body.get('text', ""))) > LONGEST_MESSAGE:
                raise HTTPException(422, "That message is not right")
            sent = {key: body[key] for key in needs}
            if action == 'answer' and sent['yes']:      # A yes to an agent can do the same things
                self._needs_pin(request)
            if action == 'send' and body.get('about') in ['screen', *(key for key, _ in self.bridge.pages)]:
                sent['about'] = body['about']
            self.bridge.sig_chat.emit(action, sent)
            return {"status": "ok"}

        @self.app.post("/api/desk/{action}")
        async def desk_action(action: str, request: Request):
            if action not in DESK_ACTIONS:
                raise HTTPException(404, "Unknown action")
            kind, value = DESK_ACTIONS[action], (await self._body_of(request)).get('value')
            if kind and type(value) is not kind or kind is int and not 0 < value <= LONGEST or kind is str and len(value) > LONGEST_NOTE:
                raise HTTPException(422, "That is not right")
            self.bridge.sig_desk.emit(action, value if kind else None)
            return {"status": "ok"}

        @self.app.post("/api/reminders/{action}")
        async def reminder_action(action: str, request: Request):
            needs = REMINDER_ACTIONS.get(action)
            if needs is None:
                raise HTTPException(404, "Unknown action")
            body = await self._body_of(request)
            if any(type(body.get(key)) is not kind for key, kind in needs.items()) or len(str(body.get('text', ""))) > LONGEST_TEXT:
                raise HTTPException(422, "That is not right")
            self.bridge.sig_reminder.emit(action, {key: body[key] for key in needs})
            return {"status": "ok"}

        @self.app.post("/api/share")
        async def share(request: Request):
            """Show something on the dashboard: a link, a text, or a photo that was sent before."""
            body = await self._body_of(request)
            sent = {key: str(body.get(key) or "").strip()[:most] for key, most in SHARED.items()}
            if not sent['link']:        # Many apps put the link in the text
                found = re.search(r"https?://\S+", sent['text'])
                if found:
                    sent['link'], sent['text'] = found[0], sent['text'].replace(found[0], "").strip()
            if sent['link'] and not re.match(r"https?://[^\s/]+", sent['link']) or sent['photo'] and not self.bridge.photos.path_of(sent['photo']):
                raise HTTPException(422, "That can't be shown")
            if not (sent['link'] or sent['text'] or sent['photo']):
                raise HTTPException(422, "There is nothing to show")
            self.bridge.sig_share.emit(sent)
            return {"status": "ok"}

        @self.app.post("/api/calendar/{action}")
        async def calendar_action(action: str, request: Request):
            body, book = await self._body_of(request), self.bridge.calendars

            def say(key: str) -> str:
                return str(body.get(key) or "")
            try:
                if action == 'add':
                    book.add(say('name'), say('url'), say('color'))
                elif action == 'remove':
                    book.remove(say('id'))
                elif action == 'paint':
                    book.paint(say('id'), say('color'))
                elif action == 'agent' and say('agent') in [a['id'] for a in self.bridge.chat.get('agents') or []]:
                    book.allow(say('agent'), body.get('on') is True)
                else:
                    raise HTTPException(404, "Unknown action")
            except Refused as e:
                raise HTTPException(422, str(e)) from None
            return {"status": "ok"}

    def _music_routes(self):
        def library():
            if not self.bridge.library or not self.bridge.library.enabled:
                raise HTTPException(404, "Your own music is off")
            return self.bridge.library

        def place_of(value) -> tuple:
            if not isinstance(value, list) or len(value) > 3 or not all(isinstance(v, str) and len(v) <= 300 for v in value):
                raise HTTPException(422, "That place is not right")
            return tuple(value)

        @self.app.get("/api/music")
        def browse_music(place: str, start: int = 0):
            try:
                where = place_of(json.loads(place))
            except ValueError:
                raise HTTPException(422, "That place is not right") from None
            found = library().browse(where)
            start = max(0, start)
            return {'name': found.name, 'about': found.about, 'total': len(found.rows), 'rows': [
                {'name': r.name, 'note': r.note, 'go': list(r.go), 'song': r.song} for r in found.rows[start:start + MUSIC_ROWS]]}

        @self.app.post("/api/music/play")
        async def play_music(request: Request):
            body = await self._body_of(request)
            place, song = place_of(body.get('place')), body.get('song', 0)
            library()
            if type(song) is not int or not 0 <= song < 2 ** 31:
                raise HTTPException(422, "That song is not right")
            self.bridge.sig_music.emit(place, song, body.get('shuffle') is True)
            return {"status": "ok"}

        @self.app.get("/api/music/cover/{song}")
        def music_cover(song: int):
            path = library().cover(song) if 0 < song < 2 ** 31 else None
            if not path:
                raise HTTPException(404, "There is no cover")
            with open(path, "rb") as f:
                return Response(f.read(), media_type="image/jpeg", headers={'Cache-Control': "private, max-age=86400"})

    def _hearing_routes(self):
        @self.app.post("/api/hear/ready")
        async def about_to_talk():
            """A finger is on the button."""
            if self.bridge.hearing:
                self.bridge.hearing.wake()
            return {"status": "ok"}

        @self.app.post("/api/hear")
        async def hear(request: Request, about: bool = False):
            """Speech, as 16,000 samples of 16 bits a second. It stays in memory and is gone after this."""
            if not self.bridge.hearing:
                raise HTTPException(404, "The dashboard can't listen")
            sound = bytearray()
            async for piece in request.stream():
                sound += piece
                if len(sound) > LONGEST_SPEECH:
                    raise HTTPException(413, "That was too long. Half a minute is the most.")
            try:
                text = await run_in_threadpool(self.bridge.hearing.write_down, bytes(sound))
            except Refused as e:
                raise HTTPException(422, str(e)) from None
            if not any(c.isalnum() for c in text):
                return {'heard': "", 'kind': 'nothing', 'text': "I heard nothing. Hold the button while you talk."}
            answer = Future()
            self.bridge.sig_heard.emit(text, about, answer)
            try:
                return {'heard': text, **await run_in_threadpool(answer.result, HEARD_WAIT_S)}
            except TimeoutError:
                answer.cancel()     # Then it isn't done later either
                return {'heard': text, 'kind': 'failed', 'text': "The dashboard didn't answer in time."}

    def _photo_routes(self):
        @self.app.get("/api/photos")
        def get_photos():
            photos = self.bridge.photos
            return {'version': photos.version, 'photos': [{'id': k, 'mine': photos.can_remove(k)} for k in photos.all()]}

        @self.app.get("/api/photos/{key}")
        def get_photo(key: str):
            path = self.bridge.photos.path_of(key)
            if not path or not os.path.isfile(path):
                raise HTTPException(404, "That photo is gone")
            data = photo_for_phone(path)
            if not data:
                raise HTTPException(404, "That photo can't be shown")
            return Response(data, media_type="image/jpeg", headers={'Cache-Control': "private, max-age=86400"})

        @self.app.post("/api/photos")
        async def add_photo(request: Request):
            data = bytearray()
            async for piece in request.stream():
                data += piece
                if len(data) > LARGEST_PHOTO:
                    raise HTTPException(413, "That photo is too large.")
            try:
                key = await run_in_threadpool(self.bridge.photos.add, bytes(data))
            except Refused as e:
                raise HTTPException(422, str(e)) from None
            return {"status": "ok", "id": key}

        @self.app.post("/api/photos/{key}/remove")
        def remove_photo(key: str):
            try:
                self.bridge.photos.remove(key)
            except Refused as e:
                raise HTTPException(422, str(e)) from None
            return {"status": "ok"}

    def run(self):
        """Without a certificate, or with the port taken, there is no phone app; the dashboard itself goes on."""
        certificate, key = kept("certs", "cert.pem"), kept("certs", "key.pem")
        if not (os.path.exists(certificate) and os.path.exists(key)):
            logger.warning("No phone app: there is no certificate yet. Run scripts/make-certs.sh and restart the dashboard.")
            return
        try:
            uvicorn.run(self.app, host="0.0.0.0", port=PORT, log_level="error", ssl_keyfile=key, ssl_certfile=certificate,
                        proxy_headers=False)        # Where someone comes from is never up to what they say
        except (Exception, SystemExit) as e:       # An exception that leaves a QThread ends the whole program
            logger.error(f"The phone app stopped: {type(e).__name__}: {e}")
