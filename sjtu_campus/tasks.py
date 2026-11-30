"""Personal tasks on calendar.sjtu.edu.cn (交我办「新建任务」)."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from sjtu_campus.changelog import load_changelog, record
from sjtu_campus.session import CALENDAR_ORIGIN

TASKS = f"{CALENDAR_ORIGIN}/api/task"
TZ = ZoneInfo("Asia/Shanghai")


def _stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def create_task(
    session: requests.Session,
    title: str,
    reminder_time: datetime,
    *,
    reminder_on: bool = True,
    reminder_minutes: int = 0,
) -> dict:
    """reminder_time is the absolute instant the task appears, Shanghai local, naive or aware."""
    response = session.post(
        f"{TASKS}/create",
        json={
            "title": title,
            "reminderOn": reminder_on,
            "reminderTime": _stamp(reminder_time),
            "reminderMinutes": reminder_minutes,
        },
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "task create failed")
    try:
        created = _locate_created(session, title, _stamp(reminder_time))
    except (requests.RequestException, RuntimeError):
        created = None
    after = {
        "title": title,
        "status": "TODO",
        "reminderOn": reminder_on,
        "reminderTime": _stamp(reminder_time),
        "reminderMinutes": reminder_minutes,
    }
    if created:
        after = {**after, **created}
    record(
        "task",
        "create",
        (created or {}).get("id") or _text_id(body.get("data")),
        None,
        after,
        None if created or _text_id(body.get("data")) else "id_not_found",
    )
    return body


def list_tasks(session: requests.Session, start: datetime, end: datetime) -> list[dict]:
    response = session.get(
        f"{TASKS}/list",
        params={"fromTime": _stamp(start), "toTime": _stamp(end)},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "task list failed")
    return body.get("data") or []


def delete_task(session: requests.Session, task_id: str) -> dict:
    try:
        before = task_detail(session, task_id)
    except (requests.RequestException, RuntimeError):
        before = {"id": task_id}
    response = session.post(
        f"{TASKS}/delete",
        json={"id": task_id},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "task delete failed")
    record("task", "delete", task_id, before, None)
    return body


def task_detail(session: requests.Session, task_id: str) -> dict:
    response = session.get(
        f"{TASKS}/detail",
        params={"id": task_id},
        timeout=20,
        allow_redirects=False,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "task detail failed")
    return body.get("data") or {}


def set_task_status(session: requests.Session, task: dict, status: str) -> dict:
    """Check or uncheck a task. status is DONE or TODO. Other fields stay as they are."""
    if status not in {"DONE", "TODO"}:
        raise ValueError("status must be DONE or TODO")
    current = task
    if "reminderTime" not in current or "reminderOn" not in current:
        current = {**task_detail(session, task["id"]), **current}
    return edit_task(
        session,
        {
            "id": current["id"],
            "title": current.get("title") or "",
            "status": status,
            "reminderOn": bool(current.get("reminderOn")),
            "reminderTime": current.get("reminderTime") or "",
            "reminderMinutes": current.get("reminderMinutes") or 0,
        },
    )


def _wall(value: datetime) -> datetime:
    if value.tzinfo is not None:
        value = value.astimezone(TZ)
    return value.replace(tzinfo=None)


def reminder_shifted(old_due: datetime, old_reminder: datetime, new_due: datetime) -> datetime:
    """Keep the same lead time when the due time moves."""
    return _wall(new_due) - (_wall(old_due) - _wall(old_reminder))


def replace_task_time(session: requests.Session, task: dict, old_due: datetime, new_due: datetime) -> dict:
    """Delete the task and create it again at the shifted reminder. The title stays."""
    old_reminder = datetime.strptime(task["reminderTime"], "%Y-%m-%d %H:%M:%S")
    new_reminder = reminder_shifted(old_due, old_reminder, new_due)
    delete_task(session, task["id"])
    create_task(
        session,
        task.get("title") or "",
        new_reminder,
        reminder_on=bool(task.get("reminderOn", True)),
        reminder_minutes=task.get("reminderMinutes") or 0,
    )
    created = next(
        (
            entry
            for entry in reversed(load_changelog())
            if entry.get("action") == "create" and (entry.get("after") or {}).get("title") == task.get("title")
        ),
        None,
    )
    return {
        "deleted_id": task["id"],
        "title": task.get("title"),
        "reminder": new_reminder,
        "task_id": (created or {}).get("target_id"),
    }


def reminder_before(due: datetime, hours: float = 3) -> datetime:
    """Absolute reminder clock. hours is how long before due; the caller picks the gap."""
    return due - timedelta(hours=hours)


def edit_task(session: requests.Session, payload: dict) -> dict:
    try:
        before = task_detail(session, payload["id"])
    except (requests.RequestException, RuntimeError):
        before = {"id": payload.get("id")}
    response = session.post(f"{TASKS}/edit", json=payload, timeout=20, allow_redirects=False)
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise RuntimeError(body.get("msg") or "task edit failed")
    record("task", "edit", payload.get("id"), before, {**before, **payload})
    return body


def _locate_created(session: requests.Session, title: str, stamp: str) -> dict | None:
    when = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    found = [
        task
        for task in list_tasks(session, when - timedelta(days=1), when + timedelta(days=1))
        if task.get("title") == title and task.get("reminderTime") == stamp
    ]
    if len(found) == 1:
        return found[0]
    return None


def _text_id(value) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None
