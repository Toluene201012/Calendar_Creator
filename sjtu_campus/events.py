"""Personal events on calendar.sjtu.edu.cn (交我办「新建日程」).

Create sends JSON. Delete sends form fields; a JSON delete body is rejected
with 「请选择需要删除的日程」.
"""

from __future__ import annotations

from datetime import datetime

import requests

from sjtu_campus.changelog import record
from sjtu_campus.session import CALENDAR_ORIGIN

EVENTS = f"{CALENDAR_ORIGIN}/api/event"


def _minute(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M")


def list_calendars(session: requests.Session) -> list[dict]:
    response = session.get(f"{CALENDAR_ORIGIN}/api/calendar/list", timeout=20, allow_redirects=False)
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "calendar list failed")
    mine = (body.get("data") or {}).get("my") or []
    return mine


def calendar_id(session: requests.Session, name: str = "私人") -> str:
    for calendar in list_calendars(session):
        if calendar.get("name") == name:
            return calendar["id"]
    raise RuntimeError(f"No calendar named {name}")


def create_event(
    session: requests.Session,
    *,
    title: str,
    start: datetime,
    end: datetime,
    calendar_id: str,
    reminder_minutes: int = 15,
    body: str = "",
    location: str = "",
    status: str = "在忙",
) -> str:
    """Return the new event id. reminder_minutes is before start; 180 is accepted."""
    payload = {
        "allDay": False,
        "body": body,
        "calendarId": calendar_id,
        "startTime": _minute(start),
        "endTime": _minute(end),
        "importance": "LOW",
        "location": location,
        "reminderMinutes": reminder_minutes,
        "recurrence": None,
        "status": status,
        "recurrenceEndDate": "",
        "title": title,
        "reminderOn": reminder_minutes >= 0,
        "extremity": False,
        "attachments": [],
    }
    response = session.post(f"{EVENTS}/create", json=payload, timeout=20, allow_redirects=False)
    response.raise_for_status()
    result = response.json()
    if not result.get("success") or not result.get("data"):
        raise RuntimeError(result.get("msg") or "event create failed")
    record("event", "create", result["data"], None, payload)
    return result["data"]


def delete_event(session: requests.Session, event_id: str) -> dict:
    response = session.post(
        f"{EVENTS}/delete",
        data={"id": event_id, "type": 1},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "event delete failed")
    record("event", "delete", event_id, {"id": event_id}, None)
    return body


def list_events(session: requests.Session, start: datetime, end: datetime) -> list[dict]:
    response = session.get(
        f"{EVENTS}/list",
        params={"startDate": _minute(start), "endDate": _minute(end), "weekly": False},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "event list failed")
    return (body.get("data") or {}).get("events") or []


def event_detail(session: requests.Session, event_id: str, calendar_id: str) -> dict:
    response = session.get(
        f"{EVENTS}/detail",
        params={"id": event_id, "calendarId": calendar_id},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "event detail failed")
    return body.get("data") or {}
