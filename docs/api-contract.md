# Windows Demo 接口契约

接口以 `/api/v1` 为前缀。普通 JSON 请求返回 `{ok: true, data: ...}` 或 `{ok: false, error: ...}`，运行事件使用 SSE。儿童界面优先读 `error.messageForChild`，分支判断使用 `error.code`。字段定义可对照[接口模型](../backend/api/dto.py)及[协议文件](../schemas/)。

| 功能 | 入口 |
| --- | --- |
| 启动、积木和课程 | `GET /startup/check`、`GET /blocks/schema`、`GET /course`、`GET /course/{course_id}` |
| 反馈与总结 | `POST /session/feedback`、`GET /session/summary` |
| 临时练习 | `POST /practices`、`GET /practices/{practice_id}` |
| 运行 | `POST /runs`、`GET /runs/{request_id}`、`GET /runs/{request_id}/events`、`POST /runs/{request_id}/cancel` |
| 作品 | `POST /projects/save`、`POST /projects/load` |
| 辅导与诊断 | `POST /tutor/chat`、`GET /matrix`、`GET /diagnostics/logs` |

## 1. `GET /api/v1/startup/check`

关键响应字段

| 字段 | 类型 | 语义 |
|---|---|---|
| `elapsedMs` | int | 实际检查耗时，缓存命中时返回原检查耗时 |
| `cached` | bool | 本次响应是否来自缓存 |
| `courseId` | string | 当前配置课包的标识 |
| `contentVersion` | string | `"x.y.z"` 内容版本，供前端对齐课程与回复包 |
| `runCapability` | object | `{canRun, reasonCode, reasonForChild, workerReady, blockedTaskIds, contentVersion}` |
| `tutorSpeechEnabled` | bool | SIS 语音是否可用（缺省 `false`），见[第 11 节](#11-ai-老师语音对话080可选能力) |
| `tutorModerationEnabled` | bool | 内容审核是否可用（缺省 `false`），见[第 13 节](#13-内容审核可选能力) |

`runCapability` 是运行门禁的单一真源：`worker` 检查未通过时 `canRun=false`、`reasonCode=RUNNER_UNAVAILABLE`；课程部分受限时 `canRun=true` 但 `blockedTaskIds` 列出受限任务。不能仅用顶层 `status=degraded` 判断可运行性。

## 2. `GET /api/v1/runs/{request_id}`

只读运行摘要，用于前端离开运行上下文时等待终态：

```json
{"ok": true, "data": {"requestId": "run-...", "finished": true, "status": "cancelled", "errorCategory": "cancelled"}}
```

- `status`：`running` 或六种终态之一。
- 标识非法（长度 1–64、`[A-Za-z0-9_-]`）→ `422 RUN_REQUEST_INVALID`。
- 不存在或超过 300 秒保留期 → `404 RUN_NOT_FOUND`。

## 3. `POST /api/v1/runs`

- `requestId` / `cancelToken` 约束：长度 1–64，字符集 `[A-Za-z0-9_-]`；不合法 → `422 RUN_REQUEST_INVALID`。
- 保留期内重复 `requestId` → `409 RUN_ID_CONFLICT`，不覆盖旧记录。
- 受理前完成门禁：`accepted` 收紧为“通过门禁且具备执行条件”。
- 常见受理错误

| 错误码 | HTTP | 含义 |
|---|---|---|
| `RUN_REQUEST_INVALID` | 422 | 标识不合法 |
| `RUN_ID_CONFLICT` | 409 | 保留期内重复标识 |
| `RUNNER_UNAVAILABLE` | 503 | worker 未通过启动检查 |
| `RUN_START_FAILED` | 503 | 后台线程启动失败 |
| `TASK_NOT_RUNNABLE` | 409 | 目标任务受限 |

同一 `requestId` 的 SSE `result` 帧恰好一次；编排异常也会收敛为 `crashed` 终态并释放运行槽。

停止请求携带该次提交的 `cancelToken`。停止响应表示请求得到处理，前端以 SSE 终态或运行摘要的 `finished` 确认结束。摘要用于恢复状态，完整舞台数据取自 SSE 结果。

## 4. 自评与反馈

- `POST /session/feedback` 的 `skip` 归属由请求中的 `taskId` 决定。前端在发起操作时捕获任务标识。

## 5. 课程与内容

- `GET /course` 返回 `CMK_COURSE_DIR` 配置的活动课包。旧入口 `GET /course/{course_id}` 仍可用，路径 ID 需与活动课包的 `courseId` 一致。
- 响应中的 `entryTaskId` 指向主任务。任务的 `nextTaskId`、`successCriteria`、`programCriteria`、`structureCriteria`、`executionCriteria` 和 `teaching` 来自课包。总结按任务链接推荐首个可运行且尚未完成的关卡。
- 执行条件 `{kind:"motion.turn_left", inside:"control.if", atElement:"crossing-main", only:true}` 校验已执行动作属于指定分支，且发生在指定舞台元素所在的格子上；`atKind` 可以换成按标签种类（`路口`/`岔路`/`终点`/`起点`）判定，两者都不写时只核对分支归属。`kind` 取 `motion.turn_left` 或 `motion.turn_right`，两种转向积木的度数都不超过 180 度（`degrees` 记为正数，方向由积木种类决定）。开启 `only` 时整轮只允许该类动作出现一次。后端用完整事件和舞台终态核对，证据不完整时该条件无法通过。
- 结构条件 `{kind:"motion.move", inside:"control.repeat", only:true}` 只看程序树：必须有一块 `kind` 动作放在 `inside` 容器里；`only` 为真时全树只允许这一块该动作。它不读运行事件，证据不足（画布空、没接到「当开始」）一律判不通过。可选 `pattern` 指定结构没成立时的错因，缺省时由辅导层按步数与结构事实推断。执行条件没满足时，后端按「没做这个动作 / 动作放错容器 / 时机或次数不对」分类，分别对应 `turn_off_marker`、`branch_not_used` 等错因。
- 命名判据 `programCriteria` 现有两个值：`square_single_repeat`（正方形：有一个重复积木，重复次数大于 1，且循环体里前进和转弯都在；角度、尺寸、方向、是否唯一循环都不在这里判）与 `rectangle_two_sides`（长方形：两条边分别用两个不同次数的重复，四角各转一个直角，循环外没有前进）。长方形按执行顺序摊平后判，平铺（四条边各一个重复）与嵌套（`重复 2 次` 包住长边、短边两个重复）都算；详见 [验收第 35 节](acceptance.md#35-长方形接受嵌套写法2026-12-04)。命名判据和结构条件一样只作教学目标，不挡完成。
- 路线判据 `teaching.pathCriteria: true`（正方形题与所有生成的相似题都打开）：回放拐点必须与 `teaching.stageGoal.route` 逐点一致，不一致记为完成失败（不是教学提示）；轨迹不可核对时按判不过处理。未声明该字段的任务，路线仍只用于展示与偏离提示。
- 课程加载期对每个任务 `initialProgram` 执行完整程序结构校验：
  - 结构/规模/课程引用错误 → 课程加载失败（既有 `COURSE_VERSION_UNSUPPORTED`，开发者详情含 `task/code/block`）；
  - 含不可运行积木 → 仅该任务 `blocked`，其他任务不受影响。
- 课程缓存键加入内容指纹（三份内容文件的 `size + mtime_ns`）；同一请求周期内课程、任务与辅导回复使用同一 `CourseBundle`。

## 6. 日志

- `stderrSummary` 最长 160 字符，脱敏后写入开发诊断日志。浏览器的 `result.stderr` 为空字符串。
- 日志仍不记录 `cancelToken`、儿童输入全文与源码全文。

## 7. 当前作品与程序校验

- 重复次数接受 `1–100` 的整数。「重复执行直到」在判断成立之前一直重复动作，判断一开始就成立时一次都不执行；里面没有动作会被拒绝编译（`PYTHON_COMPILE_ERROR`），判断永远不成立时由单次运行的时间上限停止。新放置的「向前走」每次走一步，旧作品的 `steps` 仍接受 `1–100` 的整数。转角接受 `0–180` 的有限数值（含小数），方向由积木种类决定：「左转」沿逆时针、「右转」沿顺时针。「面向方向」接受 `0–360` 的有限数值（含小数），直接设定朝向：`0` 是右边（`+x`），角度按逆时针增大，`360` 等同 `0`。正方形按归一化后的 `90°` 或 `270°` 验证直角。这些参数在作品格式中也可存放 `value.number` 积木。移走数字积木后恢复字段默认值。
- 循环体按 `body` 数组顺序处理每条语句链，各链自头部沿 `next` 执行。
- 当前作品格式的 `courseRef.version` 必须是正整数。格式不合法时，保存和打开返回 `422 PROGRAM_SCHEMA_INVALID`。课程版本格式合法但本机缺失时，保存返回 `409 COURSE_VERSION_UNSUPPORTED`，打开返回只读结果和原因。
- 旧版作品迁移时可将整数版本字符串转换为整数。无法转换的旧版版本字符串返回 `422 PROGRAM_MIGRATION_FAILED`。
- 允许作品草稿保存空的必填表达式槽。运行时仍要求填满这些槽，语句链和语句体拒绝表达式节点。
- 保存、加载和运行接受作品格式 v1 的单链 `root` 以及 [v2 的 `stacks`](../schemas/program.v2.json)。v2 中每组保存整数坐标 `x`、`y` 和积木树 `root`，积木编号在整个作品内唯一。
- v2 按 `stacks` 顺序执行以 `event.start` 开头的脚本，独立草稿也可保存。由旧作品转换的无开始积木脚本可使用 `legacy: true` 延续原来的运行行为。

## 8. AI 教学增强

当前工作台使用以下可选字段。运行和辅导仍接受旧版请求。

- `learningContext.scope` 包含 `contentVersion`、`workspaceId`，也接受 `courseId`、`taskId`。课程版本变化时复用 `COURSE_VERSION_UNSUPPORTED` 错误，提示刷新课程。
- 运行请求在 `learningContext` 可带最近八个已呈现提示 ID 和 `workspaceSource`。
- 运行 SSE `result.learning` 包含 `outcome`、`pattern`、`facts`、`traceQuality` 和可空的 `replay`。`replay.actions` 包含积木 ID、动作种类、动作参数、轮次及执行后的舞台状态。正方形、配置了结构条件或执行条件的任务还返回 `routeMet`、`structureMet`。字段附在浏览器 SSE 结果，运行摘要和作品使用原有格式。
- `result.success` 只表示「做到没有」：舞台终态与执行时机都满足才算完成。`result.failures` 因此只装挡住完成的原因；写法类结论（结构条件不满足、动作没放进要求的容器、多做了可以省掉的动作、临时练习的结构对不上）放在 `result.teachingNotes`，不影响 `success`。两条互不覆盖：完成但写法没达标的运行会同时出现 `success=true` 与 `teachingNotes` 非空。
- 执行条件按两个维度判定：`inside`/`only` 属于写法（进 `teachingNotes`），`atElement`/`atKind` 属于行为（进 `failures`）。轨迹不可核对时按判不过处理，不猜原因。
- `pattern` 词表 12 项：`program_invalid`、`run_incomplete`、`not_run`、`square_loop_structure`、`action_outside_loop`、`loop_count_mismatch`、`move_steps_mismatch`、`turn_off_marker`、`branch_not_used`、`route_mismatch`、`goal_met`、`unknown`。分支类错因只在执行条件没满足且轨迹可核对时出现：「动作放错容器」给 `branch_not_used`，「时机或次数不对」给 `turn_off_marker`（前进类动作仍归 `action_outside_loop`）；`route_mismatch` 在路线判据未通过、且步数/容器/时机都排除了更具体原因时出现。
- 辅导请求可带当前 `program`、`runRequestId` 和 `seenHintIds`。回复用 `controls` 给出本轮可用的后续动作：`locate_block` 带积木 ID，`replay` 带运行 ID；`hintId` 只在给出提示层级时出现。定位与回放只使用属于当前工作区的程序和结果。
- 课程总结返回 `nextTaskId`。配置迁移题时还返回带任务标题的 `transfer`，有可引用的观察时补充 `observation`。已验证提示记为 `assisted`。任务工作区明确上报空列表时记为 `none`。缺少帮助证据时记为 `unknown`。
- 模型回复只用于生成课堂文字。解析失败、超时或措辞不合规时回退到本地回复，`fallbackReason` 记录原因，`mode` 说明实际来源。

## 9. 网页模型接入与多轮教学

网页模型通过测试和启用后参与本轮辅导。课堂回复的 `mode` 和 `fallbackReason` 表示实际来源。辅导面板始终是多轮对话形态。

### 9.1 接入方式

浏览器通过本机 FastAPI 调用供应商。连接测试通过后，网页配置及密钥保存到 `model-config.local.json`，随服务启动加载。公开响应、日志、作品和 SSE 只使用非凭据字段。

### 9.2 `GET /api/v1/tutor/model-config`

- 请求：无查询参数。
- 响应 `data` 包含 `effectiveMode(mock|model)`、`source(default|env|web)`、`revision(int≥0)`、`baseUrl(string|null)`、`model(string|null)`、`apiKeyConfigured(bool)`。存在已保存的待启用配置时，另返回 `testedConfig`，包含 `baseUrl`、`model` 和 `testId`。
- `source=env` 表示部署方用 `CMK_MODEL_BASE_URL`、`CMK_MODEL_NAME`、`CMK_MODEL_API_KEY` 接管：`effectiveMode=model`，响应不返回密钥，也不返回 `testedConfig`；网页配置只读，`POST /test`、`/activate`、`/disable` 一律 403 `FORBIDDEN`。三项不齐或地址/密钥非法时该来源不生效，启动日志记 `model_env_ignored`（`category` 为 `incomplete` / `invalid`）。
- 只校验回环对端与 `Host`，不要求 `Origin`；不写状态、不触网。
- 所有响应带 `Cache-Control: no-store`。

### 9.3 `POST /api/v1/tutor/model-config/test`

- 请求字段为 `expectedRevision(int≥0)`、`baseUrl(≤512, HTTPS)`、`model(≤160)` 和 `apiKey(≤2048)`。同一地址可省略密钥以复用已保存的值。
- 响应：`testId`、`revision`、`model`、`latencyMs`、`expiresAt`（UTC，`Z` 结尾）。
- 通过条件包括同源检查、DTO 检查、地址检查、上游返回非空 JSON 对象及本机文件写入成功。已保存的候选在重启后仍可凭 `testId` 启用，直到被替换或启用。`expiresAt` 为兼容旧版保留。测试期间课堂继续使用当前配置。
- 地址策略：仅公开 HTTPS 域名；拒绝凭据、查询、片段、IP 字面量、私网/回环/链路本地/保留/多播、`..`、超长与已含 `/chat/completions` 的地址。

### 9.4 `POST /api/v1/tutor/model-config/activate`

- 请求包含 `expectedRevision` 和 `testId`。再次启用已暂停的课堂模型时省略 `testId`。
- 配置写入成功后进入 `source=web`、`effectiveMode=model`，递增 `revision`。新候选启用后即被消费。

### 9.5 `POST /api/v1/tutor/model-config/disable`

- 请求：`expectedRevision`。
- 切回 `mock` 并保留已保存的课堂模型和待启用配置。重启后保持演示模式，直到再次启用。已处于 `mock` 且无进行中的测试时，重复停用幂等。

### 9.6 配置错误映射

| 失败类别 | 复用错误码 | HTTP | 说明 |
|---|---|---|---|
| `invalid` | `PROGRAM_SCHEMA_INVALID` | 422 | 地址或参数不合法 |
| `forbidden` | `FORBIDDEN` | 403 | 同源/私网/重定向 |
| `conflict` | `RUN_ID_CONFLICT` | 409 | `expectedRevision` 不符 |
| `expired` | `COURSE_VERSION_UNSUPPORTED` | 409 | 候选过期/被替换/已消费 |
| `auth`、`endpoint`、`rate_limit`、`timeout`、`refusal`、`invalid_response` | `TUTOR_UNAVAILABLE` | 502 | 上游失败，`error.category` 承载细分 |
| `storage` | `TUTOR_UNAVAILABLE` | 500 | 本地配置文件写入失败，当前模式与待启用候选保持有效 |

网页设置使用 `error.category` 映射短提示。课堂的网络错误返回 `mode=mock` 及 `fallbackReason`，以便继续练习。

### 9.7 多轮字段

`learningContext.turnId` 标识一次提交，重复提交相同内容复用已完成结果。`replyToTurnId` 引用同工作区、同程序摘要、同运行及模型配置下当前待答的问题。回复返回 `turnId`、`awaitingAnswer` 与本轮 `controls`。提交冲突或待答问题失效时返回 409。未配置网页模型时由本地课堂规则生成回复。

### 9.8 日志事件（白名单）

模型日志使用 `modelSource`、`modelRevision`、`modelCategory` 等已有白名单字段，记录候选测试、配置冲突和课堂回退。密钥、上游正文与问答内容仅用于请求和本机课堂流程。环境变量配置被忽略时记 `model_env_ignored`（`category` 为 `incomplete` / `invalid`）；环境变量接管时 `source=env`，配置接口返回 403 `FORBIDDEN`，不新增错误码。

## 10. AI 老师对话与会话身份

- 工作台只服务一个学生，界面上没有档案切换与“新建档案”。请求不再携带 `X-CMK-Student-Id`，课堂使用共享会话；这条会话在启动时绑定本机默认档案（显示名 `本机学生`），运行观察因此有归属可写。下文的档案接口保留给脚本与旧客户端。
- 启动检查新增 `tutorMemoryEnabled`：本机默认档案可用时为 `true`；学习库不可用时为 `false`，课堂照常、观察不落库。
- `POST /api/v1/tutor/chat` 接收任务、学生消息、带轮次 ID 的工作区上下文和可选的选中积木 ID。返回 `message`、`action`、`awaitingAnswer`、`supportLevel` 和有版本归属的 `controls`。服务端可能返回本地回复、`TUTOR_TURN_BUSY` 或 `TUTOR_TURN_CONFLICT`。重试需保留轮次 ID 和快照。
- 聊天回复只给建议，不改画布：返回的 `action` 与 `targetRef` 必须落在本轮 `actions` 清单内，越界时退化为讲解或闲聊。积木的增删改一律由孩子在编辑器里自己完成。
- `GET /api/v1/students` 读取档案，`POST /api/v1/students` 用昵称创建档案。 `GET /api/v1/students/{studentId}/progress` 返回该档案的学习观察。无效档案返回 `STUDENT_NOT_FOUND`，存储不可用返回 `LEARNING_STORE_UNAVAILABLE`。
- 带档案的请求使用 `X-CMK-Student-Id`，SSE URL 使用 `studentId`。旧请求可以省略此标识。学生档案和观察使用 `CMK_LEARNING_DB_PATH`，默认 `data/learning.sqlite3`。返回 `memorySaved=false` 表示本轮课堂可以继续，学习观察暂不可保存；界面不再展示这条提示，只写开发日志 `memory_save_failed`。
- **标签页归属（`X-CMK-Tab-Id` 头；事件流用 `?tab=` 查询参数，可选）**：只影响进程内状态，不影响档案。带上后每个标签页有自己的运行槽、教学状态与会话证据；同一标签页第二个运行仍返回 `RUN_IN_PROGRESS`，不同标签页可以各跑一个（整机上限 `MAX_CONCURRENT_RUNS = 2`，超出同样返回 `RUN_IN_PROGRESS`）。`GET /runs/{id}`、`/runs/{id}/events`、`/cancel`、`/step` 只对提交它的那个标签页可见，其他标签页拿到 `RUN_NOT_FOUND`。普通请求用请求头，事件流用查询参数，因为 `EventSource` 带不了自定义头（也不该用 cookie：cookie 全站共享，后开的标签页会把先开的覆盖掉）。id 只认 `tab-<32 位十六进制>`，格式不合法时按没带处理（退回共享会话）。

[首版开发和验收文档](archive/CodeMateKids_AI老师对话与学习记忆开发文档.md)

## 11. AI 老师语音对话（0.8.0，可选能力）

语音能力依赖 4 个 `CMK_SIS_*` 环境变量，未配置时两接口一律返回 503，启动检查 `tutorSpeechEnabled` 为 `false`。 [运行说明](run.md)

### 11.1 `GET /api/v1/startup/check`（扩展）

响应新增可选布尔 `tutorSpeechEnabled`（缺省 `false`），取值只看 SIS 可用性——语音能力与辅导面板形态无关。既有字段语义与缓存行为不变。同一次扩展还返回 `tutorModerationEnabled`，见[内容审核](#13-内容审核可选能力)。

### 11.2 `POST /api/v1/speech/recognize`

| 项 | 值 |
| --- | --- |
| 请求头 | `Content-Type: application/json`；`X-CMK-Student-Id` 可选（缺省临时会话） |
| 请求体 | `{ "audioBase64": string }`；整体请求体 ≤512 KiB（解析前拒绝） |
| 成功 | `{ "ok": true, "data": { "text": string } }`，`Cache-Control: no-store` |
| 停用 | 503 `SPEECH_UNAVAILABLE`「语音小助手还没准备好，可以先打字提问。」 |
| 超限 | 413 `SPEECH_PAYLOAD_TOO_LARGE` |
| 无效音频 | 422 `SPEECH_AUDIO_INVALID`（空串、非法 Base64、解码为空） |
| 上游失败 | 503 `SPEECH_UNAVAILABLE`「没听清这一句，可以再说一次或打字。」；零自动重试 |

转写文字由学生确认后经既有 `POST /tutor/chat` 发送，本接口不建立轮次、不持久化。

### 11.3 `POST /api/v1/speech/synthesize`

| 项 | 值 |
| --- | --- |
| 请求体 | `{ "turnId": string, "scope": { "courseId", "contentVersion", "taskId", "workspaceId" } }` |
| 成功（音频） | 200 `audio/mpeg` + `Cache-Control: no-store`，body 为 MP3 字节 |
| 成功（空文本） | 200 `application/json`，`{ "ok": true, "data": { "playable": false, "reasonCode": "SPEECH_TEXT_EMPTY" } }`（回复文本为空；不触达 SIS） |
| 成功（超长） | 200 `application/json`，`{ "ok": true, "data": { "playable": false, "reasonCode": "SPEECH_TEXT_TOO_LONG" } }`（回复文本 >500 字符；前端按 Content-Type 区分双形态） |
| 轮次未找到 | 404 `RUN_NOT_FOUND`（复用既有码；不存在、过期与跨学生同一口径，无细节泄露） |
| scope 缺项 | 422 `PROGRAM_SCHEMA_INVALID`；版本不符 409 `COURSE_VERSION_UNSUPPORTED` |
| 停用/上游失败 | 503 `SPEECH_UNAVAILABLE` |

播报一次播放一次合成，重播复用前端已取得的音频，零新请求。音频只存在于响应中，服务端不落盘。

### 11.4 错误码与日志

错误码表新增语音命名空间 3 键：`SPEECH_UNAVAILABLE`(503)、`SPEECH_PAYLOAD_TOO_LARGE`(413)、`SPEECH_AUDIO_INVALID`(422)；既有 32 键零变更，语音码不出现在课程/运行/作品/编辑器/模型配置/对话分支。日志白名单新增 `cloudTraceId`、`cloudErrorCode`（16+2）；`cloudErrorCode` 只记录 SIS 返回的错误码（如 `SIS.0411`），不含错误正文。语音事件 `speech_recognize`/`speech_synthesize` 只记录耗时、类别（`ok`/`timeout`/`connection`/`auth`/`throttled`/`request`/`upstream`）、云端追踪 ID 与错误码，不记录音频、转写原文、回复原文、turnId 与 AK/SK。启动时语音停用另记 `speech_disabled`，`category` 为停用原因（`incomplete_credentials`/`region_unsupported`/`client_init_failed`）。

## 12. 临时练习（生成题）

模型或本地生成器只产出「题面 + 声明路线 + 参考解」。判题条件不由模型给出：后端用真实 Worker 跑一遍参考解，从终态反推舞台条件，用回放生成动作期望，再派生错误程序反向验证这道题能区分对错。任一环节不通过，这道题就不进课堂，也不会出现在任何响应里。

### 12.1 `POST /api/v1/practices`

| 项 | 值 |
| --- | --- |
| 请求头 | `Content-Type: application/json`；`X-CMK-Student-Id` 可选（缺省用共享课堂会话） |
| 请求体 | `{ "taskId": string, "difficulty"?: 1..3 }`；`taskId` 可以是正式任务，也可以是已打开的相似题（取它的来源题） |
| 成功 | `{ practiceId, status: "ready", mode: "model"\|"local", elapsedMs, offer: { practiceId, title, summary, expiresAt, difficulty, family, sourceTaskId } }` |
| 停用或失败 | 503 `PRACTICE_UNAVAILABLE`「这道练习还没准备好，先接着原来的题试试。」 |

- 提案顺序：已启用网页模型时先请模型出题，再依次尝试本地生成器的两组参数。每条提案都要通过结构校验、参考解运行、意图一致性、参考解自检与变异体检验。
- 模型提案另有一道出站审核：题面、提示与反馈合成一段送审。命中（`review`/`block`）或审核不可达（`degraded`）时整题丢弃，换下一组候选（通常是本地生成器），响应 `mode=local`，并写 `practice_moderation` 日志（`category=blocked|unavailable`；不记题面原文）。审核未配置时按「这层没开」放行，与课堂出站策略一致。
- 查重按「学生 + 来源题」记一整条链：服务端记住这道来源题已经出过的每一道题，新题的舞台路线必须与链上每一道都不同；模型提案重复时退回本地生成器换参数。
- 出题不看孩子当前的积木。画布由前端在切换题目时存成新题的草稿，装载时恢复，因此出新题不会清空积木。
- 成功写开发日志 `practice_created`：`durationMs` 是端到端耗时（含查重、编译与候选重试），`verifyElapsedMs` 与 `verifyRuns` 单独记录验题耗时和真实 Worker 运行次数，`practiceAttempts` 记录第几次候选提案通过；三项只记数字，不含题目正文、参考解与派生错解。对外响应的 `elapsedMs` 仍是端到端耗时。
- 失败只写开发日志 `practice_rejected`，`category` 取最后一个失败步骤，`stderrSummary` 记录各步骤代码。

### 12.2 `GET /api/v1/practices/{practiceId}`

- 返回 `{ practiceId, sourceTaskId, expiresAt, task }`。`task` 与 `GET /course` 的任务同构，另带 `practice` 字段（来源题、难度、family）；只给服务端用的判题期望不出现在响应里。
- 题卡生成后 15 分钟内可打开，打开后 8 小时无操作过期；内存最多保留 32 条，超出淘汰最旧。浏览器会记住留着的那道题，刷新后按当前学生重新打开；只有「返回原题」或直接打开原题才丢弃。
- 跨学生打开返回 404 `RUN_NOT_FOUND`；过期或服务重启同样返回 404，前端引导回原题。

### 12.3 运行与判题的隔离

- 临时练习复用同一套程序校验、Worker 执行与判题路径，并且生成时默认打开路线判据：参考解的拐点在验题期已经与声明路线核对过，孩子运行的拐点也必须一致。它的 `courseRef.taskId` 就是 `practiceId`，`version` 仍是所属课包版本，因此运行、回放与语音朗读都按同一入口解析任务。
- 判题分两条独立结论：舞台 `x/y/heading/moves/blocked` 由参考解终态反推；动作种类、所在容器与循环轮数由回放比对。命中「路线对、结构错」时给出结构提示（进 `teachingNotes`），不判失败，也不误报成路线错误。正方形与长方形（`square_turn` / `rectangle_turn`）不反推 `heading` 条件：路线判据已经固定方向，画完再原地转两下不算错；这两类题的写法改由命名判据判，容器比对不再参与。
- 临时练习不计入课堂总结、学习档案与本机观察，也不写入运行尝试记录。
- 练习工作区不提供作品保存：保存入口提示「做完点返回原题」，避免产生指向不存在任务的 `courseRef`。

### 12.4 界面上的相似题

- 「出一道相似题」只在当前题最近一次运行成功后才可点；「做完了吗」由入口按钮把关，出题接口本身只负责查重。
- 出题只做两件事：确认这道题做完了，确认新题与这一串里的每一道都不同。出题不读、也不修改孩子当前的积木。
- 画布不受出题影响：切换题目时把当前积木存成新题的草稿，装载时恢复。孩子在原来的积木上改动，就能达到新目标。
- 在相似题上继续出题时，服务端按来源题记住整条链，新题不会与链上任一道重复。
- 新题顶替来源题的标签位，标签数量始终等于正式任务数量。相似题会一直占用该位置，切到别的题不会丢弃，可以点标签回去接着做。
- 只有两种操作会结束相似题：聊天底部的「返回原题」，或直接打开那道正式题。两者都会丢弃练习题并恢复标签位。

## 13. 内容审核（可选能力）

华为云 Moderation 的文本审核是**第二道闸**，不是教学红线。教学红线（羞辱、能力诊断、直接给答案）由 `backend/tutor/guard.py` 与课堂规则负责，却抓不到谐音脏话与广告链接；云端审核补这一半，又抓不到教学红线。两层独立，任一层不可用都能降级。

依赖 `CMK_MODERATION_*` 环境变量，未配置时审核整体停用，**不改动任何既有行为**。 [运行说明](run.md#内容审核)

### 13.1 `GET /api/v1/startup/check`（扩展）

响应新增可选布尔 `tutorModerationEnabled`（缺省 `false`），取值只看 Moderation 客户端是否可用——只反映本地配置与初始化状态，启动时无需访问华为云。既有字段语义与缓存行为不变。

### 13.2 三个调用点与相反的降级方向

| 方向 | 位置 | 命中 `review`/`block` | 审核不可达（`degraded`） |
| --- | --- | --- | --- |
| 入站（孩子输入） | `POST /tutor/chat` 入口，紧接本地输入过滤之后 | 按空消息处理，走既有中性澄清回复；不写学习证据 | **放行**：本地规则已过滤、原文不落库，拦住会破坏离线可用 |
| 出站（模型回复） | 模型回复校验之后，仅 `mode=model` 时 | 换成安全转回文案，转回当前任务 | **换成预置回复**：不采用未审内容 |
| 出题文本（模型生成的相似题） | `POST /practices` 接受模型提案前 | 整题丢弃，换本地生成器；不发布命中题 | **整题丢弃**：不采用未审内容，本地生成器兜底 |

- 未配置凭据返回 `suggestion="unavailable"`，与「配了但这次失败」（`degraded`）分开：前者调用方无动作，后者才收紧。两者混为一谈会让「没配审核」变成「回复被替换」。
- `review` 对儿童产品按拦截处理，不放到界面。
- 课包生成的本机回复不送审，只有模型来源的文本付审核费用。
- 出题文本按「整题审、整题弃」处理：命中或不可达都换本地生成器，不发布未过审的题；未配置审核时与没有这一层一致。日志 `practice_moderation` 只记 `category` 与 `appVersion`，不含题面、提示与反馈原文。

### 13.3 不新增错误码

审核命中**不是错误**：接口仍返回 200 与正常回复结构，只把文案换成安全转回，并写一条 `tutor_safety` 日志。既有错误码表零变更。前端在「回复详情」按 `fallbackReason` 区分 `moderation_blocked`（命中）与 `moderation_unavailable`（不可达），两者都伴随 `mode=mock`。

### 13.4 日志与脱敏

`tutor_safety` 只记 `safetyDirection`、`safetySuggestion`、`safetyLabels`、`safetyDegraded`、`category`（上游失败类别）、`wordLibVersion` 与 `appVersion`；白名单相应新增 5 个字段。**命中片段与待检原文一律不记录**：SDK 返回的 `details[].segments` 就是命中原文，在服务层丢弃，不出模块。启动时审核停用另记 `moderation_disabled`，`category` 为停用原因。

### 13.5 自定义词库

`CMK_MODERATION_GLOSSARY` 绑黑名单词库，放课堂红线词（如「你太笨」「已掌握」）；`CMK_MODERATION_WHITE_GLOSSARY` 绑白名单词库，放过课程术语（如「海龟」「路口」），避免通用审核把「撞上石头」「转弯」误判。词库配在控制台、不在仓库，因此 `CMK_MODERATION_WORDLIB_VERSION` 会写进每条审核日志，保证「这一轮用的是哪套规则」可回溯。
