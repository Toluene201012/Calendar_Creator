# 已核对的接口

- Canvas：`https://oc.sjtu.edu.cn/api/v1`
- 日历应用：`https://calendar.sjtu.edu.cn`

日历的写操作都要先 `calendar_session()`。除删除日程外，日历请求用 JSON。

## Canvas

| 调用 | 用途 |
| --- | --- |
| `GET /users/self` | 确认 Canvas cookie。 |
| `GET /courses?enrollment_state=active&include[]=term&per_page=50` | 在读课程。用响应头 `Link` 翻页。 |
| `GET /courses/:id/assignments?include[]=submission&per_page=50` | 作业和内嵌的提交。 |
| `GET /courses/:id/quizzes?per_page=50` | 测验。404 表示这门课没开测验。 |
| `GET /courses/:id/quizzes/:quiz_id/submission` | 当前用户的测验提交。`quiz_submissions[0].finished_at` 是提交时间，`workflow_state=complete` 表示已完成。空列表表示没开始。 |

不要用 `/users/self/todo`、`/planner/items`、`/calendar_events` 当截止日期来源，这套校园实例里它们是空的。以每条 assignment 或 quiz 的 `due_at` 为准。

## 任务

| 调用 | 请求 |
| --- | --- |
| `POST /api/task/create` | JSON：`title`、`reminderOn`、`reminderTime`（`YYYY-MM-DD HH:MM:SS`）、`reminderMinutes`（用 0，响铃时刻就是 `reminderTime`）。成功是 `success: true`，`data` 可以是 null。 |
| `GET /api/task/list?fromTime=&toTime=` | 两个边界都必填，格式同上。`data` 是任务数组（`id`、`title`、`status`、`reminderTime`）。 |
| `POST /api/task/delete` | JSON `{"id": "<task id>"}`。 |
| `GET /api/task/detail?id=` | 单条任务。打勾前如果列表里没有 `reminderOn`，用它补齐。 |
| `POST /api/task/edit` | JSON：`id`、`title`、`status`（`TODO` 或 `DONE`）、`reminderOn`、`reminderTime`、`reminderMinutes`。页面上的勾选框就是在这两个状态之间切换，其余字段保持原值。 |

## 修改记录

`data/calendar/changelog.json` 的每条含 `at`、`kind`（`task` 或 `event`）、`action`（`create`、`edit`、`delete`）、`target_id`、`before`、`after`。任务的 `before` / `after` 只留 `title`、`status`、`reminderOn`、`reminderTime`、`reminderMinutes`。创建接口没有返回 id 时，`target_id` 为空并带 `note: id_not_found`，一键清除不会猜是哪一条。

## 快照对比

`diff_snapshots` 比较的课程字段：`name`、`course_code`、`term`。作业字段：`name`、`due_at`、`unlock_at`、`lock_at`、`points_possible`、`description`、`submission_types`，以及 `quiz.time_limit`、`quiz.allowed_attempts`、`quiz.question_count`、`quiz.quiz_type`。说明文字只保留前后各一段摘要。

作业身份是 `课程id:assignment:作业id`；没有作业 id 的测验用 `课程id:quiz:测验id`。

`submitted_items` 看提交记录，不看 `upcoming` / `past`。截止前交过的作业在截止前仍是 `upcoming`，但已经算提交。

任务对应关系在 `data/canvas/task_links.json`，形如 `{ "links": { "<item key>": {"task_id": "", "title": ""} } }`。 |

`GET /api/todo?userId=` 不登录也返回空的 success。不要用它。

## 日程

| 调用 | 请求 |
| --- | --- |
| `GET /api/calendar/list` | `data.my[]` 含 `id`、`name`、`role`。要写入的日历需要 `WriteEvent`。名称有 `私人`、`会议`、`课程`、`校历`。 |
| `POST /api/event/create` | JSON。必填：`calendarId`、`title`、`startTime`、`endTime`（`YYYY-MM-DD HH:mm`）、`reminderMinutes`、`reminderOn`。同时带上 `allDay: false`、`status: "在忙"`、`importance: "LOW"`、`recurrence: null`、`attachments: []`。响应 `data` 是事件 id。 |
| `GET /api/event/list?startDate=&endDate=&weekly=false` | 边界是 `YYYY-MM-DD HH:mm`。只有日期会 400。`data.events[]` 含个人日程和课程。 |
| `GET /api/event/detail?id=&calendarId=` | 完整日程，含已保存的 `reminderMinutes`。 |
| `POST /api/event/delete` | 表单字段 `id` 和 `type=1`。发 JSON 会得到 `success: false` 和「请选择需要删除的日程」。 |

页面可选的 `reminderMinutes`：-1（关闭）、0、5、10、15、30、60、1440、10080。用 `180` 创建后，详情读回仍是 180。

## Cookie 键

```json
{
  "oc.sjtu.edu.cn": {"_normandy_session": "", "_legacy_normandy_session": "", "log_session_id": "", "token": ""},
  "my.sjtu.edu.cn": {"JSESSIONID": ""},
  "calendar.sjtu.edu.cn": {"JSESSIONID": "", "PORTAL_LOCALE": "zh"},
  "jaccount.sjtu.edu.cn": {
    "JAAuthCookie": "",
    "JATrustCookie": "",
    "__Host-shib_idp_session": "",
    "__Host-JSESSIONID": "",
    "JSESSIONID": ""
  }
}
```

`_ga` 是统计 cookie，不是登录态。

## 作业报告邮件

`secrets/email.json` 不进版本库。示例是 `secrets/email.example.json`。只有这两项，邮件发给 `email` 自己：

```json
{
  "email": "",
  "authorization_code": ""
}
```

`email` 是完整邮箱。交大邮箱登录时用 `@` 前面的 jAccount，其他邮箱用完整地址。不要把授权码写进示例文件。

发信服务器按下表选择，不写进 `email.json`。端口 465 用 SSL，587 用 STARTTLS。

| 域名 | 服务器 | 端口 |
| --- | --- | --- |
| `sjtu.edu.cn` | `mail.sjtu.edu.cn` | 465 |
| `qq.com`、`foxmail.com` | `smtp.qq.com` | 465 |
| `163.com` | `smtp.163.com` | 465 |
| `126.com` | `smtp.126.com` | 465 |
| `yeah.net` | `smtp.yeah.net` | 465 |
| `gmail.com` | `smtp.gmail.com` | 465 |
| `outlook.com`、`hotmail.com`、`live.com` | `smtp.office365.com` | 587 |

表里没有的域名不能发。

已经写进报告的条目在 `data/canvas/reported.json`，形如 `{ "attention": [], "added": [], "changes": [] }`。`attention` 和 `added` 是作业身份。`changes` 是某次字段变化。提交状态不确定不写进报告，也不放进未交。
