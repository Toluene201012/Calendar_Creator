---
name: sjtu-campus
description: >-
  Sync a Shanghai Jiao Tong University student's Canvas coursework with 交我办.
  Use when the user mentions oc.sjtu.edu.cn, Canvas assignments or quizzes,
  calendar.sjtu.edu.cn, 交我办, 任务, 日程, 同步, jAccount login, or cookies for those sites.
  Covers cookie login, fetching coursework, comparing it with the saved snapshot,
  checking off submitted tasks, creating or deleting tasks and events, and
  clearing agent calendar changes or their changelog.
---

# SJTU Canvas 与交我办

只处理当前登录学生自己的数据。不要访问 i.sjtu.edu.cn。不要在对话里打印 cookie，也不要索要 jAccount 密码。批量写入走 HTTP，不要用屏幕点击。

## 执行前确认

用户的指令不够明确时，先列出将要执行的操作，等用户再次确认后再动手。确认前可以读取快照和日历，不要创建、修改、删除任务或日程，也不要覆盖快照或清空记录。

指令不够明确，是指范围或动作还有第二种合理理解。例如：没说是一门课还是全部课程，没说是只看变动、打勾、新建、改提醒时间还是删除，没说「清空」是 `clear_agent_tasks` 还是 `clear_history`。

创建任务或日程时，下面这些参数用户没说，就先问，不要填一个默认值：

- 任务：给哪些作业建，提醒提前多久。
- 日程：标题、开始时间、结束时间、提醒提前多久、放在哪个日历。

问清并得到确认之前，不创建、不修改。

列出的内容包括：会读取哪里、会改哪些任务或日程、提醒提前多久、会不会保存快照、会不会改 changelog。用户改口后，按新的范围再列一次并等待确认。

范围和动作都已经说清时直接执行。点名了某一条任务的打勾或删除，以及按下面「同步」一节执行的同步请求，都属于已经说清。

代码在 `sjtu_campus/`。新能力加一个新模块，再在下面的表加一行。不要把新接口塞进已有模块。

| 模块 | 职责 |
| --- | --- |
| `sjtu_campus/session.py` | 读 `secrets/cookies.json`，没有有效内容时读 `secrets/cookies.example.json`。打开 Canvas 和日历会话。 |
| `sjtu_campus/canvas.py` | 读取课程、作业、测验。`fetch_snapshot` 只放在内存里，`load_snapshot` / `save_snapshot` 读写 `data/canvas/`。 |
| `sjtu_campus/changes.py` | 对比两份快照：课程变动、作业要求或时间变动、新提交。只返回结果。 |
| `sjtu_campus/links.py` | 记录作业和任务的对应关系，并按调用者给出的规则匹配。 |
| `sjtu_campus/tasks.py` | 创建、列出、修改、删除任务。`set_task_status` 把任务打勾或取消。每次写入都会记入 changelog。 |
| `sjtu_campus/events.py` | 创建、列出、删除日程。按日历名称查 id。创建和删除会记入 changelog。 |
| `sjtu_campus/changelog.py` | 保存日历写入记录。`clear_agent_tasks` 只撤 agent 的任务，`clear_history` 只清空记录。 |

这些函数都是零件。用户要同步、只看变动、只勾已交、或改提醒时间时，按那次要求挑选调用，不要再包一层写死的总流程。请求体和易错点在 [reference.md](reference.md)。

`python3 fetch_canvas.py` 会直接覆盖本地快照。同步时先 `load_snapshot()`，再 `fetch_snapshot()`，对比完再决定要不要 `save_snapshot()`。

## 登录

Cookie 只放在 secrets 文件里。

- **Canvas**（`oc.sjtu.edu.cn`）：`_normandy_session`、`_legacy_normandy_session`、`log_session_id`。`canvas_session()` 直接请求 `https://oc.sjtu.edu.cn/api/v1`。
- **交我办外壳**（`my.sjtu.edu.cn`）：这里的 `JSESSIONID` 只能读该站，包括 `GET /api/calendar/today`。它不能创建任务或日程。
- **日历应用**（`calendar.sjtu.edu.cn`）：`https://my.sjtu.edu.cn/ui/calendar/` 是这个站点的 iframe。该站自己的 `JSESSIONID` 不是登录态。登录态是 `jaccount.sjtu.edu.cn` 上的 `JAAuthCookie` 和 `JATrustCookie`。`calendar_session()` 带着这些 cookie 访问 `GET https://calendar.sjtu.edu.cn/login`，跟完 jAccount，再把新的日历 `JSESSIONID` 写回同一个 secrets 文件。

日历接口 302 到 `/login` 时，先刷新这次会话。secrets 里没有 jAccount cookie 时，让用户把 cookie 写进文件，不要改用浏览器点击。

## Canvas

用 `canvas_session()` 调官方 REST。翻页看响应头 `Link`；`per_page` 实际最多 50。跳过名为 `Undergraduate Students` 的课。

每门课先读已发布的 assignments（`include[]=submission`），再读 quizzes。同一份测验如果已经挂在 assignment 上，只保留一条。assignment 没有提交记录时，再请求 `GET /api/v1/courses/:id/quizzes/:quiz_id/submission`，用 `finished_at` 和 `workflow_state=complete`。不要保存 `validation_token`。

分类时区是 Asia/Shanghai：

- `upcoming`：截止时间还没到，而且没有迟交。
- `overdue`：截止已过且没有提交，或者提交时间晚于截止时间。`excused` 不算迟交。
- `past`：截止已过，并且按时提交。
- `undated`：没有 `due_at`。

每门课一个文件：`data/canvas/courses/<id>.json`，汇总在 `data/canvas/index.json`。

## 任务

用 `calendar_session()` 和 `sjtu_campus.tasks`。任务不是日程。任务的时间是绝对的 `reminderTime`，格式 `YYYY-MM-DD HH:MM:SS`，按上海时间理解。

截止前 3 小时提醒：把 Canvas 的 `due_at` 换到 Asia/Shanghai，减去 3 小时，传给 `create_task(..., reminder_time=..., reminder_on=True, reminder_minutes=0)`。标题用 `{课程名} {作业名}`。

`list_tasks(session, start, end)` 两个边界都要带上，格式同上。`delete_task(session, task_id)` 发送 JSON `{"id": "..."}`。

```python
from datetime import datetime
from sjtu_campus.session import calendar_session
from sjtu_campus.tasks import create_task, delete_task, list_tasks

session = calendar_session()
create_task(session, "测试任务", datetime(2026, 11, 30, 21, 30, 0))
found = list_tasks(
    session,
    datetime(2026, 11, 30, 0, 0, 0),
    datetime(2026, 11, 30, 23, 59, 59),
)
delete_task(session, found[0]["id"])
```

创建成功时 `data` 可能是 null。不带 `fromTime` 和 `toTime` 的列表是空的，要用带边界的 `list_tasks` 回读。

打勾是 `set_task_status(session, task, "DONE")`，取消是 `"TODO"`。它会原样保留标题和提醒时间。`task` 用列表里的那一条；缺 `reminderTime` 或 `reminderOn` 时会先读详情。

`reminder_before(due, hours)` 只计算绝对提醒时刻，小时数由这次请求决定。之前建过的任务用的是截止前 3 小时，以后不必沿用。

## 同步

用户要求同步时，按这个顺序组合，每一步都可以单独拿掉：

1. `previous = load_snapshot()`，`current = fetch_snapshot()`。此时不要写盘。
2. `diff_snapshots(previous, current)`。把课程增删、作业增删、截止时间、解锁时间、锁定时间、分值、题目要求、测验时限的变化告诉用户。没有旧快照时说明这是第一条基线，不要把现有课程说成新增。
3. 这些变化只报告，不自动改交我办里的标题或提醒时间。用户同意之后，再用 `edit_task` 或 `reminder_before` 去改。
4. 已提交的作业用 `submitted_items(current)`。其中迟交也算已提交。用 `load_links()` 和 `match_tasks` 找任务；还没有链接时，可以用 `suggest_title(课程名, 作业名)` 对上以前按这个标题创建的任务，然后 `remember` 并 `save_links`。状态仍是 `TODO` 的调用 `set_task_status(..., "DONE")`。对不上或标题重复的列出来问用户，不要猜，也不要为此新建任务，除非用户这次要求补建。
5. 报告完成后再 `save_snapshot(current)`，这样下次只看到新的变化。

只问「有什么变了」时停在第 2 步。只要求打勾时做第 4 步。

## 日程

用 `calendar_session()` 和 `sjtu_campus.events`。用 `calendar_id(session, "私人")` 按名称取日历，不要写死 id。

`create_event` 向 `/api/event/create` 发 JSON，返回事件 id。时间格式是 `YYYY-MM-DD HH:mm`。`reminder_minutes` 是开始前多少分钟提醒；`180` 可以保存，尽管页面下拉只有 -1、0、5、10、15、30、60、1440、10080。结束时间要晚于开始时间。

`delete_event` 用表单字段 `id` 和 `type=1` 调 `/api/event/delete`。这个接口发 JSON 不会删除，会返回「请选择需要删除的日程」。

这条路径已经验证过：创建返回 id，详情里 `reminderMinutes` 为 180，表单删除后详情取不到。不要再留一条测试日程。

## 修改记录

对日历的创建、修改、删除都从 `tasks.py` 和 `events.py` 写入 `data/calendar/changelog.json`。不要绕过这些函数直接请求写入接口，否则没有留痕。读取不记录。

这条记录从启用之后才开始。更早建的任务不在里面，`clear_agent_tasks` 不会动它们。

两个清空是不同的操作，不要互相代替：

- `clear_agent_tasks(session)`：处理记录里的任务。agent 创建的任务，若标题、状态和提醒仍与记录一致，就删除。agent 只改过、原先就存在的任务，恢复成改之前的内容，不删除。记录里没有的任务不动。用户在 agent 之后又改过的任务跳过，并告诉用户。日程只留在记录里，这个函数不删日程。
- `clear_history()`：把记录文件清空，之后重新记。不改日历。清空之后，以前的 agent 任务不再能被一次清除。

## 加一个模块

1. 新建 `sjtu_campus/<能力>.py`，会话从 `session.py` 取。
2. 域名和 cookie 只放在 `session.py`。
3. 在上面的表加一行，把请求形状补进 [reference.md](reference.md)。
4. 写入后读回来核对。探测用的数据在结束前删掉。
