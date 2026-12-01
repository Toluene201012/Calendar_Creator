"""Build a short coursework report and send it by email.

The address and authorization code stay in secrets/email.json. Mail is sent
from that address to itself. This module never prints the code. It does not
write Canvas, the calendar, or the snapshot.
"""

from __future__ import annotations

import json
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from sjtu_campus.canvas import iter_items, parse_time
from sjtu_campus.changes import diff_snapshots, is_submitted, uncertain_items, uncertain_reason
from sjtu_campus.session import ROOT

PATH = ROOT / "secrets" / "email.json"
TZ = ZoneInfo("Asia/Shanghai")
COURSE_LIMIT = 12
ITEM_LIMIT = 16
SECTION_LIMIT = 12

_HOSTS = {
    "sjtu.edu.cn": ("mail.sjtu.edu.cn", 465, "ssl"),
    "qq.com": ("smtp.qq.com", 465, "ssl"),
    "foxmail.com": ("smtp.qq.com", 465, "ssl"),
    "163.com": ("smtp.163.com", 465, "ssl"),
    "126.com": ("smtp.126.com", 465, "ssl"),
    "yeah.net": ("smtp.yeah.net", 465, "ssl"),
    "gmail.com": ("smtp.gmail.com", 465, "ssl"),
    "outlook.com": ("smtp.office365.com", 587, "starttls"),
    "hotmail.com": ("smtp.office365.com", 587, "starttls"),
    "live.com": ("smtp.office365.com", 587, "starttls"),
}
_SEMESTER = re.compile(
    r"[(（\[]?\s*20\d{2}\s*[-–]\s*20\d{2}(?:\s*[-–]\s*[0-9])?\s*(?:学年)?(?:第?[一二12]学期)?(?:[春夏秋冬]季)?\s*[)）\]]?"
)
_CODE = re.compile(r"\b[A-Z]{2,}\d{3,}[A-Z0-9]*\b")
_CODE_BRACKETS = re.compile(r"[\[（(][A-Za-z0-9._-]{2,}[\]）)]")
_FIELD_LABEL = {
    "name": "名称",
    "due_at": "截止",
    "unlock_at": "解锁",
    "lock_at": "锁定",
    "points_possible": "分值",
    "description": "要求",
    "submission_types": "提交方式",
    "quiz.time_limit": "时限",
    "quiz.allowed_attempts": "次数",
    "quiz.question_count": "题数",
    "quiz.quiz_type": "题型",
}
_TIME_FIELDS = {"due_at", "unlock_at", "lock_at"}


def load_mail() -> dict:
    """Read the mailbox settings. Raises when the address or code is missing."""
    if not PATH.exists():
        raise RuntimeError("缺少 secrets/email.json")
    data = json.loads(PATH.read_text())
    email = str(data.get("email") or "").strip()
    authorization_code = str(data.get("authorization_code") or "")
    if not email or not authorization_code:
        raise RuntimeError("secrets/email.json 里还没有 email 或 authorization_code")
    return {"email": email, "authorization_code": authorization_code}


def save_mail(email: str, authorization_code: str) -> None:
    """Store the address and authorization code. The caller must not print the code."""
    PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"email": email.strip(), "authorization_code": authorization_code}
    PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def shorten(text: str | None, limit: int) -> str:
    """Drop semester and course-code boilerplate, then keep a readable prefix."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return "未命名"
    cleaned = _SEMESTER.sub(" ", raw)
    cleaned = _CODE.sub(" ", cleaned)
    cleaned = _CODE_BRACKETS.sub(" ", cleaned)
    cleaned = re.sub(r"[-–—_/|]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—_")
    chosen = cleaned or raw
    parts = [part for part in chosen.split(" ") if part]
    chinese = [part for part in parts if re.search(r"[\u4e00-\u9fff]", part)]
    if chinese:
        chosen = "".join(chinese)
    if len(chosen) <= limit:
        return chosen
    clipped = chosen[: limit - 1]
    if " " in chosen:
        word = clipped.rsplit(" ", 1)[0]
        if len(word) >= max(4, limit // 2):
            clipped = word
    return clipped.rstrip(" :,-–—/|") + "…"


def build_report(
    current: dict | None,
    previous: dict | None,
    problems: list[str] | None = None,
    now: datetime | None = None,
) -> str:
    """Render the four-section report. An empty previous snapshot is not a baseline."""
    moment = now or datetime.now(TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    else:
        moment = moment.astimezone(TZ)
    baseline = previous if _has_courses(previous) else None
    diff = diff_snapshots(baseline, current)
    lines = [f"作业报告 {moment:%m-%d %H:%M}", ""]
    lines.extend(_section("未交或今天截止", _grouped(_attention(current, moment))))
    if baseline is None:
        lines.extend(_section("新发布", ["没有上次记录"]))
        lines.extend(_section("有修改", ["没有上次记录"]))
    else:
        lines.extend(_section("新发布", _grouped(_added(diff))))
        lines.extend(_section("有修改", _grouped(_changed(diff))))
    lines.extend(_section("这次的问题", _bullets(_problems(current, problems))))
    return "\n".join(lines).rstrip() + "\n"


def send_report(body: str, subject: str | None = None) -> str:
    """Send the report to its own address. Returns that address."""
    settings = load_mail()
    email = settings["email"]
    host, port, mode = _smtp(email)
    message = EmailMessage()
    message["From"] = email
    message["To"] = email
    message["Subject"] = subject or _subject_from_body(body)
    message.set_content(body)
    try:
        if mode == "ssl":
            with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
                smtp.login(_login_name(email), settings["authorization_code"])
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                smtp.ehlo()
                smtp.starttls()
                smtp.ehlo()
                smtp.login(_login_name(email), settings["authorization_code"])
                smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("邮件登录失败，请检查 email 和 authorization_code") from None
    except (OSError, smtplib.SMTPException) as exc:
        raise RuntimeError(f"邮件发送失败：{exc}") from None
    return email


def _has_courses(snapshot: dict | None) -> bool:
    if not snapshot:
        return False
    for payload in snapshot.get("courses") or []:
        course = payload.get("course") or {}
        if course.get("id") is not None:
            return True
    return False


def _attention(snapshot: dict | None, now: datetime) -> list[str]:
    rows = []
    if not snapshot:
        return rows
    for payload in snapshot.get("courses") or []:
        for course, item in iter_items(payload):
            if is_submitted(item) or uncertain_reason(item):
                continue
            due = parse_time(item.get("due_at"))
            if due is None:
                continue
            local = due.astimezone(TZ)
            today = local.date() == now.date()
            if item.get("status") != "overdue" and not today:
                continue
            rows.append((0 if today else 1, local, course, item, today))
    rows.sort(key=lambda row: (row[0], row[1]))
    lines = []
    for _order, local, course, item, today in rows:
        if today and local < now:
            when = f"今天 {local:%H:%M} 已过"
        elif today:
            when = f"今天 {local:%H:%M}"
        else:
            when = f"{local:%m-%d} 未交"
        lines.append((shorten(course.get("name"), COURSE_LIMIT), f"{shorten(item.get('name'), ITEM_LIMIT)} · {when}"))
    return lines


def _added(diff: dict) -> list[str]:
    rows = []
    for item in diff.get("items_added") or []:
        due = parse_time(item.get("due_at"))
        when = "无截止" if due is None else f"截止 {_clock(due.astimezone(TZ))}"
        rows.append((due or datetime.max.replace(tzinfo=TZ), (shorten(item.get("course_name"), COURSE_LIMIT), f"{shorten(item.get('name'), ITEM_LIMIT)} · {when}")))
    rows.sort(key=lambda row: row[0])
    return [pair for _due, pair in rows]


def _changed(diff: dict) -> list[str]:
    lines = []
    for item in diff.get("item_changes") or []:
        bits = []
        for field in item.get("fields") or []:
            bit = _field_bit(field)
            if bit:
                bits.append(bit)
        if not bits:
            continue
        lines.append((shorten(item.get("course_name"), COURSE_LIMIT), f"{shorten(item.get('name'), ITEM_LIMIT)} · " + "，".join(bits)))
    return lines


def _problems(snapshot: dict | None, extra: list[str] | None) -> list[str]:
    lines = []
    seen = set()
    for item in uncertain_items(snapshot):
        line = _named(item) + " · 提交状态不确定"
        if line not in seen:
            seen.add(line)
            lines.append(line)
    for problem in extra or []:
        text = _clip(str(problem).strip(), 40)
        if text and text not in seen:
            seen.add(text)
            lines.append(text)
    return lines


def _field_bit(field: dict) -> str:
    name = field.get("field") or ""
    label = _FIELD_LABEL.get(name, name)
    if name == "description":
        return "要求有改动"
    if name in _TIME_FIELDS:
        return f"{label} {_clock_value(field.get('before'))} → {_clock_value(field.get('after'))}"
    if name == "name":
        return f"名称 {shorten(field.get('before'), ITEM_LIMIT)} → {shorten(field.get('after'), ITEM_LIMIT)}"
    before = _compact(field.get("before"))
    after = _compact(field.get("after"))
    if before == after:
        return ""
    return f"{label} {before} → {after}"


def _grouped(pairs: list[tuple[str, str]]) -> list[str]:
    grouped: dict[str, list[str]] = {}
    order: list[str] = []
    for course, rest in pairs:
        if course not in grouped:
            order.append(course)
            grouped[course] = []
        grouped[course].append(rest)
    shown = 0
    hidden = 0
    lines: list[str] = []
    for course in order:
        rests = grouped[course]
        room = SECTION_LIMIT - shown
        if room <= 0:
            hidden += len(rests)
            continue
        lines.append(course)
        take = rests[:room]
        lines.extend(f"- {rest}" for rest in take)
        shown += len(take)
        hidden += len(rests) - len(take)
    if hidden:
        lines.append(f"还有 {hidden} 条")
    return lines


def _bullets(rows: list[str]) -> list[str]:
    shown = rows[:SECTION_LIMIT]
    lines = [f"- {row}" for row in shown]
    if len(rows) > SECTION_LIMIT:
        lines.append(f"还有 {len(rows) - SECTION_LIMIT} 条")
    return lines


def _section(title: str, rows: list[str]) -> list[str]:
    return [title, *(rows or ["无"]), ""]


def _named(item: dict) -> str:
    return f"{shorten(item.get('course_name'), COURSE_LIMIT)} / {shorten(item.get('name'), ITEM_LIMIT)}"


def _clock(value: datetime) -> str:
    return f"{value:%m-%d %H:%M}"


def _clock_value(value) -> str:
    parsed = parse_time(value) if isinstance(value, str) else None
    if parsed is not None:
        return _clock(parsed.astimezone(TZ))
    if not value:
        return "无"
    return _compact(value)


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _compact(value) -> str:
    if value is None or value == "":
        return "无"
    if isinstance(value, list):
        text = ",".join(str(part) for part in value)
    else:
        text = str(value)
    return shorten(text, 12)


def _login_name(email: str) -> str:
    if email.lower().endswith("@sjtu.edu.cn"):
        return email.split("@", 1)[0]
    return email


def _smtp(email: str) -> tuple[str, int, str]:
    domain = email.rsplit("@", 1)[-1].lower()
    found = _HOSTS.get(domain)
    if not found:
        raise RuntimeError(f"还不能给 {domain} 发信")
    return found


def _subject_from_body(body: str) -> str:
    first = body.splitlines()[0] if body else "作业报告"
    return first
