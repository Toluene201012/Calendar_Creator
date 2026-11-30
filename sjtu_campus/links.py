"""Remember which coursework item belongs to which 交我办 task.

Matching is a choice the caller makes. Saved links win. A title function is
only used for items that do not have a link yet.
"""

from __future__ import annotations

import json

from sjtu_campus.session import ROOT

LINKS_PATH = ROOT / "data" / "canvas" / "task_links.json"


def suggest_title(course_name: str, item_name: str) -> str:
    """Title used for the tasks created earlier. Later tasks may use another shape."""
    return f"{course_name} {item_name}"


def load_links() -> dict:
    if not LINKS_PATH.exists():
        return {}
    payload = json.loads(LINKS_PATH.read_text())
    return payload.get("links") or {}


def save_links(links: dict) -> None:
    LINKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    LINKS_PATH.write_text(
        json.dumps({"links": links}, ensure_ascii=False, indent=2) + "\n"
    )


def remember(links: dict, key: str, task_id: str, title: str | None = None) -> dict:
    links[key] = {"task_id": task_id, "title": title}
    return links


def match_tasks(items: list[dict], tasks: list[dict], links: dict | None = None, title_for=None) -> dict:
    """Pair coursework rows with tasks.

    Each item needs key, and title_for(item) is used only when that key has no
    saved task id. Same title on two tasks is ambiguous and is not matched.
    """
    links = links or {}
    by_id = {task.get("id"): task for task in tasks if task.get("id")}
    by_title: dict[str, list[dict]] = {}
    for task in tasks:
        by_title.setdefault(task.get("title") or "", []).append(task)

    matched = []
    unmatched = []
    ambiguous = []
    used: set[str] = set()
    for item in items:
        key = item.get("key")
        saved = links.get(key) or {}
        task_id = saved.get("task_id") if isinstance(saved, dict) else saved
        if task_id and task_id in by_id and task_id not in used:
            matched.append({"item": item, "task": by_id[task_id], "via": "link"})
            used.add(task_id)
            continue
        if title_for is None:
            unmatched.append(item)
            continue
        title = title_for(item)
        found = [task for task in by_title.get(title, []) if task.get("id") not in used]
        if len(found) == 1:
            matched.append({"item": item, "task": found[0], "via": "title"})
            used.add(found[0]["id"])
            continue
        if len(found) > 1:
            ambiguous.append({"item": item, "tasks": found})
            continue
        unmatched.append(item)
    return {"matched": matched, "unmatched_items": unmatched, "ambiguous": ambiguous}
