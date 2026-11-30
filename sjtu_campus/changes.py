"""Compare two coursework snapshots.

These functions only describe what changed. They do not write Canvas, the
calendar, or the saved snapshot. The caller decides which differences to act on.
"""

from __future__ import annotations

from sjtu_campus.canvas import iter_items, turned_in

COURSE_FIELDS = ("name", "course_code", "term")
ITEM_FIELDS = (
    "name",
    "due_at",
    "unlock_at",
    "lock_at",
    "points_possible",
    "description",
    "submission_types",
)
QUIZ_FIELDS = ("quiz_type", "time_limit", "allowed_attempts", "question_count")


def item_key(course_id, item: dict) -> str:
    if item.get("assignment_id"):
        return f"{course_id}:assignment:{item['assignment_id']}"
    return f"{course_id}:quiz:{item.get('quiz_id')}"


def is_submitted(item: dict) -> bool:
    return turned_in(item.get("submission") or {})


def uncertain_reason(item: dict) -> str | None:
    """Return why the submission cannot be judged, or None when it is clear."""
    submission = item.get("submission") or {}
    if submission.get("excused") or submission.get("submitted_at") or submission.get("finished_at"):
        return None
    if submission.get("workflow_state") in {"graded", "complete"}:
        return "状态为已评分或已完成，但没有提交时间"
    return None


def submitted_items(snapshot: dict | None) -> list[dict]:
    """Items the student has already turned in, including early and late submissions."""
    rows = []
    for course, item in _indexed(snapshot).values():
        if not is_submitted(item):
            continue
        rows.append(_public_item(course, item))
    return rows


def uncertain_items(snapshot: dict | None) -> list[dict]:
    """Submissions the caller should show to the user instead of deciding."""
    rows = []
    for course, item in _indexed(snapshot).values():
        reason = uncertain_reason(item)
        if not reason:
            continue
        row = _public_item(course, item)
        row["reason"] = reason
        rows.append(row)
    return rows


def diff_snapshots(previous: dict | None, current: dict | None) -> dict:
    """Course, requirement, and submission differences between two snapshots.

    A missing previous snapshot is a first baseline, not a list of new courses.
    """
    empty = {
        "baseline_missing": previous is None,
        "courses_added": [],
        "courses_removed": [],
        "course_changes": [],
        "items_added": [],
        "items_removed": [],
        "item_changes": [],
        "newly_submitted": [],
    }
    if previous is None or current is None:
        return empty

    old_courses = _courses(previous)
    new_courses = _courses(current)
    old_items = _indexed(previous)
    new_items = _indexed(current)

    for course_id, course in new_courses.items():
        if course_id not in old_courses:
            empty["courses_added"].append(_public_course(course))
            continue
        fields = _changed(old_courses[course_id], course, COURSE_FIELDS)
        if fields:
            empty["course_changes"].append({**_public_course(course), "fields": fields})
    for course_id, course in old_courses.items():
        if course_id not in new_courses:
            empty["courses_removed"].append(_public_course(course))

    for key, (course, item) in new_items.items():
        if key not in old_items:
            empty["items_added"].append(_public_item(course, item))
            continue
        _old_course, old_item = old_items[key]
        fields = _changed(old_item, item, ITEM_FIELDS)
        fields.extend(_quiz_changes(old_item.get("quiz") or {}, item.get("quiz") or {}))
        if fields:
            empty["item_changes"].append({**_public_item(course, item), "fields": fields})
        if not is_submitted(old_item) and is_submitted(item):
            empty["newly_submitted"].append(_public_item(course, item))
    for key, (course, item) in old_items.items():
        if key not in new_items:
            empty["items_removed"].append(_public_item(course, item))
    return empty


def _courses(snapshot: dict) -> dict:
    found = {}
    for payload in snapshot.get("courses") or []:
        course = payload.get("course") or {}
        if course.get("id") is not None:
            found[course["id"]] = course
    return found


def _indexed(snapshot: dict | None) -> dict:
    found = {}
    if not snapshot:
        return found
    for payload in snapshot.get("courses") or []:
        for course, item in iter_items(payload):
            found[item_key(course.get("id"), item)] = (course, item)
    return found


def _public_course(course: dict) -> dict:
    return {
        "course_id": course.get("id"),
        "course_name": course.get("name"),
        "course_code": course.get("course_code"),
        "term": course.get("term"),
    }


def _public_item(course: dict, item: dict) -> dict:
    submission = item.get("submission") or {}
    return {
        "key": item_key(course.get("id"), item),
        "course_id": course.get("id"),
        "course_name": course.get("name"),
        "name": item.get("name"),
        "kind": item.get("kind"),
        "status": item.get("status"),
        "due_at": item.get("due_at"),
        "due_at_local": item.get("due_at_local"),
        "submitted": is_submitted(item),
        "submitted_at_local": submission.get("submitted_at_local"),
        "late": submission.get("late"),
        "html_url": item.get("html_url"),
    }


def _changed(old: dict, new: dict, fields: tuple[str, ...]) -> list[dict]:
    changes = []
    for field in fields:
        before = old.get(field)
        after = new.get(field)
        if _same(before, after):
            continue
        if field == "description":
            changes.append(
                {
                    "field": field,
                    "before": _excerpt(before),
                    "after": _excerpt(after),
                }
            )
            continue
        changes.append({"field": field, "before": before, "after": after})
    return changes


def _quiz_changes(old: dict, new: dict) -> list[dict]:
    changes = []
    for field in QUIZ_FIELDS:
        before = old.get(field)
        after = new.get(field)
        if _same(before, after):
            continue
        changes.append({"field": f"quiz.{field}", "before": before, "after": after})
    return changes


def _same(before, after) -> bool:
    if before == after:
        return True
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        return float(before) == float(after)
    if isinstance(before, list) and isinstance(after, list):
        return before == after
    return False


def _excerpt(value, limit: int = 160) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"
