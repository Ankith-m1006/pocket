import http.client
import json
import re
import threading
from pathlib import Path

import pytest

from pocket.reader import ReaderError
from pocket.server import build_server


WINDOWS = [{"handle": 101, "title": "Fake Calc", "process": "calc.exe"}]


def make_controls():
    def control(control_id, name, control_type="Button", actions=None, value=None):
        return {
            "id": control_id,
            "type": control_type,
            "name": name,
            "enabled": True,
            "rect": [0, 0, 40, 40],
            "actions": ["press"] if actions is None else actions,
            "value": value,
            "parent": None,
            "sensitive": False,
        }

    return [
        control("c1", "Seven"),
        control("c2", "Delete"),
        control("c3", "Display is 0", control_type="Text", actions=[]),
        control("c4", "Clear"),
        control("c5", "Clear entry"),
        control("c6", "Clear history"),
        control("c7", "Notes", control_type="Edit", actions=["set_value"], value="hi"),
    ]


class FakeSession:
    def __init__(self, handle, snapshot_id, thread_ids):
        self.handle = handle
        self.snapshot_id = snapshot_id
        self.calls = []
        self._thread_ids = thread_ids

    def act(self, snapshot_id, control_id, action, value=None):
        self._thread_ids.append(threading.get_ident())
        if snapshot_id != self.snapshot_id:
            raise ReaderError("old snapshot id")
        self.calls.append((snapshot_id, control_id, action, value))


class FakeBackend:
    def __init__(self):
        self.thread_ids = []
        self.sessions = {}
        self.created_sessions = []
        self.last_session = None
        self.read_error = None
        self.counter = 0

    def list_windows(self):
        self.thread_ids.append(threading.get_ident())
        return list(WINDOWS)

    def read_window(self, handle):
        self.thread_ids.append(threading.get_ident())
        if self.read_error is not None:
            raise self.read_error
        self.counter += 1
        snapshot_id = f"s{self.counter}"
        snapshot = {
            "snapshot_id": snapshot_id,
            "window": {"title": "Fake Calc", "process": "calc.exe"},
            "controls": make_controls(),
            "truncated": False,
            "read_ms": 1,
        }
        for old_id in [
            key for key, session in self.sessions.items() if session.handle == handle
        ]:
            del self.sessions[old_id]
        session = FakeSession(handle, snapshot_id, self.thread_ids)
        self.sessions[snapshot_id] = session
        self.created_sessions.append(session)
        self.last_session = session
        return snapshot

    def session_for(self, snapshot_id):
        self.thread_ids.append(threading.get_ident())
        return self.sessions.get(snapshot_id)


@pytest.fixture
def env():
    backend = FakeBackend()
    httpd = build_server(
        port=0, lan=False, backend=backend, pairing_code="123456"
    )
    serving = threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    serving.start()
    port = httpd.server_address[1]
    try:
        yield backend, httpd, port
    finally:
        httpd.shutdown()
        httpd.server_close()
        serving.join(timeout=2)


def request(
    port,
    method,
    path,
    body=None,
    cookie=None,
    host=None,
    origin=None,
    omit_origin=False,
):
    headers = {"Host": host if host is not None else f"127.0.0.1:{port}"}
    if method == "POST" and not omit_origin:
        headers["Origin"] = (
            origin if origin is not None else f"http://127.0.0.1:{port}"
        )
    if cookie:
        headers["Cookie"] = cookie
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        response_headers = {
            name.lower(): value for name, value in response.getheaders()
        }
        status = response.status
    finally:
        conn.close()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = raw
    return status, response_headers, payload


def pair(port, code="123456"):
    status, headers, payload = request(
        port, "POST", "/api/pair", {"code": code}
    )
    set_cookie = headers.get("set-cookie", "")
    cookie = set_cookie.split(";", 1)[0] if set_cookie else ""
    return status, headers, payload, cookie


def test_pair_gives_httponly_strict_cookie_and_code_works_once(env):
    _, _, port = env
    status, headers, payload = request(port, "GET", "/api/windows")
    assert status == 401
    assert "access-control-allow-origin" not in headers

    status, headers, payload, cookie = pair(port)
    assert status == 200
    assert payload == {"ok": True}
    set_cookie = headers["set-cookie"]
    assert set_cookie.startswith("pocket_token=")
    assert "HttpOnly" in set_cookie
    assert "SameSite=Strict" in set_cookie
    assert "access-control-allow-origin" not in headers
    token = cookie.split("=", 1)[1]
    assert len(token) >= 32

    status, headers, payload = request(
        port, "GET", "/api/windows", cookie=cookie
    )
    assert status == 200
    assert payload == {"windows": WINDOWS}

    status, headers, payload = request(
        port, "POST", "/api/pair", {"code": "123456"}
    )
    assert status == 403
    assert payload["error"] == "code used"
    assert "set-cookie" not in headers


def test_status_is_public_and_only_reports_paired(env):
    _, _, port = env
    status, headers, payload = request(port, "GET", "/api/status")
    assert status == 200
    assert payload == {"paired": False}
    assert "set-cookie" not in headers
    assert "access-control-allow-origin" not in headers

    status, headers, payload = request(
        port, "GET", "/api/status", cookie="pocket_token=wrong"
    )
    assert status == 200
    assert payload == {"paired": False}

    status, headers, payload, cookie = pair(port)
    assert status == 200

    status, headers, payload = request(
        port, "GET", "/api/status", cookie=cookie
    )
    assert status == 200
    assert payload == {"paired": True}
    assert "set-cookie" not in headers

    status, headers, payload = request(port, "GET", "/api/status")
    assert status == 200
    assert payload == {"paired": False}

    status, headers, payload = request(port, "POST", "/api/status", {})
    assert status == 405


def test_pairing_locks_after_five_wrong_tries(env):
    _, _, port = env
    for _ in range(4):
        status, headers, payload = request(
            port, "POST", "/api/pair", {"code": "000000"}
        )
        assert status == 403
        assert payload["error"] == "wrong code"
    status, headers, payload = request(
        port, "POST", "/api/pair", {"code": "000000"}
    )
    assert status == 429
    assert payload["error"] == "locked"
    assert "set-cookie" not in headers

    status, headers, payload = request(
        port, "POST", "/api/pair", {"code": "123456"}
    )
    assert status == 429
    assert payload["error"] == "locked"
    assert "set-cookie" not in headers


def test_every_api_needs_cookie_but_page_loads_without_one(env):
    _, _, port = env
    calls = [
        ("GET", "/api/windows", None),
        ("GET", "/api/screen?handle=101", None),
        (
            "POST",
            "/api/act",
            {"snapshot_id": "s1", "control": "c1", "action": "press"},
        ),
    ]
    for method, path, body in calls:
        status, headers, payload = request(port, method, path, body)
        assert status == 401
        assert payload["error"] == "not paired"
        assert "access-control-allow-origin" not in headers

    status, headers, payload = request(
        port, "GET", "/api/windows", cookie="pocket_token=wrong"
    )
    assert status == 401

    status, headers, body = request(port, "GET", "/")
    assert status == 200
    assert "text/html" in headers["content-type"]
    assert b"Pocket" in body
    assert "access-control-allow-origin" not in headers
    assert "default-src 'none'" in headers["content-security-policy"]


def test_wrong_host_is_rejected(env):
    _, _, port = env
    status, headers, payload = request(
        port, "GET", "/", host=f"evil.example:{port}"
    )
    assert status == 403
    assert payload["error"] == "bad host"

    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port,
        "GET",
        "/api/windows",
        cookie=cookie,
        host=f"evil.example:{port}",
    )
    assert status == 403
    assert payload["error"] == "bad host"

    status, headers, payload = request(
        port,
        "GET",
        "/api/windows",
        cookie=cookie,
        host=f"127.0.0.1:{port + 1}",
    )
    assert status == 403
    assert payload["error"] == "bad host"


def test_wrong_or_missing_origin_is_rejected_for_post(env):
    _, _, port = env
    status, headers, payload = request(
        port,
        "POST",
        "/api/pair",
        {"code": "123456"},
        origin="http://evil.example",
    )
    assert status == 403
    assert payload["error"] == "bad origin"

    status, headers, payload, cookie = pair(port)
    assert status == 200

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {"snapshot_id": "s1", "control": "c1", "action": "press"},
        cookie=cookie,
        origin="http://evil.example",
    )
    assert status == 403
    assert payload["error"] == "bad origin"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {"snapshot_id": "s1", "control": "c1", "action": "press"},
        cookie=cookie,
        omit_origin=True,
    )
    assert status == 403
    assert payload["error"] == "bad origin"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {"snapshot_id": "s1", "control": "c1", "action": "press"},
        cookie=cookie,
        origin=f"http://localhost:{port}",
    )
    assert status == 403
    assert payload["error"] == "bad origin"


def test_screen_and_server_enforced_confirmation(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    assert payload["screen"]["source"] == "built-in"
    assert payload["snapshot"]["snapshot_id"] == "s1"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": "s1",
            "control": "c2",
            "action": "press",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 409
    assert payload["error"] == "confirm"
    assert backend.last_session.calls == []

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": "s1",
            "control": "c2",
            "action": "press",
            "confirmed": True,
        },
        cookie=cookie,
    )
    assert status == 200
    assert payload["snapshot"]["snapshot_id"] == "s2"
    assert payload["screen"]["snapshot_id"] == "s2"
    assert payload["screen"]["source"] == "built-in"
    assert backend.created_sessions[0].calls == [("s1", "c2", "press", None)]

    current = payload["snapshot"]["snapshot_id"]
    for control_id in ("c4", "c5"):
        status, headers, payload = request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": current,
                "control": control_id,
                "action": "press",
                "confirmed": False,
            },
            cookie=cookie,
        )
        assert status == 200
        current = payload["snapshot"]["snapshot_id"]

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": current,
            "control": "c6",
            "action": "press",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 409
    assert payload["error"] == "confirm"


def test_act_on_old_snapshot_is_rejected(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    old_id = payload["snapshot"]["snapshot_id"]
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    new_id = payload["snapshot"]["snapshot_id"]
    assert old_id != new_id

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": old_id,
            "control": "c1",
            "action": "press",
            "confirmed": True,
        },
        cookie=cookie,
    )
    assert status == 410
    assert payload["error"] == "old snapshot"
    assert "out of date" in payload["message"].lower()
    assert all(not session.calls for session in backend.created_sessions)

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": new_id,
            "control": "c1",
            "action": "press",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 200
    assert payload["snapshot"]["snapshot_id"] != new_id


def test_confirmed_must_be_exactly_true(env):
    _, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    snapshot_id = payload["snapshot"]["snapshot_id"]

    for value in ("true", 1, "yes", [True], {"ok": True}, None):
        status, headers, payload = request(
            port,
            "POST",
            "/api/act",
            {
                "snapshot_id": snapshot_id,
                "control": "c2",
                "action": "press",
                "confirmed": value,
            },
            cookie=cookie,
        )
        assert status == 409
        assert payload["error"] == "confirm"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": snapshot_id,
            "control": "c2",
            "action": "press",
            "confirmed": True,
        },
        cookie=cookie,
    )
    assert status == 200


def test_fifty_rejected_posts_with_a_body_always_get_an_answer(env):
    _, _, port = env
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        for index in range(50):
            body = json.dumps(
                {
                    "snapshot_id": "s1",
                    "control": "c1",
                    "action": "press",
                    "value": "x" * 200,
                    "index": index,
                }
            ).encode("utf-8")
            headers = {
                "Host": f"127.0.0.1:{port}",
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            }
            if index % 2 == 0:
                # Rejected because there is no pairing cookie (401).
                headers["Origin"] = f"http://127.0.0.1:{port}"
                expected_error = "not paired"
            else:
                # Rejected because the Origin header is not allowed (403).
                headers["Origin"] = "http://evil.example"
                expected_error = "bad origin"
            conn.request("POST", "/api/act", body=body, headers=headers)
            response = conn.getresponse()
            raw = response.read()
            assert response.status in (401, 403)
            assert json.loads(raw.decode("utf-8"))["error"] == expected_error
    finally:
        conn.close()


def test_window_gone_has_a_clear_message(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    backend.read_error = ReaderError("window is gone")
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 410
    assert payload["error"] == "window is gone"
    assert "gone" in payload["message"].lower()


def test_set_value_returns_409_changed_without_acting_when_live_value_differs(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    snapshot_id = payload["snapshot"]["snapshot_id"]
    session = backend.last_session
    session.live_value = lambda control_id: "changed on the computer"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": snapshot_id,
            "control": "c7",
            "action": "set_value",
            "value": "typed text",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 409
    assert payload == {"error": "changed"}
    assert session.calls == []


def test_set_value_proceeds_when_live_value_matches_after_line_breaks(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    snapshot_id = payload["snapshot"]["snapshot_id"]
    session = backend.last_session
    session.live_value = lambda control_id: "hi"

    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": snapshot_id,
            "control": "c7",
            "action": "set_value",
            "value": "hi",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 200
    assert session.calls == [(snapshot_id, "c7", "set_value", "hi")]


def test_all_uia_calls_run_on_one_worker_thread(env):
    backend, _, port = env
    _, _, _, cookie = pair(port)
    status, headers, payload = request(
        port, "GET", "/api/windows", cookie=cookie
    )
    assert status == 200
    status, headers, payload = request(
        port, "GET", "/api/screen?handle=101", cookie=cookie
    )
    assert status == 200
    snapshot_id = payload["snapshot"]["snapshot_id"]
    status, headers, payload = request(
        port,
        "POST",
        "/api/act",
        {
            "snapshot_id": snapshot_id,
            "control": "c1",
            "action": "press",
            "confirmed": False,
        },
        cookie=cookie,
    )
    assert status == 200
    assert len(backend.thread_ids) >= 5
    assert len(set(backend.thread_ids)) == 1
    assert backend.thread_ids[0] != threading.get_ident()


def test_page_is_one_file_with_no_external_requests_or_unsafe_html():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    assert "innerHTML" not in html
    assert "window.confirm" not in html
    assert "textContent" in html
    assert "prefers-color-scheme: dark" in html
    assert "min-height: 44px" in html
    assert "viewport" in html
    assert "<link" not in html.lower()
    assert not re.search(r"<script[^>]+src=", html, re.I)
    assert not re.search(r"https?://", html)


def test_page_shows_text_controls_as_text_even_when_they_have_actions():
    path = Path(__file__).resolve().parent.parent / "pocket" / "static" / "index.html"
    html = path.read_text(encoding="utf-8")
    render_start = html.index("function renderItem")
    text_branch = html.index('type === "Text"', render_start)
    button_branch = html.index('el("button"', render_start)
    assert text_branch < button_branch
    assert "text-control" in html[render_start:text_branch + 200]
