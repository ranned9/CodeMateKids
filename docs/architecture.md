# Windows Demo 实现架构

本页描述当前代码的入口、模块职责和关键状态。产品范围见 [项目计划](archive/项目计划.md)，历史设计和验收入口见 [README](../README.md#文档导航)。

## 运行拓扑

```mermaid
flowchart LR
  Browser["浏览器 · 原生 JS + Canvas"] <-->|同源静态文件、HTTP API、SSE| App["FastAPI · backend.app"]
  App --> Service["课程、作品、运行服务"]
  App --> Tutor["辅导策略与回复适配"]
  Service --> Content["本地课程包和积木定义"]
  Service --> Session["进程内学习会话"]
  Tutor --> Session
  Service --> Supervisor["Python Worker 监督器"]
  Supervisor <-->|标准流 JSONL| Worker["Python 3.12 子进程"]
```

默认启动命令将服务绑定到回环地址 `127.0.0.1:8000`。浏览器从同一服务获取静态资源，并通过 `/api/v1` 提交结构化积木程序。主进程负责课程门禁、运行会话和 SSE。Worker 负责生成 Python、应用 AST 白名单、受限执行并回传事件。

**会话分两层**：档案（`X-CMK-Student-Id`，默认是本机唯一档案）决定 SQLite 学习观察写谁；标签页（`X-CMK-Tab-Id` 头，事件流用 `?tab=`；前端在 `js/util/tabId.js` 生成）决定运行槽、教学状态与会话证据归谁。没有标签页时退化为原来的共享会话。因此同一个人开两个标签页不会互相顶掉提示层级与回放，而跨题记忆仍然只有一份。

## 代码地图

| 模块 | 职责 |
|---|---|
| [frontend/js/main.js](../frontend/js/main.js) 与 [state.js](../frontend/js/state.js) | 装配视图并绑定页面入口，维护当前任务、程序状态、编辑修订号与课程版本 |
| [frontend/js/workflows/](../frontend/js/workflows/) | 作品保存与打开、课程刷新。工作区替换共用 `prepareWorkspaceChange()` |
| [frontend/js/views/](../frontend/js/views/) | 展示课程、积木箱、画布、结果与辅导，`artifact.js` 统一应用作品和任务的编辑区状态，`runner.js` 管理运行、停止、SSE 与断线恢复 |
| [frontend/js/views/codePreview.js](../frontend/js/views/codePreview.js) | 只读 Python 代码窗的唯一生成器：与后端编译器逐字一致，由 `scripts/gen_preview_fixture.py` 生成快照、Node 与 pytest 两侧守护 |
| [frontend/js/editor/](../frontend/js/editor/) 与 [core/](../frontend/js/core/) | 编辑器负责程序树、连接、几何、拖放和撤销，`core/` 提供运行门禁、会话和异步响应归属规则 |
| [frontend/js/core/lastRun.js](../frontend/js/core/lastRun.js) | 最近一次真实运行的标签页快照（`sessionStorage`）：刷新后恢复结果卡、舞台与回放，不写学习档案 |
| [frontend/js/ux/](../frontend/js/ux/) | `workbenchPanels.js` 连接面板、断点和焦点；同目录模块从现有状态派生主操作、运行结果、舞台和总结 |
| [backend/app.py](../backend/app.py) 与 [api/](../backend/api/) | 应用工厂、静态文件托管、路由、入参模型与错误包封 |
| [backend/service/](../backend/service/) | 课程加载与缓存、启动检查、作品保存与迁移入口、运行编排、对话回合编排与课堂总结 |
| [backend/service/practice_agent.py](../backend/service/practice_agent.py)、[practice_verify.py](../backend/service/practice_verify.py) 与 [domain/practice.py](../backend/domain/practice.py) | 临时练习：模型或本地生成器提案、编译成任务结构、用真实 Worker 跑参考解反推判题并派生变异体验题 |
| [backend/service/task_resolver.py](../backend/service/task_resolver.py) 与 [session/practice_store.py](../backend/session/practice_store.py) | 正式题与临时练习的统一解析入口；练习的归属、有效期与容量 |
| [backend/domain/](../backend/domain/) 与 [runner/](../backend/runner/) | 领域层维护积木定义、程序校验和迁移，运行层负责代码生成、执行策略、资源限制和进程通信 |
| [backend/tutor/](../backend/tutor/)、[session/](../backend/session/) 与 [infra/](../backend/infra/) | 辅导策略、当前会话证据、本机学生档案与学习观察、环境配置与脱敏日志 |
| [backend/service/moderation.py](../backend/service/moderation.py) | 华为云内容审核封装：可用性三态、单次调用超时降级。命中片段在服务层丢弃，不出模块 |
| [content/demo-loop/](../content/demo-loop/) 与 [schemas/](../schemas/) | 默认课包包含走四步、画正方形、路口转弯与绕过石头四道任务。Schema 定义课包、作品和协议 |
| [harmony/](../harmony/) | 独立的 ArkTS / ArkUI 示例工程，Windows Demo 的启动与执行链路无需鸿蒙工具链 |

## 关键流程

1. **编辑与运行。** 画布可以包含多组积木，每组有自己的坐标和程序树。`workspace.js` 处理拖动、拆组和跨组连接。后端检查任务和程序结构，再按作品中各组的顺序把以「当开始」开头的脚本编译给 Worker。循环体仍按 `body` 和各链的 `next` 顺序处理。运行进入终态后，页面可继续拖放。
2. **停止与断线。** 浏览器使用取消凭据请求停止，并通过 SSE 或运行摘要确认终态。连接断开且确认运行结束后可再次提交。仍无法确认时，用户可以重试停止。旧运行事件由任务、页面版本和请求标识共同约束。
3. **保存与打开。** 保存请求提交独立的程序快照。自由摆放后使用作品格式 v2，以 `stacks` 保存各组坐标和树。单链作品 v1 继续可读写，v0 在打开时迁移至 v1。响应根据页面上下文、保存顺序和编辑修订号更新未保存状态。打开作品时，后端校验课程版本和结构，再由 `artifact.js` 统一替换编辑区。作品通过浏览器下载，学习会话保存在后端进程内。
4. **工作区切换。** 任务切换、打开作品、刷新课程和重置，都先确认当前修改，再确认旧运行结束。等待期间如程序又被编辑或操作失效，保留当前工作区。打开作品时以最近选中的文件为准。 [切换条件](../frontend/js/workflows/workspace-change.js)
5. **教学反馈。** 运行受理固定工作区、程序摘要和已展示提示。编排层在发出 SSE 终态前生成教学观察，依次比较舞台终态、静态程序结构与执行时机，再由辅导规则确定提示：舞台终态与执行**位置**决定「做到没有」（`success`），程序写法（结构条件、命名判据、动作放没放进要求的容器）只记成**教学目标**（`teachingNotes`），不挡完成。结构条件可用可选 `pattern` 直接指定错因，执行条件的失败原因按「写法 / 时机」两个维度分流。局部回放只消费已与舞台终态核对的动作，回放上限按目标步数放宽，长题也能看全。对话回合另有两道内容审核：孩子的输入过一道，只放行或按空消息处理；模型回复再过一道，只拦模型来源。两道方向相反——入站审不了就放行，出站审不了就换预置回复——因为输入是自己打的且不落库，输出是模型生成且不可信。 [教学设计](archive/CodeMateKids_AI教学增强开发文档.md) · [内容审核](api-contract.md#13-内容审核可选能力)
6. **相似题。** 当前题最近一次运行成功后，「出一道相似题」才可点。出题只做两件事：确认这道题做完了，确认新题与这一串题里的每一道都不同（服务端按「学生 + 来源题」记住整条链）。出题不读、也不修改孩子当前的积木；画布由前端在切题时存成新题的草稿，装载时恢复。出题层先请模型提案（题面、声明路线、参考解），模型不可用时用本地生成器；每条提案都要编译成任务结构、用真实 Worker 跑参考解、核对参考解走出的拐点与声明路线一致，并派生错误程序确认这道题能把错误判出来。通过后才进入内存题库，题卡 15 分钟内可打开。新题顶替来源题的标签位（不新增标签），切换课题时继续保留，刷新页面会自动接回（前端记住练习 id，服务端按当前学生重开），只有「返回原题」或直接打开原题才丢弃；打开后是一道独立工作区：运行、回放、朗读都经统一任务解析入口，判题结果不进课堂总结与学习档案，返回原题复用既有切题与草稿恢复。 [接口契约](api-contract.md#12-临时练习生成题)
7. **代码窗对照。** 只读代码窗由前端 `codePreview.js` 同步生成，规则与 `runner/compiler.py` 一致：`event.start` 输出 `pass  # 当开始`；`repeat_until` 在条件自带「不」时折回肯定式；整数浮点去掉 `.0`。`tests/fixtures/preview_parity.json` 由真实编译器生成 19 例（覆盖 17 种可运行积木），`tests/js_preview_parity_check.mjs` 逐字比对，`tests/test_preview_parity.py` 保证快照不过期。
8. **刷新接回本次运行。** 每次真实运行结束，`runner.js` 把结果写入当前标签页的 `sessionStorage`（`cmk.lastRun.v1`）。刷新启动时 `restoreLastRun()` 校验题、内容版本与积木指纹，三项都对上才恢复结果卡、舞台、运行归属与 `workspaceId`，结果卡和海龟老师都能回放（服务重启后只剩结果卡的本地回放）；停止/崩溃不写，重新运行覆盖。快照只用于显示，不写 SQLite，判题仍以服务端这次会话为准。

## 状态归属

| 状态 | 由谁维护 | 读写规则 |
| --- | --- | --- |
| 工作区与程序修订号 | `main.js`、`views/artifact.js` | 用 `pageVersion` 区分任务或作品，用 `programRevision` 识别当前代码与请求快照的差别 |
| 运行状态与取消凭据 | `views/runner.js`、`core/runSession.js` | 凭据留在运行控制器内。停止、断线与切换共享终态确认，同一运行的并发确认复用请求 |
| 前端积木定义与校验 | `state.blocksByKind`、`editor/model.js` | 校验函数显式接收定义，运行门禁和画布以同一份定义判断可运行性 |
| 服务端学习证据 | `backend/session/store.py`、`backend/session/teaching_store.py`、`backend/session/learning_store.py` | 教学快照按课程版本、任务和工作区归属。运行观察写进本机默认档案（`本机学生`）的 SQLite；进程内教学会话随服务关闭清空 |
| 最近一次运行快照 | `views/runner.js`、`core/lastRun.js` | 只写当前标签页的 `sessionStorage`；题、内容版本、积木指纹都对上才恢复；停止/崩溃不写，关标签页失效 |

## 如何扩展

- **新增积木或参数。** 先在[积木清单](../schemas/blocks.v1.json)定义端口、默认值与数值范围。涉及新运行语义时同步[后端校验](../backend/domain/program.py)、[Python 生成](../backend/runner/compiler.py)、[编辑器预览](../frontend/js/views/canvas.js)和[只读代码窗](../frontend/js/views/codePreview.js)，补充回归与对照案例。参数接受数字积木时，前端的连接判断、直接输入和嵌入后编辑遵循同一字段约束。
- **改编译输出。** 改 `runner/compiler.py` 的生成文本后，先跑 `python scripts/gen_preview_fixture.py` 更新 `tests/fixtures/preview_parity.json`，再跑 `node tests/js_preview_parity_check.mjs`；代码窗侧同步改 `views/codePreview.js`。新增可运行积木时，Node 与 pytest 都会因缺少对照案例而失败。
- **新增判断积木或舞台元素。** 判断积木在积木表里用 `outputType: "boolean"`；「如果」只留一个 `acceptsBooleanBlock` 的判断槽，前端按判断槽渲染、放置和校验。新谓词加在 [`Stage`](../backend/runner/runtime_api.py) 上，同时加进[策略白名单](../backend/runner/policy.py)，否则运行会被二次校验拦下。舞台元素改 [`valid_stage_goal`](../backend/domain/program.py)，并同步课程 Schema、Worker 帧里的 `stage.elements`、[舞台绘制](../frontend/js/views/stagePath.js)和内容校验（起点占用、压路线、同格冲突）。
- **新增课包。** 复制 `course.json`、`blocks.used.json`，填写唯一的 `courseId` 和各任务的 `taskId`。每个起始程序的 `courseRef` 与所属课包和任务对应。指定 `CMK_COURSE_DIR` 后重启服务，工作台从 `GET /api/v1/course` 读取活动课包。修改已发布课包内容时递增 `contentVersion`。[默认课包](../content/demo-loop/) · [课包 Schema](../schemas/course.v1.json)
- **声明任务顺序。** 一个 `main` 任务作为入口。数组顺序用于任务列表，`nextTaskId` 用于运行结果与总结的后续练习，末题可填 `null`。变式的 `variantOf` 指向主任务。可用 `transferTaskId` 指定总结重点观察的变式，旧包的主任务 `variantTaskId` 和正方形迁移题仍可识别。
- **声明判题和反馈。** `successCriteria` 校验舞台状态（`x`/`y`/`heading`/`moves`/`blocked`；正方形与长方形不取 `heading`，方向交给路线判据），`programCriteria` 是命名判据（`square_single_repeat` 正方形：有循环、次数大于 1、循环体里前进和转弯都在；`rectangle_two_sides` 长方形：两条边次数不同），`structureCriteria` 静态校验"某类动作必须放在某个容器里"（如前进必须在重复积木里，`only` 要求全树只有一块该动作），`executionCriteria` 可核对某次转弯发生在哪个舞台元素处、分支归属与次数。判题分两档：舞台终态与执行位置决定任务是否完成，结构条件、命名判据与"动作放没放进要求的容器"只记教学目标（`teachingNotes`），不挡完成。声明 `teaching.pathCriteria` 的任务例外：`stageGoal.route` 从展示升级为判据，回放的拐点序列必须与路线逐点一致（正方形靠它区分顺/逆时针和边长）。执行条件没满足时，后端按「写法 / 时机」两个维度给出原因，分别映射到不同错因。路口题的 `only` 要求整轮只有一次转弯。用 `goalLabel` 和 `feedback` 配置展示与结果文案。所有任务共用二维舞台，`teaching.stageGoal` 给舞台配场景（`beach` 沙滩带步数刻度、`grid` 方格纸或 `road` 小路）和从原点出发的横平竖直目标路线，并且可以带舞台元素：`obstacle` 挡住前进（撞上就结束这次运行，海龟停在石头前面），`marker` 是可被判断的标签（`路口`/`岔路`/`终点`/`起点`，名字随便起、判定按 `id`）。路线默认只用于展示和偏离提示；声明 `teaching.pathCriteria: true` 的任务例外，此时路线就是判据（回放拐点必须逐点一致，正方形用它固定方向和边长）。舞台上的路口牌子由元素驱动，不从路线拐点推。旧字段 `stageView` 已停用，读到时忽略。`useHintLadder` 启用课包自带的分层辅导。新增运行语义或判题种类时同步扩展实现与 Schema。[路口题配置](../content/demo-loop/course.json) · [接口契约](api-contract.md#6-课程与内容)
- **调整课堂布局。** 面板和焦点从 `workbenchPanels.js` 接入。断点须同时核对 `ux/layoutMode.js` 与 CSS。Canvas 绘制和有效落点分别由 `editor/render.js` 与 `editor/targets.js` 负责，避免在页面入口复制这些规则。
- **修改运行或工作区切换。** 先补能复现的顺序测试，覆盖提交晚到、终态未确认和保存后再次编辑。浏览器层复验任务、运行和保存打开。 [测试与验收](run.md#测试与验收)
- **扩展出题能力。** 题目规格与判题期望在 [domain/practice.py](../backend/domain/practice.py)，提案提示词、本地生成器与题型在 [service/practice_agent.py](../backend/service/practice_agent.py)，验题步骤在 [service/practice_verify.py](../backend/service/practice_verify.py)。新增题型时同步改本地生成器与提示词里的积木词表，并为新题型补一组「必须被判不过」的变异体回归。不要绕过验题直接把模型给的题发给学生：判题条件只能从参考解的真实运行结果反推。

## 数据与验证

- `appVersion` 是应用标识，`courseRef.version` 用于作品匹配课程，`contentVersion` 用于内容刷新。`schemaVersion`、作品格式版本及运行协议版本分别约束对应接口。 [运行与接口说明](api-contract.md)
- [能力矩阵](matrix.md) 由 `scripts/gen_matrix_doc.py` 从[数据源](../schemas/feature_matrix.v1.json)生成，改条目后重新运行脚本即可；`tests/test_matrix_doc.py` 会在两者不一致时报错，不要手工编辑该页。
- 只读代码窗的对照快照 `tests/fixtures/preview_parity.json` 由真实编译器生成，19 例覆盖 17 种可运行积木；`tests/js_preview_parity_check.mjs` 逐字比对，`tests/test_preview_parity.py` 保证快照不过期。
- 最近一次运行的展示快照只存在当前标签页的 `sessionStorage`（`cmk.lastRun.v1`），不写 SQLite；刷新恢复要求题、内容版本与积木指纹一致，停止/崩溃不写，关标签页即失效。
- Windows Demo 采用单人单浏览器的进程内会话，默认使用本地模拟回复。系统级隔离、真实模型和鸿蒙构建的验证范围见 [已知限制](known_limitations.md)。
- Python 回归覆盖路由、程序契约和实际 Worker，Node 回归覆盖编辑器、运行控制与作品和课程流程。操作入口和检查记录见 [运行说明](run.md)、[验收记录](acceptance.md) 和 [浏览器检查表](manual-checklist.md)。
