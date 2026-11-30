"""Record of calendar changes made through this project.

Writes append an entry. Clearing agent tasks uses only this record, so a task
the user created and the agent never touched stays in place. Clearing history
forgets the record and does not change the calendar.
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from sjtu_campus.session import ROOT

PATH = ROOT / "data" / "calendar" / "changelog.json"
TZ = ZoneInfo("Asia/Shanghai")
_FIELDS = ("title", "status", "reminderOn", "reminderTime", "reminderMinutes")


def load_changelog() -> list[dict]:
    if not PATH.exists():
        return []
    payload = json.loads(PATH.read_text())
    return list(payload.get("entries") or [])


def record(
    kind: str,
    action: str,
    target_id: str | None,
    before: dict | None,
    after: dict | None,
    note: str | None = None,
) -> dict:
    if kind == "task":
        before = _view(before)
        after = _view(after)
    entry = {
        "at": datetime.now(TZ).isoformat(timespec="seconds"),
        "kind": kind,
        "action": action,
        "target_id": target_id,
        "before": before,
        "after": after,
    }
    if note:
        entry["note"] = note
    entries = load_changelog()
    entries.append(entry)
    _write(entries)
    return entry


def clear_history() -> None:
    """Drop the record and start again. Does not change tasks or events."""
    _write([])


def clear_agent_tasks(session) -> dict:
    """Remove tasks this project created, and undo edits it made to other tasks.

    A task is left alone when it is absent from the record, or when its current
    title, status, or reminder no longer matches the last recorded agent write.
    """
    from sjtu_campus.links import load_links, save_links
    from sjtu_campus.tasks import delete_task, edit_task, task_detail

    result = {
        "deleted": [],
        "reverted": [],
        "skipped_user_edited": [],
        "missing": [],
        "untracked": [],
        "failed": [],
    }
    entries = load_changelog()
    for entry in entries:
        if entry.get("kind") == "task" and entry.get("action") == "create" and not entry.get("target_id"):
            result["untracked"].append(entry.get("after"))

    removed_ids: list[str] = []
    for task_id, slot in _net_tasks(entries).items():
        if slot["created"] and not slot["alive"]:
            continue
        if not slot["created"] and slot["original"] is None:
            continue
        try:
            live = task_detail(session, task_id)
        except (requests.RequestException, RuntimeError) as exc:
            result["failed"].append({"id": task_id, "error": str(exc)})
            continue
        if not live:
            result["missing"].append(task_id)
            continue
        if not slot["created"] and _same(live, slot["original"]):
            continue
        if not _same(live, slot["last"]):
            result["skipped_user_edited"].append({"id": task_id, "title": live.get("title")})
            continue
        try:
            if slot["created"]:
                delete_task(session, task_id)
                result["deleted"].append({"id": task_id, "title": live.get("title")})
                removed_ids.append(task_id)
            else:
                edit_task(session, {"id": task_id, **slot["original"]})
                result["reverted"].append({"id": task_id, "title": live.get("title")})
        except (requests.RequestException, RuntimeError) as exc:
            result["failed"].append({"id": task_id, "error": str(exc)})

    if removed_ids:
        links = load_links()
        kept = {
            key: value
            for key, value in links.items()
            if (value or {}).get("task_id") not in removed_ids
        }
        if kept != links:
            save_links(kept)
    return result


def _net_tasks(entries: list[dict]) -> dict[str, dict]:
    state: dict[str, dict] = {}
    for entry in entries:
        if entry.get("kind") != "task" or not entry.get("target_id"):
            continue
        slot = state.setdefault(
            entry["target_id"],
            {"created": False, "alive": False, "original": None, "last": None},
        )
        action = entry.get("action")
        if action == "create":
            slot["created"] = True
            slot["alive"] = True
            slot["last"] = entry.get("after")
        elif action == "edit":
            if not slot["created"] and slot["original"] is None:
                slot["original"] = entry.get("before")
            slot["alive"] = True
            slot["last"] = entry.get("after")
        elif action == "delete":
            slot["alive"] = False
    return state


def _view(task: dict | None) -> dict | None:
    if not task:
        return None
    minutes = task.get("reminderMinutes")
    return {
        "title": task.get("title") or "",
        "status": task.get("status") or "",
        "reminderOn": bool(task.get("reminderOn")),
        "reminderTime": task.get("reminderTime") or "",
        "reminderMinutes": 0 if minutes is None else minutes,
    }


def _same(live: dict, recorded: dict | None) -> bool:
    if recorded is None:
        return False
    left = _view(live)
    right = _view(recorded)
    return all(left[field] == right[field] for field in _FIELDS)


def _write(entries: list[dict]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps({"entries": entries}, ensure_ascii=False, indent=2) + "\n")
