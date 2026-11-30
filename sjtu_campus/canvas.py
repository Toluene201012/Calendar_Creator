"""Read Canvas courses, assignments, and quizzes from oc.sjtu.edu.cn."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html import unescape
from zoneinfo import ZoneInfo

import requests

from sjtu_campus.session import ROOT, canvas_session

CANVAS = "https://oc.sjtu.edu.cn"
TZ = ZoneInfo("Asia/Shanghai")
OUT_DIR = ROOT / "data" / "canvas"
SKIP_COURSE_NAMES = {"Undergraduate Students"}
TURNED_IN = {"submitted", "pending_review"}


def get_all(session: requests.Session, url: str, params: dict | None = None) -> list:
    items: list = []
    first = True
    while url:
        response = session.get(url, params=params if first else None, timeout=40)
        first = False
        if response.status_code == 404:
            return []
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and payload.get("errors"):
            return []
        if not isinstance(payload, list):
            raise RuntimeError(f"Unexpected payload from {url}: {str(payload)[:200]}")
        items.extend(payload)
        url = None
        link = response.headers.get("Link") or ""
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
                break
    return items


def plain_text(html: str | None, limit: int = 4000) -> str:
    if not html:
        return ""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    if len(text) > limit:
        return text[: limit] + "…"
    return text


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def local_stamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(TZ).strftime("%Y-%m-%d %H:%M")


def turned_in(submission: dict) -> bool:
    if submission.get("submitted_at") or submission.get("finished_at"):
        return True
    if submission.get("excused"):
        return True
    state = submission.get("workflow_state")
    if state in TURNED_IN or state in {"complete", "graded"}:
        if state == "graded" and submission.get("missing"):
            return bool(submission.get("submitted_at"))
        return True
    return False


def submitted_late(due: datetime | None, submission: dict) -> bool:
    if submission.get("excused"):
        return False
    if submission.get("late") is True:
        return True
    submitted = parse_time(submission.get("submitted_at") or submission.get("finished_at"))
    return bool(due and submitted and submitted > due)


def classify(due: datetime | None, submission: dict, now: datetime) -> str:
    if due is None:
        return "undated"
    if submitted_late(due, submission):
        return "overdue"
    if due > now:
        return "upcoming"
    if turned_in(submission):
        return "past"
    return "overdue"


def quiz_submission(session: requests.Session, course_id: int, quiz_id: int) -> dict:
    response = session.get(
        f"{CANVAS}/api/v1/courses/{course_id}/quizzes/{quiz_id}/submission",
        timeout=40,
    )
    if response.status_code == 404:
        return {}
    response.raise_for_status()
    rows = response.json().get("quiz_submissions") or []
    if not rows:
        return {}
    row = rows[0]
    return {
        "workflow_state": row.get("workflow_state"),
        "submitted_at": row.get("finished_at"),
        "finished_at": row.get("finished_at"),
        "score": row.get("kept_score"),
        "grade": row.get("kept_score"),
        "late": None,
        "missing": row.get("workflow_state") in {None, "untaken", "settings_only"},
        "excused": None,
        "attempt": row.get("attempt"),
    }


def record_from_assignment(item: dict, quiz: dict | None, now: datetime, submission: dict | None = None) -> dict:
    submission = submission if submission is not None else (item.get("submission") or {})
    due = parse_time(item.get("due_at"))
    quiz_id = item.get("quiz_id") or (quiz or {}).get("id")
    kind = "quiz" if item.get("is_quiz_assignment") or quiz else "assignment"
    return _record(kind, item.get("id"), quiz_id, item.get("name"), item, quiz, due, submission, now)


def record_from_quiz(quiz: dict, now: datetime, submission: dict | None = None) -> dict:
    due = parse_time(quiz.get("due_at"))
    item = {
        "due_at": quiz.get("due_at"),
        "unlock_at": quiz.get("unlock_at"),
        "lock_at": quiz.get("lock_at"),
        "points_possible": quiz.get("points_possible"),
        "submission_types": ["online_quiz"],
        "published": quiz.get("published"),
        "html_url": quiz.get("html_url"),
        "description": quiz.get("description"),
    }
    return _record("quiz", quiz.get("assignment_id"), quiz.get("id"), quiz.get("title"), item, quiz, due, submission or {}, now)


def _record(kind, assignment_id, quiz_id, name, item, quiz, due, submission, now) -> dict:
    return {
        "kind": kind,
        "assignment_id": assignment_id,
        "quiz_id": quiz_id,
        "name": name,
        "status": classify(due, submission, now),
        "due_at": item.get("due_at"),
        "due_at_local": local_stamp(due),
        "unlock_at": item.get("unlock_at"),
        "unlock_at_local": local_stamp(parse_time(item.get("unlock_at"))),
        "lock_at": item.get("lock_at"),
        "lock_at_local": local_stamp(parse_time(item.get("lock_at"))),
        "points_possible": item.get("points_possible"),
        "submission_types": item.get("submission_types") or [],
        "published": item.get("published"),
        "html_url": item.get("html_url"),
        "description": plain_text(item.get("description")),
        "submission": {
            "workflow_state": submission.get("workflow_state"),
            "submitted_at": submission.get("submitted_at"),
            "submitted_at_local": local_stamp(parse_time(submission.get("submitted_at"))),
            "score": submission.get("score"),
            "grade": submission.get("grade"),
            "late": submitted_late(due, submission),
            "missing": submission.get("missing"),
            "excused": submission.get("excused"),
            "attempt": submission.get("attempt"),
        },
        "quiz": None
        if not quiz
        else {
            "quiz_type": quiz.get("quiz_type"),
            "time_limit": quiz.get("time_limit"),
            "allowed_attempts": quiz.get("allowed_attempts"),
            "question_count": quiz.get("question_count"),
            "scoring_policy": quiz.get("scoring_policy"),
            "html_url": quiz.get("html_url"),
        },
    }


def iter_items(course_payload: dict):
    course = course_payload.get("course") or {}
    for bucket in ("overdue", "upcoming", "past", "undated"):
        for item in course_payload.get(bucket) or []:
            yield course, item


def fetch_snapshot(session: requests.Session | None = None) -> dict:
    """Pull coursework into memory. Does not touch the saved snapshot."""
    now = datetime.now(timezone.utc)
    session = session or canvas_session()
    profile = session.get(f"{CANVAS}/api/v1/users/self", timeout=30)
    profile.raise_for_status()
    user = profile.json()

    courses = get_all(
        session,
        f"{CANVAS}/api/v1/courses",
        {"enrollment_state": "active", "per_page": 50, "include[]": ["term", "total_scores"]},
    )
    courses = [course for course in courses if course.get("name") not in SKIP_COURSE_NAMES]

    course_payloads = []
    for course in courses:
        course_id = course["id"]
        assignments = get_all(
            session,
            f"{CANVAS}/api/v1/courses/{course_id}/assignments",
            {"include[]": "submission", "per_page": 50},
        )
        quizzes = get_all(
            session,
            f"{CANVAS}/api/v1/courses/{course_id}/quizzes",
            {"per_page": 50},
        )
        quiz_by_assignment = {quiz.get("assignment_id"): quiz for quiz in quizzes if quiz.get("assignment_id")}
        quiz_by_id = {quiz.get("id"): quiz for quiz in quizzes}
        seen_quiz_ids = set()
        buckets = {"overdue": [], "upcoming": [], "past": [], "undated": []}

        for item in assignments:
            if not item.get("published", True):
                continue
            quiz = quiz_by_id.get(item.get("quiz_id"))
            if quiz is None and item.get("is_quiz_assignment"):
                quiz = quiz_by_assignment.get(item.get("id"))
            if quiz and quiz.get("id"):
                seen_quiz_ids.add(quiz["id"])
            submission = item.get("submission") or {}
            if quiz and not turned_in(submission) and quiz.get("id"):
                extra = quiz_submission(session, course_id, quiz["id"])
                if extra:
                    submission = {**submission, **{key: value for key, value in extra.items() if value is not None}}
            row = record_from_assignment(item, quiz, now, submission)
            buckets[row["status"]].append(row)

        for quiz in quizzes:
            if not quiz.get("published", True) or quiz.get("id") in seen_quiz_ids:
                continue
            extra = quiz_submission(session, course_id, quiz["id"]) if quiz.get("id") else {}
            row = record_from_quiz(quiz, now, extra)
            buckets[row["status"]].append(row)

        for rows in buckets.values():
            rows.sort(key=lambda row: (row["due_at"] is None, row["due_at"] or "", row["name"] or ""))

        payload = {
            "fetched_at": now.astimezone(TZ).isoformat(timespec="seconds"),
            "course": {
                "id": course_id,
                "name": course.get("name"),
                "course_code": course.get("course_code"),
                "term": (course.get("term") or {}).get("name"),
                "html_url": f"{CANVAS}/courses/{course_id}",
            },
            "counts": {key: len(rows) for key, rows in buckets.items()},
            **buckets,
        }
        course_payloads.append(payload)

    return {
        "fetched_at": now.astimezone(TZ).isoformat(timespec="seconds"),
        "user": {"id": user.get("id"), "name": user.get("name")},
        "rules": {
            "upcoming": "due_at is in the future and the submission is not late",
            "overdue": "due_at has passed with no submission, or the work was submitted after due_at",
            "past": "due_at has passed and the work was submitted on time",
            "undated": "no due_at",
            "skipped_courses": sorted(SKIP_COURSE_NAMES),
        },
        "courses": course_payloads,
    }


def load_snapshot() -> dict | None:
    """Read the last saved snapshot. None when this machine has no baseline yet."""
    index_path = OUT_DIR / "index.json"
    if not index_path.exists():
        return None
    index = json.loads(index_path.read_text())
    courses = []
    for entry in index.get("courses") or []:
        path = ROOT / entry["file"]
        courses.append(json.loads(path.read_text()))
    return {
        "fetched_at": index.get("fetched_at"),
        "user": index.get("user"),
        "rules": index.get("rules"),
        "courses": courses,
    }


def save_snapshot(snapshot: dict) -> None:
    """Replace the saved snapshot. Call this only after a comparison has been reported."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    course_dir = OUT_DIR / "courses"
    course_dir.mkdir(exist_ok=True)
    kept: set[str] = set()
    index_courses = []
    for payload in snapshot.get("courses") or []:
        course = payload.get("course") or {}
        course_id = course["id"]
        out_path = course_dir / f"{course_id}.json"
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        kept.add(out_path.name)
        index_courses.append(
            {
                "id": course_id,
                "name": course.get("name"),
                "course_code": course.get("course_code"),
                "term": course.get("term"),
                "counts": payload.get("counts"),
                "file": str(out_path.relative_to(ROOT)),
            }
        )
    for old in course_dir.glob("*.json"):
        if old.name not in kept:
            old.unlink()
    index = {
        "fetched_at": snapshot.get("fetched_at"),
        "user": snapshot.get("user"),
        "rules": snapshot.get("rules"),
        "courses": index_courses,
    }
    (OUT_DIR / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n")


def fetch_and_store() -> None:
    """Overwrite the local snapshot. A sync must load_snapshot() before this."""
    snapshot = fetch_snapshot()
    save_snapshot(snapshot)
    for payload in snapshot["courses"]:
        course = payload.get("course") or {}
        counts = payload.get("counts") or {}
        print(f"{course.get('name')}: " + ", ".join(f"{key} {counts.get(key, 0)}" for key in ("overdue", "upcoming", "past", "undated")))
    print(f"wrote {OUT_DIR / 'index.json'}")
