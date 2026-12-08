# 市立工艺馆离线口述导览

录音员登记原件及取用范围，校样员试听木版和铜版的馆稿，值班员冻结获批修订。展位台领取指定发行后可断开源站，观众到各展位才选择简讲或详讲。下一班值班员按听程号核对实际听到的声音及出处。

需要 Python 3.11，使用标准库。以下命令在项目根目录执行。完整回归入口由控制台在物化时提供。

```text
python3 -B check_project.py
python3 -B -m play.console demo
```

演示使用临时源站库与本站库。它通过真实环回 HTTP 领取固定包，关闭源站，再完成两处详讲与封存查询。样例使用单声道、16 位小端 PCM、8000 Hz。两处共用开场 `[11,12,13]`，详讲及收尾采样值各异。正式路线共 14 帧。校样可在木版开场后增加两帧静音，双详讲试听此时为 16 帧。

## 源站

```text
python3 -B -m release.server --db source.sqlite init --samples
python3 -B -m release.server --db source.sqlite serve --port 8070
```

请求和响应使用 JSON。`pcm` 是原始 PCM 的 Base64 文本。返回的 `start`、`end` 是原录音的半开帧区间，试听明细中的 `output_start`、`output_end` 是输出中的半开帧区间。帧端点必须是整数，布尔值、空区间和越界均拒绝。登记使用固定身份，同号同内容可重复提交，同号内容冲突拒绝。样例初始化保留已有同号记录，依赖可用时补齐缺项。

| 接口 | 请求与结果 |
| --- | --- |
| `POST /recordings` | `{id, pcm, usable}` 登记录音。`usable` 可省略，默认允许校样。返回身份、帧数和资格。 |
| `POST /segments` | `{id, recording, start, end}` 登记具名片段，返回音频与出处。 |
| `GET /segments/{id}` | 试听具名片段。 |
| `POST /audio/slice` | `{recording, start, end}` 直接试听合法原音范围。 |
| `POST /drafts` | `{guide, revision, stops}` 保存独立修订。`GET /drafts/{guide}/{revision}` 读取。 |
| `POST /proofs` | `{guide, revision, confirm, choices}` 检查全部可达内容并试听。`confirm` 默认 `false`，`choices` 默认 `{}`。合格且确认时返回 `approval`。 |
| `GET /proofs/{guide}/{revision}` | 读回已保存校样，按默认简讲试听。 |
| `POST /releases` | `{guide, revision, approval}` 发行该确切获准修订，返回 `release_id`。 |
| `POST /releases/{id}/pickup` | 领取固定 JSON 包，可重复领取。请求体可省略或为 `{}`。 |
| `GET /releases/{id}/pickups` | 查该发行的领取序号。 |

每个展位填写 `{id, opening, choices, resume, body}`。`opening` 和 `body` 是按顺序编排的段落。每段有展位内唯一的 `id`，并填写 `segment`、`recording/start/end` 或 `silence` 三种来源之一。静音长度为正整数帧。`choices` 若提供，则必须是非空的 `short`、`long` 两条段落列表，`resume` 必须是本展位 `body` 的首段 ID。单路展位可以省略 `choices` 和 `resume`，`body` 可为空。试听在 `choices` 中按展位 ID 指定 `short` 或 `long`，可选展位缺省时使用 `short`。同一原件可用于多段，`展位ID.段落ID` 表示每次出现。`samples/workday.json` 展示完整的工作日馆稿。

源站以 HTTP 400 拒绝无效请求，404 报告未知身份，409 拒绝缺少确切批准的发行。校样材料及接续错误返回 422 和按 `position` 定位的 `issues`，其中包含错误代码和说明。结构错误在保存草稿时返回 400，已有稿件和校样保留。

## 本站

```text
python3 -B -m play.console --db desk.sqlite init --samples
python3 -B -m play.console --db desk.sqlite install --file received.json
python3 -B -m play.console --db desk.sqlite start --json '{"session":"H1","release_id":"R1"}'
python3 -B -m play.console --db desk.sqlite advance --json '{"session":"H1"}'
python3 -B -m play.console --db desk.sqlite choose --json '{"session":"H1","choice":"long"}'
python3 -B -m play.console --db desk.sqlite status --json '{"session":"H1"}'
python3 -B -m play.console --db desk.sqlite close --json '{"session":"H1"}'
python3 -B -m play.console --db desk.sqlite lookup --json '{"session":"H1"}'
```

`received.json` 是领取接口返回的原包。`advance` 的顶层状态为 `played`、`waiting` 或 `completed`。`played` 同时返回该次已登记的实播和推进后的听程状态，`waiting` 返回当前展位及可选值。`choose` 只提交选择，下一次 `advance` 才实际输出。非法值、提前选择、未完程封存与未知编号返回明确错误及非零退出码。`status` 返回现场进度和实播，`close` 固定已完程结果，`lookup` 按原号读取。支持版本 1 的单路包和旧封存件。`init --samples` 可重复执行，补入缺少的 R0 和 H0；正常发行可另行装入。本站动作以装入的包和本站库为依据，每次调用重开本站库。

`play.console.run_site_action` 是本地 JSON 动作的 Python 入口。底层 SQLite 函数接受调用者提供的连接。源站请求和本站动作各自建立事务，保证批准材料或实播进度在同一提交中写入。
