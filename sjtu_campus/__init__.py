"""Modular clients for SJTU Canvas and the 交我办 calendar.

Import the function that matches the request. None of these functions runs a
full sync by itself.
"""

from sjtu_campus.changelog import clear_agent_tasks, clear_history, load_changelog
from sjtu_campus.changes import diff_snapshots, submitted_items, uncertain_items
from sjtu_campus.events import create_event, delete_event, list_events
from sjtu_campus.links import load_links, match_tasks, remember, save_links, suggest_title
from sjtu_campus.mail import build_report, send_report
from sjtu_campus.session import calendar_session, canvas_session
from sjtu_campus.canvas import fetch_snapshot, load_snapshot, save_snapshot
from sjtu_campus.tasks import (
    create_task,
    delete_task,
    list_tasks,
    reminder_before,
    replace_task_time,
    set_task_status,
)

__all__ = [
    "build_report",
    "calendar_session",
    "clear_agent_tasks",
    "clear_history",
    "canvas_session",
    "create_event",
    "create_task",
    "delete_event",
    "delete_task",
    "diff_snapshots",
    "fetch_snapshot",
    "list_events",
    "load_changelog",
    "list_tasks",
    "load_links",
    "load_snapshot",
    "match_tasks",
    "remember",
    "reminder_before",
    "replace_task_time",
    "save_links",
    "save_snapshot",
    "send_report",
    "set_task_status",
    "submitted_items",
    "uncertain_items",
    "suggest_title",
]
