# Calendar Creator

Calendar Creator 将上海交通大学 Canvas（[oc.sjtu.edu.cn](https://oc.sjtu.edu.cn)）的作业与测验同步到交我办日历（[calendar.sjtu.edu.cn](https://calendar.sjtu.edu.cn)）。技能写在 `.cursor/skills/sjtu-campus/SKILL.md`，任何能阅读该文件并运行 Python 的 agent 都可以执行。Cursor 会自动加载这份技能，其他 agent 只需读取同一文件。

本项目只访问当前登录学生本人的数据。请勿在对话中发送 cookie 或密码。

## 功能

- 读取在读课程的作业与测验，按 overdue、upcoming、past、undated 保存到 `data/canvas/`。名称为 Undergraduate Students 的课程会被跳过。
- 将最新数据与上次记录对比，并向用户报告变化。截止时间变化且已有对应任务时，删除原任务，并按原来的提醒提前量在新时间重建。
- 对已提交的作业，将对应的交我办任务标为完成。迟交同样视为已提交。提交状态无法判断时，先询问用户。
- 按用户指定的范围创建任务。提醒提前多久须由用户说明。
- 创建或删除日程。标题、起止时间、提醒提前多久和日历名称须由用户说明。
- 删除本项目创建或修改过的任务。用户自行创建的任务保持不变。
- 清空本地修改记录。该操作不改变日历内容，之后也不再追踪这些任务。

任务的创建、修改、删除，以及日程的创建、删除，都会写入 `data/calendar/changelog.json`。

## 环境

- Python 3
- `requests`（见 `requirements.txt`）
- 一个能阅读 `.cursor/skills/sjtu-campus/SKILL.md` 并在本仓库中执行代码的 agent

```bash
pip install -r requirements.txt
```

## 配置

将 `secrets/cookies.example.json` 复制为 `secrets/cookies.json`，并填入浏览器中已登录会话的 cookie。`cookies.json` 与 `data/` 不会纳入版本库。`cookies.json` 为空时，程序改读 example 文件。

Canvas 的 `token` 需要自行在网站上获取。登录 [oc.sjtu.edu.cn](https://oc.sjtu.edu.cn) 后，打开账户设置中的访问许可证，新建一个访问令牌，并把当时显示的令牌填入 `oc.sjtu.edu.cn` 的 `token`。离开该页面后无法再查看完整令牌，请当场复制。不要把令牌发到对话里。`token` 为空时，仍使用表中的 Canvas cookie。

| 站点 | 所需 cookie | 用途 |
| --- | --- | --- |
| `oc.sjtu.edu.cn` | `token`为空时才用 `_normandy_session`、`_legacy_normandy_session`、`log_session_id` | 读取 Canvas |
| `jaccount.sjtu.edu.cn` | `JAAuthCookie`、`JATrustCookie`，以及该站的 `JSESSIONID` | 登录交我办日历。程序用这些 cookie 完成登录，不保存日历站点自己的 cookie |

Cookie 失效时，请重新登录相应网站，并更新 `secrets/cookies.json`。

## 使用

下表不是全部指令，只说明这项技能可以完成哪些功能。更复杂的描述同样可以执行，agent 会按其中的范围和操作组合相应步骤。范围、操作和提醒参数都已明确时，会直接执行。参数缺失或存在其他合理解释时，会先列出即将执行的操作，经用户确认后再继续。

| 指令 | 结果 |
| --- | --- |
| 同步课程作业信息 | 重新抓取并报告变化；已提交且能对应的任务标为完成 |
| 查看课程作业有什么变化 | 只对比并报告，不修改日历 |
| 为还没提交的 upcoming 作业和测验创建任务，提醒时间是截止前 3 小时 | 只创建这些任务 |
| 把已经提交的作业任务标为完成 | 只更新完成状态，不新建任务 |
| 删除任务「任务标题」 | 删除这一条任务 |
| 清除本项目创建的所有任务 | 删除本项目留下的任务 |
| 清空修改历史 | 清空 changelog，不修改日历 |
| 在私人日历创建一条日程，标题是……，从……到……，提前……分钟提醒 | 创建日程 |
| 删除刚才创建的日程 | 删除该日程 |
