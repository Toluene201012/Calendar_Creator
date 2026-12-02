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
from sjtu_campus.changes import diff_snapshots, is_submitted, item_key, uncertain_reason
from sjtu_campus.session import ROOT

PATH = ROOT / "secrets" / "email.json"
SEEN_PATH = ROOT / "data" / "canvas" / "reported.json"
TZ = ZoneInfo("Asia/Shanghai")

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


def build_report(
    current: dict | None,
    previous: dict | None,
    problems: list[str] | None = None,
    now: datetime | None = None,
) -> str:
    """Render the four-section report. An empty previous snapshot is not a baseline.

    Items already written into an earlier report are left out. This call records
    the items it includes, so the next call does not repeat them.
    """
    moment = now or datetime.now(TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    else:
        moment = moment.astimezone(TZ)
    seen = _load_seen()
    baseline = previous if _has_courses(previous) else None
    diff = diff_snapshots(baseline, current)
    attention, attention_ids = _attention(current, moment, seen["attention"])
    lines = [f"作业报告 {moment:%m-%d %H:%M}", ""]
    lines.extend(_section("未交或今天截止", _grouped(attention)))
    added_ids: list[str] = []
    change_ids: list[str] = []
    if baseline is None:
        lines.extend(_section("新发布", ["没有上次记录"]))
        lines.extend(_section("有修改", ["没有上次记录"]))
    else:
        added, added_ids = _added(diff, seen["added"])
        changed, change_ids = _changed(diff, seen["changes"])
        lines.extend(_section("新发布", _grouped(added)))
        lines.extend(_section("有修改", _grouped(changed)))
    lines.extend(_section("这次的问题", _bullets(_problems(problems))))
    _remember(seen, attention_ids, added_ids, change_ids)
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


def _attention(snapshot: dict | None, now: datetime, seen: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    rows = []
    if not snapshot:
        return [], []
    for payload in snapshot.get("courses") or []:
        for course, item in iter_items(payload):
            if is_submitted(item) or uncertain_reason(item):
                continue
            key = item_key(course.get("id"), item)
            if key in seen:
                continue
            due = parse_time(item.get("due_at"))
            if due is None:
                continue
            local = due.astimezone(TZ)
            today = local.date() == now.date()
            if item.get("status") != "overdue" and not today:
                continue
            rows.append((0 if today else 1, local, course, item, today, key))
    rows.sort(key=lambda row: (row[0], row[1], row[5]))
    lines = []
    keys = []
    for _order, local, course, item, today, key in rows:
        if today and local < now:
            when = f"今天 {local:%H:%M} 已过"
        elif today:
            when = f"今天 {local:%H:%M}"
        else:
            when = f"{local:%m-%d} 未交"
        lines.append((_label(course.get("name")), f"{_label(item.get('name'))} · {when}"))
        keys.append(key)
    return lines, keys


def _added(diff: dict, seen: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    rows = []
    for item in diff.get("items_added") or []:
        key = item.get("key") or ""
        if not key or key in seen:
            continue
        due = parse_time(item.get("due_at"))
        when = "无截止" if due is None else f"截止 {_clock(due.astimezone(TZ))}"
        rows.append((due or datetime.max.replace(tzinfo=TZ), key, (_label(item.get("course_name")), f"{_label(item.get('name'))} · {when}")))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [pair for _due, _key, pair in rows], [key for _due, key, _pair in rows]


def _changed(diff: dict, seen: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    lines = []
    keys = []
    for item in diff.get("item_changes") or []:
        bits = []
        fresh = []
        for field in item.get("fields") or []:
            ident = _change_id(item.get("key") or "", field)
            if ident in seen:
                continue
            bit = _field_bit(field)
            if not bit:
                continue
            bits.append(bit)
            fresh.append(ident)
        if not bits:
            continue
        lines.append((_label(item.get("course_name")), f"{_label(item.get('name'))} · " + "，".join(bits)))
        keys.extend(fresh)
    return lines, keys


def _problems(extra: list[str] | None) -> list[str]:
    lines = []
    seen = set()
    for problem in extra or []:
        text = re.sub(r"\s+", " ", str(problem).strip())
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
        return f"名称 {_label(field.get('before'))} → {_label(field.get('after'))}"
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
    lines: list[str] = []
    for course in order:
        lines.append(course)
        lines.extend(f"- {rest}" for rest in grouped[course])
    return lines


def _bullets(rows: list[str]) -> list[str]:
    return [f"- {row}" for row in rows]


def _section(title: str, rows: list[str]) -> list[str]:
    return [title, *(rows or ["无"]), ""]


def _label(value) -> str:
    text = "" if value is None else str(value).strip()
    return text or "未命名"


def _clock(value: datetime) -> str:
    return f"{value:%m-%d %H:%M}"


def _clock_value(value) -> str:
    parsed = parse_time(value) if isinstance(value, str) else None
    if parsed is not None:
        return _clock(parsed.astimezone(TZ))
    if not value:
        return "无"
    return _compact(value)


def _compact(value) -> str:
    if value is None or value == "":
        return "无"
    if isinstance(value, list):
        return ",".join(str(part) for part in value)
    return str(value)


def _change_id(key: str, field: dict) -> str:
    payload = {
        "key": key,
        "field": field.get("field"),
        "before": field.get("before"),
        "after": field.get("after"),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)


def _load_seen() -> dict[str, set[str]]:
    found = {"attention": set(), "added": set(), "changes": set()}
    if not SEEN_PATH.exists():
        return found
    data = json.loads(SEEN_PATH.read_text())
    for name in found:
        found[name] = {str(item) for item in data.get(name) or []}
    return found


def _remember(seen: dict[str, set[str]], attention: list[str], added: list[str], changes: list[str]) -> None:
    if not attention and not added and not changes:
        return
    seen["attention"].update(attention)
    seen["added"].update(added)
    seen["changes"].update(changes)
    SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {name: sorted(values) for name, values in seen.items()}
    SEEN_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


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
