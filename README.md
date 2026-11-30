# Schedule Creator

在这个仓库里用 Cursor 对话，把上海交大 Canvas（[oc.sjtu.edu.cn](https://oc.sjtu.edu.cn)）上自己的作业和测验，同步到交我办日历（[calendar.sjtu.edu.cn](https://calendar.sjtu.edu.cn)）。技能在 `.cursor/skills/sjtu-campus/`。需要 Python 3 和 `requests`。

只处理当前登录学生自己的数据。不要把 cookie 或密码发到对话里。

公开分支是 `main`。本地 `test` 分支保存个人 cookie 和课程数据，不要 push。检出 `main` 时，工作区里的这些文件会换成不含个人信息的版本。

## 能做什么

- 读取在读课程的作业和测验，按 overdue、upcoming、past、undated 存到 `data/canvas/`。名为 Undergraduate Students 的课会跳过。
- 同步时和上次记录对比。课程、截止时间、分值或题目要求有变化时先告诉你，不自动改已有任务。
- 已提交的作业，给对应的交我办任务打勾。迟交也算已提交。
- 按你指定的范围创建任务。提醒提前多久由你说明；没说会先问。
- 创建和删除日程。标题、起止时间、提醒提前多久和日历名称都要你说明；没说会先问。
- 删除本项目创建或改过的任务。你自己建的任务不动。
- 清空修改记录。这只清本地历史，不改日历。

每次创建、修改、删除任务，以及创建、删除日程，都会写入 `data/calendar/changelog.json`。

## 可以这样说

范围、动作和上表里的提醒参数都说清时会直接执行。还缺参数，或还能作另一种理解时，会先列出步骤，等你确认。

| 指令 | 结果 |
| --- | --- |
| 同步 | 重新抓取，报告变化；已提交且能对上的任务打勾 |
| 只看有什么变化 | 只对比并报告，不改日历 |
| 给未提交的 upcoming 作业和测验建任务，提醒截止前 3 小时 | 只建这些任务 |
| 把已提交的任务打勾 | 只打勾，不新建 |
| 删除「某条任务的标题」 | 删除这一条 |
| 清除你生成的所有任务 | 删除本项目留下的任务 |
| 清空修改历史 | 清空 changelog，日历不变 |
| 在私人日历建一条日程，标题和时间你来定 | 创建日程 |
| 删掉刚才那条日程 | 删除该日程 |

## 你需要提供

复制 `secrets/cookies.example.json` 为 `secrets/cookies.json`，把浏览器里已经登录的 cookie 写进去。`cookies.json` 和 `data/` 不会进入公开分支。这个文件为空时，会改读 example。

- `oc.sjtu.edu.cn`：`_normandy_session`、`_legacy_normandy_session`、`log_session_id`。用来读 Canvas。
- `jaccount.sjtu.edu.cn`：`JAAuthCookie`、`JATrustCookie`，以及该站上的 `JSESSIONID`。用来登录交我办日历。登录成功后，新的日历 `JSESSIONID` 会写回这个文件。
- `my.sjtu.edu.cn` 的 `JSESSIONID` 只能看交我办外壳，不能创建任务或日程。

Cookie 失效时，接口会要求重新登录。在浏览器里重新登录这两个网站，把新 cookie 写进同一个文件即可。
