"""Local HTTP server for Pocket: the phone page and a small JSON API.

Every UI Automation call runs on one dedicated worker thread. HTTP handler
threads send work to that thread through a queue and wait for the result.
"""

import hmac
import http.cookies
import json
import queue
import secrets
import socket
import sys
import threading
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import reader as reader_module
from .checker import needs_confirmation
from .display import match_text_controls, pin_display
from .reader import ReaderError, ValueChangedError, normalise_breaks
from .writer import find_expanded_control, write_screen

DEFAULT_PORT = 8765
COOKIE_NAME = "pocket_token"
MAX_WRONG_TRIES = 5
MAX_BODY_BYTES = 64 * 1024
INDEX_PATH = Path(__file__).with_name("static") / "index.html"


class ReaderBackend:
    """The real backend: reader functions, always called on the worker thread."""

    def list_windows(self):
        return reader_module.list_windows()

    def read_window(self, handle):
        return reader_module.read_window(handle)

    def session_for(self, snapshot_id):
        return reader_module.session_for(snapshot_id)


class UiaWorker:
    """One thread that owns every UI Automation object and call."""

    def __init__(self):
        self._jobs = queue.Queue()
        self._closed = False
        self.thread_id = None
        self._thread = threading.Thread(
            target=self._run, name="pocket-uia", daemon=True
        )
        self._thread.start()

    def _run(self):
        self.thread_id = threading.get_ident()
        try:
            import comtypes

            try:
                comtypes.CoInitialize()
            except OSError:
                pass  # already initialized in this thread
        except Exception:
            pass  # tests use a fake backend without comtypes
        while True:
            job = self._jobs.get()
            if job is None:
                break
            fn, args, kwargs, done = job
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:  # pass the error back to the caller
                done.put((False, exc))
            else:
                done.put((True, result))

    def call(self, fn, *args, **kwargs):
        if self._closed:
            raise RuntimeError("UI Automation worker is closed")
        done = queue.Queue(maxsize=1)
        self._jobs.put((fn, args, kwargs, done))
        ok, result = done.get()
        if ok:
            return result
        raise result

    def close(self):
        if not self._closed:
            self._closed = True
            self._jobs.put(None)
            self._thread.join(timeout=2.0)


def _reader_error_response(exc):
    if isinstance(exc, ValueChangedError):
        return 409, {"error": "changed"}
    text = str(exc)
    lowered = text.casefold()
    if "window is gone" in lowered:
        return 410, {
            "error": "window is gone",
            "message": "The window is gone. Go back and choose another window.",
        }
    if "old snapshot" in lowered or "unknown snapshot" in lowered:
        return 410, {
            "error": "old snapshot",
            "message": "This screen is out of date. Refresh to load the current window.",
        }
    if "administrator" in lowered or "access denied" in lowered:
        return 403, {"error": "access denied", "message": text}
    return 400, {"error": "action failed", "message": text}


def _registry_value(root, path, name):
    try:
        with winreg.OpenKey(root, path) as key:
            value, kind = winreg.QueryValueEx(key, name)
        if kind == winreg.REG_DWORD or isinstance(value, int):
            return value
    except (OSError, ImportError, ValueError):
        pass
    return None


def windows_theme():
    """The Windows app theme and accent, with safe Fluent defaults."""
    dark = False
    value = _registry_value(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        "AppsUseLightTheme",
    )
    if value == 0:
        dark = True
    accent = "#0067c0"
    raw = _registry_value(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\DWM",
        "AccentColor",
    )
    if raw is not None and raw < 0:
        raw &= 0xFFFFFFFF
    if raw is not None and 0 <= raw <= 0xFFFFFFFF:
        # Windows stores the accent as an ABGR DWORD.
        red = raw & 0xFF
        green = (raw >> 8) & 0xFF
        blue = (raw >> 16) & 0xFF
        accent = "#{:02x}{:02x}{:02x}".format(red, green, blue)
    return {"dark": dark, "accent": accent}


class PocketApp:
    """Pairing state, current snapshots, and the single UIA worker."""

    def __init__(self, backend=None, pairing_code=None, worker=None):
        self.backend = backend or ReaderBackend()
        self.worker = worker or UiaWorker()
        self.pairing_code = pairing_code or str(secrets.randbelow(900_000) + 100_000)
        self._pair_lock = threading.Lock()
        self._paired_token = None
        self._code_used = False
        self._wrong_tries = 0
        self._locked = False
        self._snapshots = {}
        self._current_snapshot = {}
        self._pinned_displays = {}
        self._open_menus = {}

    # Pairing -------------------------------------------------------------

    def try_pair(self, code):
        """Return (status, payload, token_or_None)."""
        with self._pair_lock:
            if self._locked:
                return (
                    429,
                    {
                        "error": "locked",
                        "message": "Too many wrong codes. Restart Pocket to pair again.",
                    },
                    None,
                )
            if self._code_used:
                return (
                    403,
                    {
                        "error": "code used",
                        "message": "This pairing code was already used. Restart Pocket for a new code.",
                    },
                    None,
                )
            valid = isinstance(code, str) and hmac.compare_digest(
                code.encode("utf-8"), self.pairing_code.encode("utf-8")
            )
            if not valid:
                self._wrong_tries += 1
                if self._wrong_tries >= MAX_WRONG_TRIES:
                    self._locked = True
                    return (
                        429,
                        {
                            "error": "locked",
                            "message": "Too many wrong codes. Restart Pocket to pair again.",
                        },
                        None,
                    )
                left = MAX_WRONG_TRIES - self._wrong_tries
                return (
                    403,
                    {
                        "error": "wrong code",
                        "message": f"Wrong code. {left} tries left.",
                    },
                    None,
                )
            self._code_used = True
            token = secrets.token_urlsafe(32)
            self._paired_token = token
            return 200, {"ok": True}, token

    def check_token(self, token):
        if not token:
            return False
        with self._pair_lock:
            if not self._paired_token:
                return False
            return hmac.compare_digest(
                token.encode("utf-8"), self._paired_token.encode("utf-8")
            )

    # Work sent to the UIA worker ----------------------------------------

    def list_windows(self):
        return self.worker.call(self.backend.list_windows)

    def _store_snapshot(self, handle, snapshot):
        snapshot_id = snapshot["snapshot_id"]
        old = self._current_snapshot.get(handle)
        if old is not None and old != snapshot_id:
            self._snapshots.pop(old, None)
        self._current_snapshot[handle] = snapshot_id
        self._snapshots[snapshot_id] = snapshot
        return snapshot_id

    def _screen_for_handle(self, handle):
        snapshot = self.backend.read_window(handle)
        self._store_snapshot(handle, snapshot)
        pinned = self._pinned_display_for(handle, snapshot)
        open_menu = self._open_menus.get(handle)
        if open_menu is None:
            screen = write_screen(snapshot)
        else:
            screen = write_screen(
                snapshot,
                previous_snapshot=open_menu["snapshot"],
                expanded_control=open_menu["control"],
            )
            if not _has_choices(screen):
                self._open_menus.pop(handle, None)
        if pinned is None:
            pinned = self._initial_display(handle, snapshot)
        return {
            "screen": screen,
            "snapshot": snapshot,
            "display_control": pinned.get("id") if pinned is not None else None,
            "theme": windows_theme(),
        }

    def _pinned_display_for(self, handle, snapshot):
        """Follow an existing pinned display to its new control by position."""
        if any(
            isinstance(control, dict)
            and str(control.get("type") or "") == "Document"
            for control in snapshot.get("controls") or []
        ):
            self._pinned_displays.pop(handle, None)
            return None
        pinned = self._pinned_displays.get(handle)
        if not isinstance(pinned, dict):
            return None
        pairs = match_text_controls([pinned], snapshot.get("controls") or [])
        if not pairs:
            return None
        control = pairs[0][1]
        self._pinned_displays[handle] = dict(control)
        return control

    def _initial_display(self, handle, snapshot):
        """Pin Calculator's display the first time a window is read."""
        if any(
            isinstance(control, dict)
            and str(control.get("type") or "") == "Document"
            for control in snapshot.get("controls") or []
        ):
            return None
        candidates = [
            control
            for control in snapshot.get("controls") or []
            if isinstance(control, dict)
            and str(control.get("type") or "") == "Text"
            and str(control.get("name") or "").startswith("Display is ")
        ]
        if not candidates:
            return None
        candidates.sort(
            key=lambda control: -(control.get("rect") or [0, 0, 0, 0])[3]
        )
        control = candidates[0]
        self._pinned_displays[handle] = dict(control)
        return control

    def screen(self, handle):
        return self.worker.call(self._screen_for_handle, handle)

    def _act(self, snapshot_id, control_id, action, value, confirmed):
        confirmed = confirmed is True
        snapshot = self._snapshots.get(snapshot_id)
        session = self.backend.session_for(snapshot_id)
        if snapshot is None or session is None:
            return 410, {
                "error": "old snapshot",
                "message": "This screen is out of date. Refresh to load the current window.",
            }
        if getattr(session, "snapshot_id", snapshot_id) != snapshot_id:
            return 410, {
                "error": "old snapshot",
                "message": "This screen is out of date. Refresh to load the current window.",
            }
        control = next(
            (
                c
                for c in snapshot.get("controls", [])
                if c.get("id") == control_id
            ),
            None,
        )
        if control is None:
            return 400, {
                "error": "unknown control",
                "message": "That control is not on this screen.",
            }
        if needs_confirmation(control) and not confirmed:
            return 409, {
                "error": "confirm",
                "message": "This action needs confirmation.",
                "control": control_id,
                "name": control.get("name") or "",
            }
        if action == "set_value":
            live_getter = getattr(session, "live_value", None)
            if callable(live_getter):
                live = live_getter(control_id)
                if normalise_breaks(live) != normalise_breaks(control.get("value")):
                    return 409, {"error": "changed"}
        session.act(snapshot_id, control_id, action, value)
        handle = session.handle
        old_snapshot = snapshot
        open_menu = self._open_menus.get(handle)
        if action == "collapse":
            self._open_menus.pop(handle, None)
            open_menu = None
        elif (
            open_menu is not None
            and str(control.get("type") or "") == "ListItem"
            and str((open_menu["control"] or {}).get("type") or "") == "ComboBox"
        ):
            # Ids shift between snapshots, so find the ComboBox again.
            combo = find_expanded_control(
                old_snapshot.get("controls") or [], open_menu["control"]
            )
            if combo is not None:
                try:
                    session.act(snapshot_id, combo["id"], "collapse", None)
                except ReaderError:
                    pass  # the item was selected; some lists close themselves
            self._open_menus.pop(handle, None)
            open_menu = None
        snapshot = self.backend.read_window(handle)
        self._store_snapshot(handle, snapshot)
        display = pin_display(
            old_snapshot, snapshot, self._pinned_displays.get(handle)
        )
        if display is not None:
            self._pinned_displays[handle] = dict(display)
        else:
            self._pinned_displays.pop(handle, None)
            display = self._initial_display(handle, snapshot)
        if action == "expand":
            open_menu = {"snapshot": old_snapshot, "control": control}
            self._open_menus[handle] = open_menu
        if open_menu is None:
            screen = write_screen(snapshot)
        else:
            screen = write_screen(
                snapshot,
                previous_snapshot=open_menu["snapshot"],
                expanded_control=open_menu["control"],
            )
            if not _has_choices(screen):
                self._open_menus.pop(handle, None)
        return 200, {
            "screen": screen,
            "snapshot": snapshot,
            "display_control": display.get("id") if display is not None else None,
            "theme": windows_theme(),
        }

    def act(self, snapshot_id, control_id, action, value=None, confirmed=False):
        return self.worker.call(
            self._act, snapshot_id, control_id, action, value, confirmed is True
        )

    def close(self):
        self.worker.close()


def _has_choices(screen):
    return any(
        isinstance(section, dict) and section.get("heading") == "Choices"
        for section in (screen.get("sections") or [])
    )


def _parse_host(value):
    """Parse a Host-style value into (lowercase host, port with 80 default)."""
    if not value:
        return None
    value = value.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return None
        host = value[1:end]
        rest = value[end + 1 :]
        if rest == "":
            port_text = None
        elif rest.startswith(":"):
            port_text = rest[1:]
        else:
            return None
    else:
        if value.count(":") > 1:
            return None
        if ":" in value:
            host, port_text = value.split(":", 1)
        else:
            host, port_text = value, None
    if not host:
        return None
    if port_text is None:
        port = 80
    else:
        if not port_text.isdigit():
            return None
        port = int(port_text)
        if not 0 < port < 65536:
            return None
    return host, port


def local_addresses():
    """Best-effort local IPv4/IPv6 addresses, for --lan host checks and URLs."""
    found = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            address = info[4][0]
            if address:
                found.add(address)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("192.0.2.1", 9))  # no packet is sent for UDP connect
            found.add(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    return found


def _default_allowed_hosts(lan):
    hosts = {"localhost", "127.0.0.1", "::1"}
    if lan:
        try:
            hosts.add(socket.gethostname().lower())
            hosts.add(socket.getfqdn().lower())
        except OSError:
            pass
        for address in local_addresses():
            hosts.add(address.lower())
    return hosts


class PocketRequestHandler(BaseHTTPRequestHandler):
    server_version = "Pocket"
    protocol_version = "HTTP/1.1"

    @property
    def app(self):
        return self.server.app

    def log_message(self, format, *args):  # keep CLI output clean
        return

    _body_consumed = True
    _raw_body = None
    _body_error = None

    # Checks --------------------------------------------------------------

    def _server_port(self):
        return self.server.server_address[1]

    def _allowed_hosts(self):
        return self.server.allowed_hosts

    def _check_host(self):
        parsed = _parse_host(self.headers.get("Host"))
        if parsed is None:
            return None
        host, port = parsed
        if host not in self._allowed_hosts():
            return None
        if port != self._server_port():
            return None
        return host, port

    def _check_origin(self, host_header):
        origin = self.headers.get("Origin")
        if not origin:
            return False
        try:
            parsed = urlsplit(origin)
            origin_host = parsed.hostname
            origin_port = parsed.port if parsed.port is not None else 80
        except ValueError:
            return False
        if parsed.scheme != "http" or not origin_host:
            return False
        if parsed.username or parsed.password:
            return False
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return False
        origin_host = origin_host.lower()
        if origin_host not in self._allowed_hosts():
            return False
        if origin_port != self._server_port():
            return False
        return (origin_host, origin_port) == host_header

    def _token_from_cookie(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(raw)
        except http.cookies.CookieError:
            return None
        morsel = jar.get(COOKIE_NAME)
        return morsel.value if morsel is not None else None

    # Responses -----------------------------------------------------------

    def _send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.command == "POST" and not self._body_consumed:
            self.close_connection = True
            self.send_header("Connection", "close")
        for name, value in extra_headers or ():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_index(self):
        try:
            body = INDEX_PATH.read_bytes()
        except OSError:
            self._send_json(404, {"error": "page missing"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        if self._body_error:
            return None, self._body_error
        if self._raw_body is None:
            return None, "missing Content-Length"
        try:
            return json.loads(self._raw_body.decode("utf-8")), None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, "bad JSON"

    def _read_body(self):
        """Read the POST body once (up to MAX_BODY_BYTES) before answering.

        Reading the body before sending any response, including rejections,
        keeps the client from getting a connection reset while it is still
        writing the body.
        """
        self._raw_body = None
        self._body_error = None
        self._body_consumed = False
        if self.command != "POST":
            self._body_consumed = True
            return
        if self.headers.get("Transfer-Encoding"):
            self._body_error = "unsupported Transfer-Encoding"
            return
        length = self.headers.get("Content-Length")
        if length is None:
            self._body_consumed = True
            return
        try:
            size = int(length)
        except ValueError:
            self._body_error = "bad Content-Length"
            return
        if size < 0:
            self._body_error = "bad Content-Length"
            return
        if size > MAX_BODY_BYTES:
            try:
                self.rfile.read(MAX_BODY_BYTES)
            except OSError:
                pass
            self._body_error = "body too large"
            return
        try:
            raw = self.rfile.read(size)
        except OSError:
            self._body_error = "could not read body"
            return
        if len(raw) < size:
            self._body_error = "incomplete body"
            return
        self._raw_body = raw
        self._body_consumed = True

    # Routing -------------------------------------------------------------

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        self._read_body()
        parsed_url = urlsplit(self.path)
        path = parsed_url.path
        host_header = self._check_host()
        if host_header is None:
            self._send_json(
                403,
                {"error": "bad host", "message": "Host header is not allowed."},
            )
            return
        if method == "POST" and not self._check_origin(host_header):
            self._send_json(
                403,
                {"error": "bad origin", "message": "Origin header is not allowed."},
            )
            return
        if path in ("/", "/index.html"):
            if method != "GET":
                self._send_json(405, {"error": "method not allowed"})
                return
            self._send_index()
            return
        if path == "/api/pair":
            if method != "POST":
                self._send_json(405, {"error": "method not allowed"})
                return
            self._handle_pair()
            return
        if path == "/api/status":
            if method != "GET":
                self._send_json(405, {"error": "method not allowed"})
                return
            paired = bool(self.app.check_token(self._token_from_cookie()))
            self._send_json(200, {"paired": paired})
            return
        if path.startswith("/api/"):
            if not self.app.check_token(self._token_from_cookie()):
                self._send_json(
                    401,
                    {
                        "error": "not paired",
                        "message": "Pair with the code shown in the Pocket window.",
                    },
                )
                return
            if path == "/api/windows" and method == "GET":
                self._handle_windows()
            elif path == "/api/screen" and method == "GET":
                self._handle_screen(parsed_url)
            elif path == "/api/act" and method == "POST":
                self._handle_act()
            else:
                self._send_json(404, {"error": "not found"})
            return
        self._send_json(404, {"error": "not found"})

    # API -----------------------------------------------------------------

    def _handle_pair(self):
        data, error = self._read_json()
        if error or not isinstance(data, dict):
            self._send_json(
                400,
                {"error": "bad request", "message": error or "expected a JSON object"},
            )
            return
        code = data.get("code")
        if isinstance(code, str):
            code = code.strip()
        status, payload, token = self.app.try_pair(code)
        headers = []
        if token:
            headers.append(
                (
                    "Set-Cookie",
                    f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Strict",
                )
            )
        self._send_json(status, payload, headers)

    def _handle_windows(self):
        try:
            windows = self.app.list_windows()
        except ReaderError as exc:
            status, payload = _reader_error_response(exc)
            self._send_json(status, payload)
        except Exception as exc:
            self._send_json(500, {"error": "server error", "message": str(exc)})
        else:
            self._send_json(200, {"windows": windows})

    def _handle_screen(self, parsed_url):
        query = parse_qs(parsed_url.query, keep_blank_values=True)
        raw = (query.get("handle") or [None])[0]
        if raw is None:
            self._send_json(400, {"error": "handle required"})
            return
        try:
            handle = int(raw, 10)
        except (TypeError, ValueError):
            self._send_json(400, {"error": "bad handle"})
            return
        if handle <= 0:
            self._send_json(400, {"error": "bad handle"})
            return
        try:
            result = self.app.screen(handle)
        except ReaderError as exc:
            status, payload = _reader_error_response(exc)
            self._send_json(status, payload)
        except Exception as exc:
            self._send_json(500, {"error": "server error", "message": str(exc)})
        else:
            self._send_json(200, result)

    def _handle_act(self):
        data, error = self._read_json()
        if error or not isinstance(data, dict):
            self._send_json(
                400,
                {"error": "bad request", "message": error or "expected a JSON object"},
            )
            return
        snapshot_id = data.get("snapshot_id")
        control = data.get("control")
        action = data.get("action")
        value = data.get("value")
        confirmed = data.get("confirmed") is True
        if not (
            isinstance(snapshot_id, str)
            and isinstance(control, str)
            and isinstance(action, str)
        ):
            self._send_json(
                400,
                {
                    "error": "bad request",
                    "message": "snapshot_id, control and action are required",
                },
            )
            return
        if value is not None and not isinstance(value, (str, int, float)):
            self._send_json(400, {"error": "bad value"})
            return
        try:
            status, payload = self.app.act(
                snapshot_id, control, action, value, confirmed
            )
        except ReaderError as exc:
            status, payload = _reader_error_response(exc)
        except Exception as exc:
            status, payload = 500, {"error": "server error", "message": str(exc)}
        self._send_json(status, payload)


class PocketHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, app, allowed_hosts):
        self.app = app
        self.allowed_hosts = set(allowed_hosts)
        super().__init__(server_address, PocketRequestHandler)

    def server_close(self):
        try:
            super().server_close()
        finally:
            self.app.close()


def build_server(
    port=DEFAULT_PORT,
    lan=False,
    backend=None,
    pairing_code=None,
    allowed_hosts=None,
    app=None,
):
    """Create a Pocket HTTP server. Localhost only unless lan=True."""
    if app is None:
        app = PocketApp(backend=backend, pairing_code=pairing_code)
    if allowed_hosts is None:
        allowed_hosts = _default_allowed_hosts(lan)
    host = "0.0.0.0" if lan else "127.0.0.1"
    return PocketHTTPServer((host, int(port)), app, allowed_hosts)


def server_urls(server, lan=False):
    """Addresses to print for the user, most useful first."""
    port = server.server_address[1]
    if not lan:
        return [f"http://localhost:{port}"]
    urls = []
    for address in sorted(local_addresses()):
        if address.startswith("127.") or address == "::1":
            continue
        if ":" in address:
            urls.append(f"http://[{address}]:{port}")
        else:
            urls.append(f"http://{address}:{port}")
    if not urls:
        urls.append(f"http://{socket.gethostname()}:{port}")
    return urls


def serve(port=DEFAULT_PORT, lan=False):
    """Run the server until interrupted, printing the address and pairing code."""
    server = build_server(port=port, lan=lan)
    urls = server_urls(server, lan=lan)
    print(f"Pocket is running at {urls[0]}")
    for url in urls[1:]:
        print(f"  also at {url}")
    if lan:
        print(f"  on this computer: http://localhost:{server.server_address[1]}")
    print(f"Pairing code: {server.app.pairing_code}")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
