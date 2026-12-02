"""Load saved SJTU cookies and open authenticated sessions.

Cookie values stay in secrets/cookies.json, or secrets/cookies.example.json when
that is the file the user filled. Never print them.
"""

from __future__ import annotations

import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
COOKIE_CANDIDATES = [
    ROOT / "secrets" / "cookies.json",
    ROOT / "secrets" / "cookies.example.json",
]
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CALENDAR_ORIGIN = "https://calendar.sjtu.edu.cn"


def load_store() -> tuple[Path, dict]:
    for path in COOKIE_CANDIDATES:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        if any(isinstance(bucket, dict) and any(bucket.values()) for bucket in data.values()):
            return path, data
    raise SystemExit("No cookies in secrets/cookies.json or secrets/cookies.example.json")


def save_store(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def new_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    session.headers["User-Agent"] = USER_AGENT
    session.headers["Accept"] = "application/json, text/html;q=0.8"
    return session


def apply_host(session: requests.Session, data: dict, host: str) -> None:
    bucket = data.get(host) or {}
    domain = host if host.startswith(".") else host
    for name, value in bucket.items():
        if value:
            session.cookies.set(name, value, domain=domain, path="/")


def canvas_session() -> requests.Session:
    """Open Canvas. A non-empty oc.sjtu.edu.cn token replaces the site cookies."""
    _path, data = load_store()
    session = new_session()
    bucket = data.get("oc.sjtu.edu.cn") or {}
    token = str(bucket.get("token") or "").strip()
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
        return session
    cookies = {key: value for key, value in bucket.items() if key != "token"}
    apply_host(session, {"oc.sjtu.edu.cn": cookies}, "oc.sjtu.edu.cn")
    return session


def calendar_session() -> requests.Session:
    """Return a session that can call calendar.sjtu.edu.cn write APIs.

    The calendar site's own JSESSIONID is not a login. jAccount cookies on
    jaccount.sjtu.edu.cn complete the OAuth redirect and refresh it.
    """
    path, data = load_store()
    session = new_session()
    for host in ("jaccount.sjtu.edu.cn", "calendar.sjtu.edu.cn"):
        apply_host(session, data, host)
    probe = session.get(f"{CALENDAR_ORIGIN}/api/calendar/list", timeout=20, allow_redirects=False)
    if probe.status_code == 200 and probe.headers.get("content-type", "").startswith("application/json"):
        body = probe.json()
        if body.get("success"):
            return session
    login = session.get(f"{CALENDAR_ORIGIN}/login", timeout=25, allow_redirects=True)
    if "calendar.sjtu.edu.cn" not in login.url:
        raise RuntimeError("jAccount cookies did not finish the calendar login")
    refreshed = data.setdefault("calendar.sjtu.edu.cn", {})
    for cookie in session.cookies:
        if cookie.domain.endswith("calendar.sjtu.edu.cn") and cookie.name == "JSESSIONID" and cookie.value:
            refreshed[cookie.name] = cookie.value
    refreshed.pop("PORTAL_LOCALE", None)
    save_store(path, data)
    return session
