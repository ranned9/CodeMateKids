# 验收记录（Windows Demo）

> 这是一份**按版本追加的历史验收日志**：每一节对应当时的内容版本、当时的通过项与当时的结论，不随代码更新回改。
> 「预测」环节已在 1.4.3 移除，辅导输出协议已在 1.5.0 收敛；文中 1.4.3 之前的「预测前置」「预测对照」「重复预测门禁」等记载只代表当时的实现。
> 需要当前结论时，请按[运行与排错](run.md)里的命令重新执行，并把结果记到新的一节；**当前基线数字统一记在 [运行与排错 · 当前基线](run.md#当前基线)**，本日志中的通过项与脚本数只代表当时。
>
> 起始版本：CodeMateKids 0.1.0；记录开始于 2026-11-14
> 环境：Windows 11 Home China，Python 3.12.9，Node 24.21.0（仅用于前端内核断言）
> 原则：只记录实际执行结果；未执行项明确标注“未验证”，不并入通过计数。
> 命名说明：下文节标题里的「（0.1.x）」是当轮内容迭代序号，不是应用版本号；`APP_VERSION` 从首版起一直是 `0.1.0`，内容版本见 `contentVersion`（当前 1.9.0）。

## 1. 结论摘要（0.1.0）

- **Windows Demo 功能闭环**：后端 116 项自动化测试全部通过；前端编辑内核（模型、端口、布局、撤销）Node 断言通过；真实 uvicorn 单端口静态与 API 冒烟通过。
- **教学闭环**：受限运行、分层辅导、变式任务、学习总结均有自动化覆盖；浏览器端手工走查尚未执行（见未验证项）。
- **能力声明**：仅循环主题积木子集可用；矩阵 19 条中 `implemented` 3、`limited` 1、`not_started` 13、`rejected_by_policy` 2、`tested` 0。未宣称完整支持 Python 3.12。
- **鸿蒙支线**：ArkTS/ArkUI 示例源码已交付；本机无 DevEco Studio/HarmonyOS SDK，未完成构建，结论与 Windows Demo **分列**。

## 2. 验证命令与结果

| 验证项 | 命令 | 结果 |
|---|---|---|
| 后端自动化 | `python -m pytest tests -q` | `116 passed`（约 14–17 秒） |
| 前端编辑内核 | `node tests/js_editor_check.mjs` | `JS-EDITOR-CHECK PASSED` |
| 前端模块语法 | `node --check` 遍历 `frontend/js` | 全部通过 |
| 真实服务器冒烟 | uvicorn `backend.app:app`（127.0.0.1:8011） | 首页、CSS、JS、startup/schema/course 接口均 200 |
| 启动状态 | `GET /api/v1/startup/check` | `ready`，Python 3.12.9，来源 `worker_probe`，模式 `mock` |

## 3. 实测数据

| 指标 | 实测值 | 结论 |
|---|---|---|
| 启动检查 API 耗时 | 378–455ms（API 层，含 worker 实测） | 满足 ≤10s 的 API 部分 |
| 单次简单运行端到端 | 236ms（正常启动）/ 1126ms（本机进程启动抖动） | 正常环境下在预算内 |
| 3000ms 超时用例端到端 | 3482ms | 满足 ≤3500ms |
| 输出截断 | 64B 注入用例截断正确；生产上限 16384B | 通过 |
| 递归超限 | 映射 `RUN_RESOURCE_LIMIT` | 通过 |
| 取消后立即再运行 | 状态 `cancelled`，下次运行 `completed` | 通过 |
| 崩溃后恢复 | 状态 `crashed`，恢复后运行 `completed` | 通过 |
| 项目保存 / 载入（Demo 文件） | 8ms / 4ms | 远低于 2s |
| 布局计算 | 2000 次 2.76ms（平均 0.0014ms/次） | 内核预算充足 |
| 内存限制模式 | `job_object` 生效 | 通过（降级路径未触发） |
| 日志字段 | 仅白名单字段，传入 `childInput`/`sourceCode` 被丢弃 | 通过 |

> 说明：本机 Python 解释器冷启动在 0.24–1.13 秒间抖动（裸 `python -c` 同样抖动），运行器已把启动与终止开销纳入 500ms 余量。

## 4. spec 4.x DFX 逐条结论

| 条款 | 结论 | 证据/说明 |
|---|---|---|
| 4.1.1 启动 ≤10s | 部分验证 | API 就绪 378–455ms；浏览器可交互时刻未自动采样，见手工清单 #1 |
| 4.1.2 编辑/撤销/重做 ≤100ms | 部分验证 | 内核布局 0.0014ms/次；浏览器 P95 待手工测量 |
| 4.1.3 运行 ≤3000ms | 通过 | 超时端到端 3482ms ≤3500ms |
| 4.1.4 资源上限 | 通过 | 输出截断、递归上限、Job Object 内存上限均有自动化或实测 |
| 4.1.5 运行反馈 ≤时限+500ms | 通过 | 3482ms |
| 4.1.6 辅导 ≤8s，首条 ≤3s | 部分验证 | `mock` 即时返回；`model` 分支未验证 |
| 4.1.7 项目载入 ≤2s | 通过（Demo 文件） | 4ms；2MB 边界未实测，超限拒绝逻辑已测 |
| 4.1.8 常驻内存 ≤800MB | 未验证 | 未采样浏览器与后端峰值 |
| 4.2.1 离线可用 | 部分验证 | 全部依赖本地，`mock` 无外网调用；未物理断网演练 |
| 4.2.2 故障恢复 | 通过 | 崩溃、取消、超时后均可再次运行 |
| 4.2.3 证据一致性 | 通过 | 两次运行证据 requestId 不串用 |
| 4.2.4 60 分钟连续 | 未验证 | 未执行 10 次 × 60 分钟观察 |
| 4.2.5 数据可恢复 | 通过 | 保存→加载→再保存结构一致；未知块保留 |
| 4.3.1 结构化输入 | 通过 | 无源码文本字段；含 `sourceCode` 的请求/文件被 422 拒绝 |
| 4.3.2 拒绝类/导入 | 通过 | `ClassDef`/`Import`/`ImportFrom` 返回 `PYTHON_FEATURE_BLOCKED` 并带 blockId |
| 4.3.3 进程约束 | 通过 | 最小环境变量、独立临时目录、整树终止；密钥不进入 worker |
| 4.3.4 数据最小化 | 通过 | 无真实身份字段；日志不记录输入全文 |
| 4.3.5 密钥管理 | 通过 | 只从环境变量读取；缺失强制 mock；日志/响应不回显 |
| 4.3.6 不可信项目文件 | 通过 | 2MB/深度/节点/课程引用校验；不接受客户端路径 |
| 4.3.7 儿童可见文本 | 通过 | 全部错误码文案扫描，无堆栈/路径/主机名 |
| 4.3.8 审计 | 通过 | 启动、运行、策略拒绝、超时、崩溃、兜底均有日志写入点 |
| 4.4.1 错误分类 | 通过 | 12 类必需类别互不相同，另有独立扩展类别 |
| 4.4.2–4.4.3 日志规范/脱敏 | 通过 | 白名单投影测试 |
| 4.4.4 能力透明 | 通过 | `/matrix` 返回未完成/受限/拒绝计数 |
| 4.4.5 版本可追溯 | 通过 | 启动页展示客户端/课程/schema/解释器四版本 |
| 4.5.1 仅 3.12 | 通过 | 精确比较 `(3, 12)`；无兼容分支 |
| 4.5.2 平台范围 | 通过 | 非 Windows 判定 `fatal`（测试注入验证） |
| 4.5.3 格式版本 | 通过 | 项目/运行/辅导/课程独立版本 |
| 4.5.4 旧作品保护 | 通过 | v0 迁移保留结构；未知块保留 |
| 4.5.5 内容协同 | 通过 | 引用未登记/不可运行积木时任务 blocked |
| 4.5.6 工具链解耦 | 通过 | 后端无鸿蒙/云 SDK 依赖；`harmony/` 不参与启动 |

## 5. spec 5.x 能力逐条结论

| 能力 | 结论 | 说明 |
|---|---|---|
| 5.1 课程引导与预测 | 通过（后端）/部分（浏览器） | 单主题、预测前置、对照、无代做入口均有接口与测试；界面手工走查待做 |
| 5.2 积木编辑工作区 | 通过（内核）/部分（浏览器） | 端口矩阵 30 格、非法回滚、事务撤销、键盘添加/删除/运行均有测试；拖放 P95 待手工 |
| 5.3 模型校验与目标转换 | 通过 | 格式/类型/规模/版本/优先级/双层策略均测试 |
| 5.4 受限运行与反馈 | 通过（后端） | 超时、截断、取消、崩溃、复现性、事件高亮来源 |
| 5.5 AI 分层辅导 | 通过（mock） | 九动作枚举、同错换表征、选择优先、四重校验、兜底 |
| 5.6 变式与总结 | 通过 | 变式先预测、独立完成度、无分数总结、空态完整 |
| 5.7 保存与恢复 | 通过 | 往返一致、迁移、未知块、禁止字段、超限拒绝 |
| 5.8 能力覆盖声明 | 通过 | 矩阵状态诚实，`tested` 为 0，计数公开 |
| 5.9 启动校验与模式标识 | 通过 | 五项门禁、fatal/degraded、worker 实测版本、凭据降级 |
| 5.10 鸿蒙示例 | 部分（源码交付，构建未验证） | 见第 7 节分列结论 |

## 6. spec 6.x 数据约束结论

课程、任务、积木定义、程序模型、运行请求/结果/事件、辅导请求/响应、学习证据、矩阵条目均有必填校验或测试覆盖；10 个领域对象的约束由 schema 文件、Pydantic `extra="forbid"`、`validate_program` 与 `SessionStore.add_evidence` 落实。事实与解释分字段、证据有效期与会话区间、`correctionOf` 保留原记录均已实现。

## 7. 鸿蒙支线结论（与 Windows Demo 分列，不合并计数）

- 已交付：`harmony/` ArkTS/ArkUI 基础示例（变量与类型、表达式、条件、循环、函数、数组/对象、简单页面交互）。
- 未完成：DevEco Studio + HarmonyOS SDK 构建与运行验证；本机无 SDK，未取得构建日志。
- 阻断原因：环境缺失，不是代码缺陷；所需版本建议 HarmonyOS SDK 5.0+ 与 DevEco Studio 5.0+。
- 不影响 Windows Demo：`harmony/` 不在启动链路，后端无相关 import。

## 8. 未验证项与跟进

| 未验证项 | 跟进措施 | 负责人 |
|---|---|---|
| 浏览器首屏可交互时延、编辑 P95、内存峰值 | 按 `docs/manual-checklist.md` 在演示机记录 | 客户端工程 |
| 物理断网全流程 | 演示前断网彩排一次 | 测试 |
| 60 分钟连续 10 次主流程 | 演示前稳定性观察 | 测试 |
| 真实模型模式 | 账号/网络就绪后按固定回归集验证 | AI 工程 |
| 鸿蒙构建/模拟器运行 | 安装 DevEco 与 SDK 后构建记录 | 鸿蒙工程 |
| 2MB 边界文件载入耗时 | 生成边界文件实测 | 客户端工程 |
| 演示彩排 ≥2 遍与验收人签字 | 第 7 天彩排 | 项目负责人 |

## 9. 交付物核对（开发文档 13.3）

- [x] Windows Demo 启动步骤与 Python 3.12 检查说明（`docs/run.md`）
- [x] 自研编辑器说明、积木 schema、项目格式与迁移（`schemas/`、`docs/run.md`）
- [x] Python 3.12 能力矩阵逐项状态（`docs/matrix.md`、`/api/v1/matrix`）
- [x] 主课程配置、主任务/变式、提示阶梯与成功标准（`content/demo-loop/course.json`）
- [x] 辅导输出校验、模拟模式说明、固定回归用例（`backend/tutor/guard.py`、`docs/run.md`、`tests/test_classroom_chat.py`）
- [x] 测试报告与已知问题（本文件、`docs/known_limitations.md`）
- [x] 鸿蒙示例工程与阻断记录（`harmony/README.md`）
- [x] 安全边界与数据说明（`docs/known_limitations.md`）

## 10. 本次复核（2026-11-14 缺陷修复后）

> 本节与第 2 节的历史“116 passed”**分列**，不合并计数。历史结论来自修复前环境；本次结论在本机当前解释器执行。

### 10.1 执行环境与结果

| 项目 | 本次结果 |
|---|---|
| 环境 | Windows 11，Python 3.12.9，Node 24.21.0 |
| 后端测试 | `python -m pytest tests -q` → **180 passed** |
| 前端内核断言 | `js_editor_check`、`js_run_session_check`、`js_view_context_check`、`js_artifact_state_check`、`js_dom_text_check` → 全部 PASSED |
| JS 语法 | `node --check` 遍历 `frontend/js` → 全部通过 |
| 环境预检 | `python scripts/check_env.py` → 退出码 0，输出依赖版本 |
| 启动检查 | API 251ms，`elapsedMs=229`，`cached=false`，`contentVersion=1.0.0`，`runCapability.canRun=true` |
| 运行超时 | 3000ms 墙钟用例端到端 **3480ms**（≤3500ms） |
| 简单运行 | `completed`，12 个事件，内存限制模式 `job_object` |

历史结论：修复前曾记录“116 passed”（见第 2 节）；本次为新增用例与修复后的 180 passed。两者环境相同但版本不同，禁止混用。

### 10.2 P1 修复结论

| 项 | 结论 | 证据 |
|---|---|---|
| P1-1 终态收敛与槽释放 | 通过（自动化） | `tests/test_run_recovery.py`：六类注入均只产生一个 `result`，`GET /runs/{id}` 最终 finished，随后可再运行；线程启动失败回滚 |
| P1-2 握手可打断 | 通过（自动化） | `tests/test_supervisor_handshake.py`：零输出/半行/提前退出 ≤2.8s 收敛，无 reader 线程残留；正常路径首事件 seq=1 |
| P1-3 提交重入保护 | 通过（纯逻辑） | `tests/js_run_session_check.mjs`：连续三次 `tryBegin()` 仅一次成功，凭据不可改写；浏览器手工 RG-03 未执行 |
| P1-4 载入统一状态 | 通过（纯逻辑） | `tests/js_artifact_state_check.mjs`：派生状态复位、只读分支、快照副本；浏览器手工 RG-04 未执行 |
| P1-5 门禁单一真源 | 通过（自动化） | `tests/test_run_gate.py`：worker 不可用 503 且无残留；受限任务 409、另一任务放行；`runCapability` 与门禁一致 |
| P1-6 离开运行上下文 | 部分（代码+纯逻辑） | 后端 `GET /runs/{id}` 有测试；前端页面版本/归属断言通过；浏览器四时点手工 RG-06 未执行 |

### 10.3 P2 修复结论

| 项 | 结论 | 证据 |
|---|---|---|
| P2-1 检查耗时语义 | 通过 | `tests/test_startup_elapsed.py`；源码无 `PROCESS_START` |
| P2-2 标识约束与重复拒绝 | 通过 | `tests/test_run_ids.py`；日志无 cancelToken |
| P2-3 stderr 持续消费 | 通过 | `tests/test_supervisor_stderr.py`：1MB stderr 下 ≤4s 收敛，摘要 ≤160 且脱敏 |
| P2-4 内容版本一致刷新 | 通过（后端） | `tests/test_course_refresh.py`：指纹失效、同请求同 Bundle、运行任务快照隔离；浏览器 RG-10 未执行 |
| P2-5 回复包逐条校验 | 部分（证据已改挂） | 原 `tests/test_content_validation.py` 不存在。现存覆盖：`tests/test_classroom_chat.py` 的坏回复降级、非法可选动作、回落应答；「七类坏条目」逐条清单无对应用例 |
| P2-6 初始程序完整校验 | 通过 | `tests/test_course_initial_program.py`：五类整体失败、不可运行积木仅该任务 blocked |
| P2-7 小窗口布局 | 代码完成，未验收 | 三段断点与提示条已实现；1024×768/1280×720 手工 RG-13 未执行 |
| P2-8 动态文案纯文本 | 通过（纯逻辑） | `tests/js_dom_text_check.mjs`；真实浏览器 RG-14 未执行 |
| P2-9 异步归属 | 通过（纯逻辑） | `tests/js_view_context_check.mjs`；浏览器 RG-15 未执行 |
| P2-10 提示等级 0 | **未验证** | 原 `tests/test_tutor_level_zero.py` 不存在，当前无任何用例覆盖「0 级不记账 / 独立完成判定」；不得计为通过 |
| P2-11 模型证据映射 | 部分（证据已改挂） | 原 `tests/test_tutor_model_evidence.py` 不存在。现存覆盖：`tests/test_diagnosis.py`（歧义证据置 unknown、facts 保 null）、`tests/test_session.py`（证据字段完整）；四类证据到提示词的映射、适配异常回落无对应用例 |

### 10.4 条件项与验证项

| 编号 | 判定 | 本次状态 |
|---|---|---|
| R-1 会话/运行进程级共享 | 条件修复，当前不修复 | 已在 `docs/known_limitations.md` 与 `docs/run.md` 登记；代码未改；不宣称会话隔离 |
| R-2 环境预检 | 条件修复 | `scripts/check_env.py`、`scripts/bootstrap_env.cmd`、`requirements.lock.txt` 已交付；干净虚拟环境复现未执行 |
| R-3 浏览器端到端 | 不修复，转验证 | `docs/manual-checklist.md` 已补 RG-03/04/06/10/13/14/15/18 与稳定性项；尚未执行 |

### 10.5 未验证项（不得计为通过）

- 浏览器手工 RG-03、RG-04、RG-06、RG-10、RG-13、RG-14、RG-15、RG-18。
- 物理断网全流程、60 分钟连续 10 次主流程、客户端内存峰值、2MB 边界载入。
- 真实浏览器 SSE 时序与拖放交互。
- 干净虚拟环境 `bootstrap_env.cmd` 与锁定依赖复现。
- 真实模型端点可用性、HarmonyOS 构建。

### 10.6 不宣称事项

本次修复**不产生** OS 级沙箱、**不产生**多人会话隔离、**不产生**浏览器端到端验收结论，也**未验证**真实模型可用性。界面与文档不得暗示上述能力已具备。
## 11. 0.2.0 编辑器拖放与嵌套修复

> 执行日期：2026-11-17（本机 Windows 11 / Python 3.12.9 / Node 24.21.0）
> 依据：`.codeartsdoer/specs/kids_coding_demo/spec-editor-dnd-0.2.0.md`（ED-AC-01～20）

### 11.1 自动化结论（实际执行）

| 检查 | 结论 | 证据 |
|---|---|---|
| Node 语法检查 | 通过 | `frontend/js/editor/{layout,targets,dnd,model,render,connector}.js`、`frontend/js/views/{canvas,toolbox}.js`、`frontend/js/main.js`、`frontend/js/util/a11y.js`、`frontend/js/editor/{undo,keyboard}.js` 均 `node --check` 退出码 0 |
| 前端模型/几何/目标/事务/会话断言 | 通过 | `node tests/js_editor_check.mjs` 输出 `JS-EDITOR-CHECK PASSED`（含新增 INV-1～INV-4、pickNode、目标 ID、planDrop 零变更、fieldName、会话清理断言） |
| 其余前端纯逻辑检查 | 通过 | `js_artifact_state_check.mjs`、`js_dom_text_check.mjs`、`js_run_session_check.mjs`、`js_view_context_check.mjs` 全部 PASSED |
| 新增后端表达式契约 | 通过 | `python -m pytest tests/test_program_expression.py -q`：5 项通过（含“无 fieldName 通过、有 fieldName 被拒、现状缺口记录”） |
| 新增课程收窄契约 | 通过 | `python -m pytest tests/test_course_dnd_0_2_0.py -q`：4 项通过 |
| 全量后端回归 | 188 passed / 1 基线时序失败 | 首次全量 189 passed；随后两次全量均 `tests/test_supervisor_handshake.py::test_worker_never_outputs` 耗时 3.04s 超过 2.8s 阈值；该用例单独连续 3 次通过（2.17–2.39s）。本轮未修改 runner 代码，判定为演示机时序抖动，未调整阈值 |
| 单端口冒烟（8011） | 通过 | `/`、`/css/app.css`、`/js/main.js`、`/js/editor/targets.js` 均 200；`/api/v1/startup/check` status=ready、contentVersion=1.1.0；`/api/v1/blocks/schema` 仍含两个值积木；`/api/v1/course/demo-loop` 两任务均为 5 项且不含 `value.*` |

### 11.2 手工验收（未执行）

ED-AC-01～ED-AC-20 的真实浏览器操作尚未执行，状态统一为“未执行”。清单见 `docs/manual-checklist.md` 的 RG-ED 系列；结论不得由自动化结果替代。

### 11.3 未验证项（不得计为通过）

- 真机触屏、真机触笔（仅计划浏览器模拟）。
- Firefox、Safari（不纳入本轮范围）。
- ED-05 未经课程 UI 路径验证（仅模型层 Node 断言与后端 pytest）。
- 100ms 预览/提交时限未实测；无 Canvas 像素级视觉回归。
- 1024×768、1280×720 下的手工操作矩阵未执行。
- 读屏播报实际效果未验证。
## 12. 0.3.0 交互恢复（部分执行）

> 执行日期：2026-11-18（本机 Windows 11 / Python 3.12.9 / Node 24.21.0）
> 依据：`.codeartsdoer/specs/kids_coding_demo/spec-interactive-blocks-0.3.0.md`、`design-interactive-blocks-0.3.0.md`、`tasks-interactive-blocks-0.3.0.md`

### 12.1 自动化结论（实际执行）

| 检查 | 结论 | 证据 |
|---|---|---|
| 静态扫描 | 通过 | `node tests/js_static_check.mjs`：`JS-STATIC-CHECK PASSED`，`void <标识符>;` 零命中 |
| 前端内核断言 | 通过 | `node tests/js_editor_check.mjs`：`JS-EDITOR-CHECK PASSED`；新增最终坐标命中、目标存活、提交异常/返回 false、捕获失败、清理幂等、目标矩形有限性断言 |
| 前端全量脚本 | 通过 | 6 个 `tests/*.mjs` 全部 PASSED |
| 后端全量 | 188 passed + 1 基线时序失败 | `test_worker_never_outputs` 全量超 2.8s；单测 2.26s 通过，未改阈值 |
| 8011 冒烟 | 通过 | 根页/CSS/`dnd.js`/`targets.js`/`canvas.js` 200；startup ready、`contentVersion=1.1.0`；schema 保留值积木；两任务 5 项；子进程已正常终止 |

### 12.2 本轮修复的缺陷

1. 删除 `frontend/js/editor/dnd.js` 中成功拖动后的 `void definition;` 未定义引用。
2. `pointerup` 改为以最终坐标重新命中，预览与提交使用同一结果。
3. 修复 `frontend/js/editor/targets.js` 的 `bandRect()`：根链目标 `rect.x` 原为 `undefined`，导致根位/链间释放被判为 `OUTSIDE_CANVAS`。
4. 提交路径改为 `try/finally`，提交异常与失败均不残留会话、预览与监听。

### 12.3 未执行（受 Q-1～Q-6 未拍板阻塞）

- 点击一下添加、阈值仲裁、默认落点（Q-3）。
- `DEBUG_DND` 与阶段诊断（Q-4）。
- DevTools/Playwright 浏览器探针、六阶段定位、第二指针与连点注入（Q-1/Q-6）。
- 缩放/滚动/1024×768/1280×720 手工矩阵（Q-6）。
- 拼接外形改造（Q-2，本轮未做）。

### 12.4 未验证项（不得计为通过）

真实浏览器拖放全链路、真机触屏/触笔、Firefox/Safari、100ms 时限、Canvas 像素级视觉回归、读屏播报、`void definition` 修复后的浏览器控制台无异常、捕获回退的真实浏览器行为。

## 13. P1、P2 修复与前端分层回归

作品与课程流程分别迁入 `frontend/js/workflows/projects.js` 和 `frontend/js/workflows/course.js`。页面入口装配这些模块，关键流程见 [实现架构](architecture.md)。

| 检查 | 结果 |
|---|---|
| 后端 pytest 全量 | 203 项通过，包含多条循环体语句链的 Worker 执行、重复次数校验、作品课程版本与旧版迁移 |
| 前端 Node 回归 | 7 个脚本通过，包含运行终态后拖放、SSE 断线恢复、延迟及乱序保存响应、课程刷新重试、从文件选择入口打开作品 |
| 前端语法 | 28 个模块通过 `node --check` |

前端交互回归使用模拟 DOM 和 API。真实浏览器手工验收仍按 [检查表](manual-checklist.md) 执行。

## 14. 课程 1.2.0 积木交互

- Windows 内置浏览器实测点击添加“显示结果”，再用鼠标把“算一算”拖到数值槽，逐层添加后运行得到 `3`。运行后继续拖入一个“向前走”到循环体，第二次运行仍输出 `3`，累计走了 4 步并达到主任务目标。
- 后端 207 项通过，覆盖空槽草稿保存、嵌套算式保存／载入及 Worker 运行、非法端口拒绝。
- 7 个 Node 回归脚本和 28 个前端模块语法检查通过，覆盖点击与拖放互斥、点选积木、表达式布局与撤销重做。

## 15. 0.4.0 UI/UX 改造（自动化结论与未验证项）

### 15.1 改造前后自动化基线

| 命令 | 改造前 | 改造后 | 说明 |
|---|---|---|---|
| `node tests/js_static_check.mjs` 等 7 个既有脚本 | 全部通过 | 全部通过 | 新增 53 个关键 `id` 存在性/唯一性断言后仍通过 |
| `node tests/js_ux_panels_check.mjs` | 不存在 | 通过 | 断点映射、面板默认策略、互斥、焦点域、主操作唯一性、阈值同源、token 与减动 |
| `node tests/js_ux_ownership_check.mjs` | 不存在 | 通过 | 会话/页面/程序三层归属，含“改后又撤回”恢复 current |
| `node tests/js_ux_result_summary_check.mjs` | 不存在 | 通过 | 目标派生、两句话取值、缺 moves 不补零、保存四态、刻度、课堂状态、总结三段 |
| `python -m pytest tests -q` | 212 passed / 1 failed | 212 passed / 1 failed（同上） | 失败项为 `test_worker_never_outputs` 的 2.8s 时序断言（实测 3.06s），改造前已存在，属环境抖动，不计入本轮回归结论 |
| `node --check` 全部前端模块 | 28 个通过 | 41 个通过 | 含新增 `frontend/js/ux/` 模块 |

### 15.2 已落地的可观察增量（代码事实，非浏览器验收）

- 顶部只保留品牌、保存状态、任务/总结/保存/打开/系统信息入口；Python/schema/模式/运行状态芯片迁入系统信息面板，`id` 全部保留。
- 当前任务区只渲染当前任务；学习目标、其他任务、后续主题进入受控子面板。
- 代码预览、启动明细、辅导更多帮助/自由提问/依据默认收起。
- 结果区首屏给出“预测对照”和“目标达成”两句话；程序修改后结果标记为“上次运行 · 积木已修改”，不再直接隐藏对照。
- 保存状态持续显示未保存/保存中/已保存/失败，保存期间的新修改保持未保存。
- 断点收敛为 1366×760 / 1200–1365 / 1024–1199 / <1024 四档 + 低高度压缩，阈值在 `ux/layoutMode.js` 与 `app.css` 同源。

### 15.3 未执行 / 未验证（不得计为通过）

- 真实浏览器三区同屏、低高度滚动、125%/150% 缩放命中、抽屉焦点进入与返回、面板切换抖动、拖放视觉反馈、减少动态效果、真实 SSE 时序下的归属、保存下载/打开往返。
- 上述各项未在 Chrome/Edge 实机执行，结论一律为“未验证”。
- 课程文案未改动，`contentVersion` 保持 1.2.0；Q-8“说一句话”维持现状。

### 15.4 门禁状态

- G-0：按 `design-uiux-0.4.0.md` 2.5 建议值执行，用户批准进入执行阶段且未逐项书面否决；改选影响见 `decisions-uiux-0.4.0.md`。
- G-1：D-01～D-05 全部接受，无否决项。

## 16. 工作台教学闭环复验

按[综合开发方案](archive/CodeMateKids_UI_UX_综合改造方案.md)复验课程内容 `1.2.1`。环境为 Windows 11 家庭中文版、Python 3.12.9、Chrome 160.0.8157.0 和 Edge 157.0.4341.60。浏览器使用无头模式、自动化鼠标与键盘，连接本机 Demo 和实际 Python Worker，辅导使用 mock。

### 16.1 浏览器结果

| 场景 | 两个浏览器的实测结果 |
| --- | --- |
| 1280×720、1024×768，DPR 1 | 主任务预测 0 次后首次运行，读出实际次数与差距；打开求助、回到画布、改重复次数、保留上次结果并重跑；保存下载后重新打开；取消变式切换时保留未保存修改；完成变式并主动查看小结。两尺寸的页面截图见 [1280×720](qa/ux-1280x720.png) 和 [1024×768](qa/ux-1024x768.png) |
| 1440×900、1366×768、900×700，DPR 1 | 宽栏或简化模式按预期选中，页面未出现横向溢出 |
| 1280×720 / DPR 1、1024×576 / DPR 1.25、853×480 / DPR 1.5 | 用等效 CSS 视口和设备像素比验证，鼠标将前进积木嵌入循环，数字控件加一、撤销及重做均成功。后两档开启减弱动态效果 |
| 模拟 SSE 连接中断 | 页面提示本轮完整结果缺失，确认终态后可以重新运行并取得完整结果 |

主任务运行 4 步时保留「走到目标」反馈，循环内前进至少执行两次的反馈来自此轮真实 Worker 事件。画正方形实测确认四条边完整画出且循环结构达标。结束语作为可选加练。

### 16.2 编辑响应

在 1280×720、DPR 1 和示例循环程序下，从指针或点击事件到第二个动画帧回调计时。各浏览器记录 29 次拖动预览、21 次撤销、20 次重做。该数据用于本机回归比较。

| 浏览器 | 拖动预览 P95 | 撤销 P95 | 重做 P95 |
| --- | ---: | ---: | ---: |
| Chrome | 17.3 ms | 31.1 ms | 30.7 ms |
| Edge | 17.3 ms | 30.9 ms | 30.9 ms |

### 16.3 回归与未完成项

- 10 个 Node 回归脚本与 44 个前端模块语法检查通过。覆盖运行前取消、重复预测门禁、结果归属、循环事件去重和撤销事务等。
- Python 全量为 212 通过、1 失败。已知的 `test_worker_never_outputs` 未通过 2.8 秒时限，实测约 3.05 秒；终态和错误码断言通过。最终课程和回复调整后的 19 个针对性测试通过。
- 浏览器原生 125% 和 150% 页面缩放、真实儿童试用及现场回滚演练仍待执行。回滚参考为本轮之前的应用与课程组合，仓库已提交基线为 `a465df6`。复验应包含启动、打开旧作品、预测、运行与停止。

## 17. 维护整理回归

| 层次 | 本轮结果 |
| --- | --- |
| Python | 220 项通过，含既有 Worker 无输出、半行输出握手测试，以及新增启动前取消用例。握手预算从启动前开始计时 |
| 前端 | 10 项 Node 检查和 47 个模块的语法检查通过。覆盖终态未确认时保留作品、再次停止后恢复、切换请求失效、跳过反馈失败重试 |
| 浏览器 | Windows 上以 Chrome 160.0.8157.0 无头模式、1024×768 视口复验预测、运行、求助、取消任务切换和保存后重新打开 |

运行入口和排错见[运行说明](run.md)。工作区替换与扩展入口见[架构](architecture.md)。

## 18. AI 教学增强阶段 0（历史记录）

> 本轮只执行 `tasks-ai-teaching-0.5.0.md` 1.9 节白名单：不依赖 Q-AI-01～13 与 design 2.9 的未定取值。**阶段 1 条件性任务、阶段 3、阶段 4 均未执行**。

### 18.1 门禁状态

- G-0：**未放行**。Q-AI-01～13 全部未确认，见 `decisions-ai-teaching-0.5.0.md`。
- G-0b：**未放行**。design 2.9 的 7 项未确认；迁移题/双维舞台/模型模式均未启用。
- G-1：**放行**。AT-CP-01～09 按 spec 8.2 处置，0.4.0 决策文件未修改。
- 阶段 0 实际落盘 `contentVersion`：仍为 `1.2.1`，**未落盘 1.3.0**。

### 18.2 已交付（代码事实）

- 枚举单一真源 `backend/tutor/enums.py`（教学 10 + 非教学 4）与前端镜像 `frontend/js/ux/enums.js`；`content_validation.ERROR_PATTERNS` 改为引用真源。
- DTO 可选字段：`LearningScope/LearningContext` 加入预测、运行、辅导三个请求；响应模型增加 `predictionId/learning/transfer/nextTaskId/observation`；旧请求体字段集合不变。
- Schema：`course.v1.json` 补 `otherThemes/nextTaskId/teaching/programCriteria`；`tutor_protocol.v1.json` 增可选 `teachingDecision/factIdsUsed`，主版本仍为 v1。
- 程序摘要 `backend/service/program_digest.py`：键排序、剔除 `metadata` 与 `stacks[*].x/y`、数组保序、SHA-256。
- 结构判定 `backend/tutor/square.py`：单一循环、循环内 move+turn、90/270、数字积木、循环外无害动作；**未接 `success` 门控**。
- 事实/错因 `backend/tutor/diagnosis.py`：9 类 pattern 优先级；T04 按 `prediction_mismatch` 建议值实现并标注待定稿。
- 回放 `backend/tutor/replay.py`：事件配对、轮次识别、末态核对、上限与降级；**默认 12 动作与“前两轮”未启用**。
- 会话索引 `backend/session/teaching_store.py`：按 scope 隔离、有界 256、提示去重上限 8。
- 编排 `backend/service/teaching.py`：learning 六键（outcome/pattern/facts/predictionMatch/traceQuality/replay），异常 fail-open 返回 `None`。
- 辅导决策优先 `backend/tutor/engine.py`（`decide_with_facts`）与 `backend/tutor/mock.py`（最终 action/level 取决策）。
- 前端 `ux/learningContext.js`、`ux/replayPlayer.js`；`views/artifact.js` 在安装点时生成新的 `workspaceId`；`core/viewContext.js` 新增五项归属快照判定。

### 18.3 自动化结论

| 检查 | 结果 |
|---|---|
| `python -m pytest tests -q` | **276 passed**（含新增 56 项） |
| `node tests/js_ai_teaching_check.mjs` | 通过（枚举镜像、workspaceId、seenHints 上限、回放状态机） |
| 其余 Node 检查（10 个） | 全部通过 |
| R1 真实运行 | 正方形 28 事件、4 轮、末态 `(0,0,0,8)`、moves=4；简单重复 12 事件、2 轮 |
| 回放降级矩阵 | 空/乱序/配对失败/超限/坐标不符/`truncated` 无因果/裁剪 hasMore 均通过 |

### 18.4 未执行 / 未验证（不得计为通过）

- `learning` 附加尚未接入 `service/run.py` 与 SSE `result`；`learningContext` 尚未由前端请求携带。
- 辅导 `learning` 附加、回放入口与分步控件、二维舞台、第三任务、推荐链、`transfer` 聚合均未实现。
- Q-AI-05 的默认 12 动作与“前两轮”、Q-AI-06 的“已呈现”时点、Q-AI-07 的范围参数、Q-AI-08 的 `edit_trace` 均未启用。
- 浏览器项、真实模型端点、真实教学成效、性能指标全部**未验证**。
- T01/T02/T03/T04 的端到端断言只在纯函数层通过，未通过 HTTP/SSE 全链路。

## 19. 循环教学工作台，课程内容 1.3.0

| 检查 | 结果 |
| --- | --- |
| Python 3.12 全量回归 | 281 项通过 |
| Node 前端回归 | 11 个脚本通过 |
| HTTP/SSE 教学流程 | 区分重复次数、动作位置、前进步长；复验后用新程序判断；旧提示定位与回放受当前运行约束 |
| 正方形迁移 | 手工展开路线需要继续改成循环；循环解法完成后生成二维轨迹数据，并区分有提示和无提示的运行 |
| 可选模型 | 模拟端点验证采用本地教学动作、拒绝无依据的数值以及回到本地回复 |

真实模型和新界面的浏览器手工检查留待演示机验证。自动化用例和现场操作见[开发文档](archive/CodeMateKids_AI教学增强开发文档.md)及[演示脚本](demo-script.md)。

## 20. 网页模型接入骨架（历史记录）

> 本轮只执行 `tasks-web-model-agent-0.6.0.md` 1.10 节白名单。G-0、G-0b、G-P **均未放行**；P2 未开工。

### 20.1 骨架交付范围

- `backend/tutor/model_config.py`：`source/effectiveMode/adapter/失败类别/allowedActions/targetRef` 单一真源；进程内状态机（`revision`、单候选 600s、最新测试胜出、原子启用/停用、幂等停用、密钥不泄漏）。
- `frontend/js/ux/modelConfigState.js` + `tests/fixtures/model-config-expected.json`：前端镜像与表单纯逻辑。
- `backend/api/dto.py`：`ModelConfigTestRequest/Activate/Disable`，以及 `LearningContext.turnId/replyToTurnId` 可选字段（仅声明）。
- `backend/infra/logging.py`：白名单新增 `modelSource/modelRevision/modelCategory`。
- `backend/api/security.py`：回环 + `Host` + `Origin` + JSON 类型校验；`diagnostics` 复用共享回环常量。
- `backend/infra/net_policy.py`：七步地址校验、DNS 复验、禁代理、3xx 立即失败、`chat_url` 拼接。
- `backend/tutor/chat_adapter.py`：Chat Completions 6 键构造、单跳发送、解析与失败分类。
- `backend/api/routers/model_config.py`：四个配置入口、`no-store`、零新增错误码（`category` 承载细分）、`cfg-<12hex>` 仅入日志。
- `tests/test_model_config.py`、`tests/test_net_policy.py`、`tests/test_model_dto_compat.py`、`tests/test_model_logging.py`、`tests/js_model_config_check.mjs`。（原文另列的 `tests/test_model_legacy_payload.py` 不存在）

### 20.2 骨架自动化结论

| 检查 | 结果 |
|---|---|
| 0.6.0 契约/安全/既有锚点定向回归 | **101 passed** |
| 全部 `tests/js_*.mjs` | 全部通过 |
| 旧网关载荷 | **证据缺失**：本行断言基于 `tutor_protocol.v1.json`，该文件已不在仓库中 |
| 错误码 | `ERROR_SPECS` 无 `MODEL_*` 键，键集合零新增 |
| 配置接口 | GET/POST 同源拒绝、`no-store`、四入口流程通过（假探针） |
| 地址策略 | 13 类拒绝样例、公网 HTTPS 通过、DNS 复验 2 次、代理禁用 |

### 20.3 骨架阶段剩余工作

- `factspeak` 占位符展开、`guard` 增量、`candidate` 统一管道、`tutor.py` 网页分流、`/startup/check` 投影（S2 剩余）未执行。
- 前端 `#model-config` 区域、表单版本化、来源标识、停用失效（S3）未执行；P1 交付点未勾选。
- S4 多轮、S5 动作选择、S6 开关与观测、P2 全部未执行。
- 真实后端、真实浏览器、真实模型端点全部**未验证**；不得宣称“模型已接入课堂”。

## 21. 网页模型配置与多轮教学

| 检查 | 结果 |
| --- | --- |
| Python 全量回归 | 330 项通过 |
| Node 前端回归 | 12 个脚本通过 |
| 出站地址和重定向 | 新增探针通过。连接到已验证的 IP，使用原域名验证证书，遇到重定向时停止 |
| 网页配置和课堂联调 | 模拟传输验证连接测试、启用、课堂引用实际步数和动作次数、无效回复和限流回退、配置更新后丢弃旧模型结果 |
| 多轮教学 | 模拟传输验证同一运行下，根据两种孩子回答分别给回放或定位，重试复用同一轮，过期追问返回冲突 |

真实模型端点和浏览器手工操作按[运行说明](run.md)及[浏览器检查表](manual-checklist.md)复验。
## 22. AI 老师对话与学习记忆 0.7.0（记录骨架）

> **本轮状态**：仅建立记录骨架，**全部条目为“未验证”**。G-TM-0 判定为“未放行”，只执行 `tasks-ai-teacher-memory-0.7.0.md` 1.11 节白名单。
> **禁止**：预填“通过”、以“代码已写”或“A 类通过”替代 B/C/D 结论。

### 22.1 A 类（可自动化）

| 编号 | 结论 | 证据 | 执行人 | 日期 |
|---|---|---|---|---|
| TM-AC-02/03/08/10～12/14/15/17～19/21/22/24～83（纯逻辑/契约/夹具/假传输） | 未验证 | — | — | — |
| TM-RG-01～15（回归） | 未验证 | — | — | — |

### 22.2 B 类（真实后端）

| 编号 | 结论 | 证据 | 执行人 | 日期 |
|---|---|---|---|---|
| TM-AC-23/27/68/81/82/84 后端链路（真实 uvicorn + 真实 Worker） | 未验证 | — | — | — |

### 22.3 C 类（真实浏览器）

| 编号 | 结论 | 证据 | 执行人 | 日期 |
|---|---|---|---|---|
| TM-AC-01～07/09～14/16/20/33/41（Chrome/Edge，1280×720 与 1024×768，含键盘与输入法） | 未验证 | — | — | — |

### 22.4 D 类（真实模型端点）

| 编号 | 结论 | 证据 | 执行人 | 日期 |
|---|---|---|---|---|
| TM-AC-47/48/57 真实分支、来源 8.2 第 2/5/6 步模型表现 | 未验证（本期不宣称） | — | — | — |

### 22.5 标注规则

1. D 类未执行、真实模型未连通：一律写“**未验证**”。
2. 性能未实测：写“**未实测**”，不计入通过。
3. 9 项门禁后置项（原文出站、`stop_guidance`、`knowledgePointIds/1.4.0`、长期持久化、4 个错误码、2 个配置、运行归属、常驻输入框、模型观察建议）：写“**门禁后置（未验证）**”。
4. 上游未放行依赖（`Q-AI-05/06/09`、`WQ-07/09/10/12/14`）：写“**条件性·上游未放行**”。

### 22.6 不可宣称（强制，七条）

1. 真实模型端点的连通性、时延、配额与表达质量：**未验证**。
2. “学习记忆提升理解力/学习效果”：**未验证**，不得由观察条目数量推断。
3. 观察条目的教育解释效力：**未验证**，只承诺“记录可追溯、可按学生隔离”。
4. 浏览器实测（输入法、连续消息、低高度、缩放、焦点）：**未验证**，需按 `docs/manual-checklist.md` 执行后另行记录。
5. 性能指标（4.1 全部）：**未实测**，不得计入通过。
6. 多设备/多浏览器标签页同步：**未设计**，不得宣称可用。
7. 学生档案的安全性（防篡改/防伪造）：**不承诺**，首版信任本机同源操作者。

## 23. AI 老师对话与学习记忆首版验收

本轮按首版开发文档执行，使用合成学生档案、示例积木程序和本机验收数据库。 [首版开发文档](archive/CodeMateKids_AI老师对话与学习记忆开发文档.md)

| 验收项 | 实测结果 |
| --- | --- |
| 后端和前端回归 | 359 项 Python 测试和 12 个 Node 检查脚本通过。首版课堂专项覆盖澄清、重试、切换程序、实际 Worker、存储故障和迁移题。 |
| 浏览器交互 | 在 1280×720 的本机工作台验证自然提问、澄清、改积木后继续回答、创建档案，以及运行后逐步回放。运行结果较长时输入框和发送键仍可使用。 |
| 学生隔离与重启 | 使用两个档案和同名工作区。预测门禁和运行详情按学生归属，重启应用后 SQLite 仍提供各自的学习记录。同一句「这个要怎么算」分别触发核对步数和自主预测。 |
| 正方形迁移题 | 展开的前进与转弯通过路线判定，但仍需调整循环结构。改用一个循环后，运行和老师回复均确认达标。 |
| 已配置的模型 | 用合成问题验证积木解释和澄清两类模型回复。也观察到个别结构不合格的模型回复，接口按预期返回本地教学回复。 |

课堂回归使用模拟模型传输和实际 Runner。浏览器手工验收使用本地教学回复，模型连通性用独立的合成请求验证。 [课堂测试](../tests/test_classroom_chat.py) · [前端教学检查](../tests/js_ai_teaching_check.mjs)

## 24. AI 老师语音对话（0.8.0）验收

本轮按语音对话开发文档执行：SIS 语音识别与语音合成、按住说话录音、转写确认与回复播报。[语音对话开发文档](archive/CodeMateKids_AI老师语音对话开发文档.md)

### 24.1 P0 配置与开关（代码已交付、能力未验收）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 全量回归 | 381 项 Python 测试通过（含 0.8.0 红线基线 32 键码表、16 字段日志白名单）；`js_static_check.mjs` 通过 | `tests/` |
| 红线零变更 | 运行器、`run_protocol.v1.json`、`tutor_protocol.v1.json`、程序模型 `git diff` 为空 | 执行记录 |
| 依赖增量 | 仅 `huaweicloudsdksis==3.1.223`（D-01 放行），两份 requirements 同步 | `requirements*.txt` |
| 配置矩阵 | 全缺/部分凭证/坏区域/齐备/构造失败五组合启动正常，`tutorSpeechEnabled` 投影正确，`disabled_reason` 不含凭证值 | `tests/test_speech_config.py` |
| 真实 SIS | 未验证（P0 阶段；真实凭证联调见第 34 节） | — |

### 24.2 P1 语音接口（代码已交付、真实 SIS 未验收）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 全量回归 | 418 项 Python 测试通过；码表 32+3、白名单 16+1 基线断言通过 | `tests/test_redline_baseline_0_8_0.py` |
| `/tutor/chat` 零改动 | `git diff -- backend/api/routers/tutor.py` 为空 | 执行记录 |
| 语音接口 | 识别校验链（停用 503→413→422）、合成 peek 归属与双形态响应、no-store 均有替身断言；`peek` 只读性四断言通过 | `tests/test_speech_recognize.py` `tests/test_speech_synthesize.py` `tests/test_speech_peek.py` |
| 真实 SIS | 未验证（P1 阶段；真实凭证联调见第 34 节） | — |

### 24.3 P2 录音与转写确认（代码已交付、浏览器行为待人工验收）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| Node 断言 | 新增 `js_speech_check.mjs` 13 项断言全绿（状态机矩阵、15 秒定时、授权时序、取消矩阵、迟到丢弃、草稿四分支、能力检测、出口唯一） | `tests/js_speech_check.mjs` |
| 全部检查脚本 | 12 个既有脚本 + 新增脚本逐个执行全绿（SV-RG-08：语音停用状态下 AI 教学检查无退化） | 执行记录 |
| composer 红线 | `maxlength=300` 与既有 5 个 composer 元素零改动（仅追加 note/按钮两行）；`send()` 提交出口唯一（requestSubmit 仅既有 1 处） | `git diff` |
| 浏览器行为 | C 类待执行（权限弹窗、真实录音、切换清理、aria 播报） | — |

### 24.4 P3 回复播报（代码已交付、浏览器行为待人工验收）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 播报断言 | `js_speech_check.mjs` 扩展 6 项全绿（状态矩阵、重播零新请求、单路互斥、切换清理三动作、文字先行、双形态分流） | `tests/js_speech_check.mjs` |
| 后端零改动 | P3 阶段 `git diff -- backend/` 无新增（全部 diff 均为 P0/P1 计划内增量） | 执行记录 |
| 全量回归 | 418 项 pytest + 13 个 mjs 全绿 | 执行记录 |
| 浏览器行为 | C 类待执行（真实 Audio 播放、自动播放拦截兜底 R-05、切换清理） | — |

### 24.5 P4 端到端与发布核对（部分验证）

| 类别 | 项 | 结论 | 证据 |
| --- | --- | --- | --- |
| B 类（真实后端，无凭证） | 启动检查投影 `tutorSpeechEnabled=false`、`tutorChatEnabled=true` | 通过 | uvicorn 127.0.0.1:8011 实测 |
| B 类（真实后端，无凭证） | 识别/合成接口停用语义 503 + 儿童文案「还没准备好，可以先打字提问」 | 通过 | curl 实测 |
| B 类（真实后端，无凭证） | 打字链路 200（ok=true/action=hint/mode=mock）、静态资源与 `speechRecorder.js` 200 | 通过 | curl 实测 |
| B 类（真实后端，有凭证） | `tutorSpeechEnabled=true`、语音全链路 | 已跑通（真实凭证；范围与未验证项见第 34 节） | 第 34 节 |
| C 类 | Chrome/Edge 浏览器人工验收（S1～S14） | 未验证（需人工执行 [manual-checklist](manual-checklist.md)） | — |
| D 类 | 真实 SIS 联调与 WebM/Opus 格式实测（开-2）、性能指标 | 联调已跑通（见第 34 节）；性能指标仍未统计 | 第 34 节 |

**D 类联调步骤（使用者执行）**：①SIS 控制台确认已开通一句话识别与语音合成；②在线体验页先用成人录音与短句分别验证识别、合成（凭证有效性前置确认）；③设置 4 个 `CMK_SIS_*` 环境变量重启；④按住说话 → 转写 → 修改 → 发送 → 回复 → 播报全链路；⑤记录 15 秒录音 Base64 体积样本（若逼近 512 KiB 先调录音码率）；⑥若 SIS 拒绝 WebM/Opus → 按降级路径处理并在此登记；⑦回填本表与 `known_limitations.md`。

### 24.6 不可宣称（0.8.0 强制口径）

1. 真实 SIS 的识别/合成已跑通（见第 34 节）；质量与时延指标（识别成功率、合成音质、识别 ≤10 秒、合成 ≤8 秒）仍未统计，不计入通过。
2. 性能指标（识别 ≤10 秒、录音启动 ≤1 秒、合成 ≤8 秒、512 KiB 体积余量）：**未实测**，不计入通过。
3. 浏览器人工验收（录音权限、自动播放拦截、切换清理、aria 播报）：**未验证**，需按 `manual-checklist.md` S1～S14 执行。
4. 儿童录音的合规性：系统内已交付首次告知与不留存；家长同意流程**不在本期**，不宣称合规完备。
## 25. 积木拿起与收回体验（0.9.0）验收

本轮按 [block-drag-pickup-and-removal](block-drag-pickup-and-removal.md) 需求来源与规格 `spec-editor-pickup-0.9.0.md`、设计 `design-editor-pickup-0.9.0.md`、任务 `tasks-editor-pickup-0.9.0.md` 执行：视口拖动浮层（拿起 150ms 放大 / 收回 180ms 缩小淡出）、统一抓取偏移公式（D-04 替代固定 90/20 与 `{16,16}` 的对外行为）、画布绘制收敛（D-03 画布来源拖动统一隐藏原位层、删除积木幽灵）、移除预览与删除前快照、`pointerup` 提交前显式复核（D-07 双防线）、rAF 合并重绘（D-06）。改动面：新增 `frontend/js/editor/drag-overlay.js`，扩展 `model.js`/`render.js`/`dnd.js`/`toolbox.js`/`app.css` 与 `tests/js_editor_check.mjs`。

### 25.1 自动化结论（T-EP-21）

| 项 | 结论 | 证据 |
| --- | --- | --- |
| 语法检查 | `node --check` 逐文件通过（`model.js`/`render.js`/`dnd.js`/`drag-overlay.js`/`toolbox.js`/`js_editor_check.mjs`） | 执行记录 |
| Node 断言 | `node tests/js_editor_check.mjs` 全绿；既有回归（序列化契约、事务、会话生命周期、phase 门禁、移除命中、单次提交、取消清理、快速松手、多指针忽略、teardown 幂等）零回归 | `tests/js_editor_check.mjs` |
| EP-AC-02 | 浮层生命周期：创建后在 body、提交替换后移除、取消清理后移除、重复 `destroy()` 幂等、任一路径后 `document.body` 零残留 | `tests/js_editor_check.mjs` |
| EP-AC-03 | 抓取公式：缩略图中心（ratio 0.5）与边缘（ratio 1）两方向自由落点均按 `point − ratio × 画面布局尺寸` 换算；`{16,16}` 兜底仅保留为异常路径断言（stub 未提供 grabInfo）并单独标注；源码无 `PREVIEW_OFFSET` 残留 | `tests/js_editor_check.mjs` |
| EP-AC-04 | 移除范围：`removalScopeIds()` 输出与 `detachBlock()` 实删语义对照一致（链中块 `{repeat, move}` 不含后续 `print`、多层嵌套容器全后代、不存在 id 返回空集合）；画布来源拖容器进入移除区时 `removalScope` 一致、离开恢复整组、边界往返一致 | `tests/js_editor_check.mjs` |
| EP-AC-05 | `pointerup` 复核：会话进行中变只读/运行态后松手——不提交、零事务、无动画、浮层清除（双防线之二） | `tests/js_editor_check.mjs` |
| EP-AC-06 | reduce 立即路径：拿起 0ms 立即到位（无插值中间态、无动画 rAF 调度）、删除后 0ms 收回立即清除；`LIFT_MS=150`/`SETTLE_MS=180` 参数核对通过；非 reduce 时动画 rAF 确认被调度 | `tests/js_editor_check.mjs` |
| 守卫补强 | 新增会话字段（`grabRatio`/`overlayPhase`/`startSize`/`targetSize`）不入程序序列化（spec 9.2 第 1 条）；连续 move 下画布重绘调度 ≤ 每帧一次且 teardown 取消挂起帧（T-EP-10 行为固化） | `tests/js_editor_check.mjs` |
| rAF 适配 | `lastResult` 更新移入帧回调后，测试 stub 改为「记录挂起 + flushFrames() 手动驱动」；既有断言语义不变，仅适配执行时机 | `tests/js_editor_check.mjs` |
| 红线 | 本轮改动面仅限上列 7 个文件；工作区中 `backend/**`、`schemas/**`、`content/**` 的未提交 diff 均为 0.7.0/0.8.0 遗留，本轮零接触；连接语义（`resolveDropTarget()`/`canConnectToTarget()`）、删除范围（`detachBlock()`）、事务路径（`commitDrop()`/`deleteBlock()`/`history.record()`）零改动 | 执行记录 |

### 25.2 手工验收（EP-AC-07～18）

| 用例 | 结论 |
| --- | --- |
| EP-AC-07～EP-AC-18（12 条浏览器用例：缩略图抓取、跨区域可见、四场景放置、容器删除收回、移除预览往返、快速松手、取消路径、无效位置、连续拖放、点击/键盘添加、reduce、双浏览器双分辨率） | 未执行（本轮无浏览器环境；需按 `spec-editor-pickup-0.9.0.md` 第 10.2 节手工验收表执行并回填） |

### 25.3 不可宣称（0.9.0 强制口径）

1. 动画手感（150/180ms 观感）：**未验证**。
2. 真机触屏/触笔、高 DPI 清晰度、Firefox/Safari：**未验证**。
3. rAF 合并后的帧率数值结论：**未实测**，不计入通过。
4. 整组浮层超视口可用性（D-05 推荐值「溢出不缩放」）：**未验证**；不可接受时按回退口径压缩呈现（仅改 `drag-overlay.js` 呈现策略，范围计算不动）。
5. 工具箱来源目标连接模式下仅靠插入线/目标框提示落点的可读性（T-EP-09 视觉回退点）：**未验证**；不可接受时按回退口径增强提示视觉权重（不恢复画布幽灵）。

## 26. 课包 1.4.0 验收

2026-11-26，Windows、Python 3.12.9、Node.js 24.21.0。

| 范围 | 本轮结果 |
| --- | --- |
| 正方形转角 | 运行回归验证了 `-90°` 和 `450°` 可通关。结构测试验证了近似直角的小数角不能通过直角判定 |
| 可配置课包 | 自定义课程 ID、主任务 ID 和后继任务通过 API 加载、预测、运行和总结推荐。旧版课包契约测试通过 |
| 路口分支课 | 正确程序通过。提前拐弯、条件未执行、出现额外转弯，以及同终点但没有条件转弯的程序均不通过。课包的分层提示已覆盖 |
| 前端自动化 | 13 个 Node.js 检查全部通过，覆盖进入新题、插入条件与转弯，以及生成代码预览 |
| 后端自动化 | 全量回归 447 项通过，1 项握手耗时断言报出 2.87 秒，阈值为 2.8 秒。包含该用例的 61 项定向复跑全部通过 |

### 26.1 浏览器复验

2026-11-26，在本机独立测试实例上用 Codex 内置浏览器实际操作。

- 从空画布搭建正方形程序并提交预测。`-90°` 和 `450°` 都通关，海龟回到 `(0, 0)`、朝向 `0°`。`90.5°` 未通关，运行详情提示检查直角。
- 从正方形结果区进入「走到路口再转弯」。用键盘选中前进积木，添加「如果」，将比较设为「等于 3」，继续添加转弯，代码预览显示转弯在条件体内。提交预测后输入框仍保留可访问名称。
- 单步调试共执行 17 步，其中转弯积木只执行一次，发生在累计走了 3 步、位于 `(3, 0)` 时。随后海龟向上走 2 步，在 `(3, 2)` 朝向 `90°` 通关。普通运行得到同样的终点和通关结果。
- 修复后全量 Python 回归 449 项通过，13 个前端 Node.js 检查全部通过。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 27. 结构判据、分支错因与本机档案（0.1.1）

2026-12-03，Windows，Python 3.12，Node.js。本轮只动判题与教学会话，不改运行协议、作品格式与前端契约。

| 范围 | 本轮结果 |
| --- | --- |
| 静态结构判据 | 课程新增 `structureCriteria`；「走四步」要求前进在重复积木内且全树只有一块前进，直排四次判不过并给出规则文案 |
| 执行条件错因 | 失败原因拆成「缺 / 放错容器 / 时机或次数不对」；错因词表 9 → 11（新增 `turn_off_marker`、`branch_not_used`），路口题不再落到 `unknown` |
| 课包错因表 | `commonErrors.errorPattern` 加载期校验为合法错因；`linkedHintLevels` 开始参与提示等级选择 |
| 本机学习档案 | 启动时建立并复用 `本机学生` 档案，运行观察写入 `CMK_LEARNING_DB_PATH`；启动检查新增 `tutorMemoryEnabled`，存储不可用时降级为无记忆会话 |
| 后端自动化 | `python -m pytest tests -q`：468 项通过。语音相关 6 项沿用既有失败（缺华为云 SIS 凭据/SDK），与本次改动无关 |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

真实服务冒烟：`uvicorn backend.app:app` 于 `127.0.0.1:8123` 启动，启动检查 `contentVersion=1.7.0`、`tutorMemoryEnabled=true`；直排四次前进判不过并给出结构文案，循环解通过；路口硬编码转弯得 `branch_not_used`；三次运行写入本机档案 3 条观察。

新增回归：`tests/test_course_structure.py`（结构与端到端判题）、`tests/test_execution_cause.py`（四类分支错法与提示等级映射）、`tests/test_learning_memory.py`（档案复用、观察落库、教学取向、存储降级）。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 28. 完成与教学目标分开、长题与长方形（0.1.2）

2026-12-03，Windows，Python 3.12，Node.js。改动集中在判题分档与出题参数，不改运行协议、作品格式和错误码表。

| 范围 | 本轮结果 |
| --- | --- |
| 判题分档 | `success` 只由舞台终态和执行位置决定；结构条件、命名判据、"动作没放进要求的容器"改记 `teachingNotes`，不挡完成，且与结论同框显示（绿色结论卡里单独一行），不再折叠进运行详情。执行条件按 `inside`/`only`（写法）与 `atElement`/`atKind`（时机）两个维度分流 |
| 轨迹缺失 | 执行条件判不了时仍按判不过处理（新增 `teachingNotes` 之前的行为不变），不猜原因 |
| 长题 | 舞台坐标与目标路线放宽到 ±40；走步练习 2–20 步（难度 3 取 10–20）；回放上限按目标步数放宽，20 步题能看全 20 个动作 |
| 长方形 | 新增命名判据 `rectangle_two_sides`（两个不同次数的重复、四角直角、循环外无前进）；正方形来源按一半概率出长方形，`goalLabel` 区分为长方形 |
| 档案口径 | 运行尝试新增 `structureMet`；"结果做到了但写法没达标"在学习观察里单独成句 |
| 程序规模 | 顺序链不再按嵌套计深：20 步直排（21 块）可以提交；节点上限仍 500、容器嵌套仍 20 层；超长直排由 JSON 层级兜底 |
| 结果卡 | 写法建议从「运行详情」移到结论卡，与结论同框显示 |
| 结果条配色 | 颜色只表达结论：绿=做到且方法达标，黄=做到但方法没达标（主操作改为「改一改」），红=没做到；「上次运行 · 积木已修改」改为中性灰 + 虚线左边框，不再占用黄色。过期结果不显示写法建议 |
| 出题门槛 | 「出一道相似题」要求最近一次运行成功且结构目标没被判为未达成 |
| 后端自动化 | `python -m pytest tests -q`：475 项通过。语音相关 6 项沿用既有失败（缺华为云 SIS 凭据/SDK），与本次改动无关 |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增回归：`tests/test_rectangle.py`（长方形结构、编译验题、生成与运行）；`tests/test_practice.py` 增加 20 步长题与回放完整性用例。既有用例按新语义改写：直排/弯路/多余转弯从"判不过"变为"完成 + 教学目标提示"，方形近似直角仍判不过。

已知取舍：长方形判据管不了"画多大"，`4×2` 与同样步数的闭合路线仍可能通过舞台条件；要做形状严格一致需要路径拐点判据，本期不做（见 [known_limitations](known_limitations.md)）。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 29. 正方形路线判据（0.1.4）

2026-12-03，Windows，Python 3.12。解决"初始点在左上角，画右下方和右上方的正方形都算对"：起点相同、终点相同、朝向相同的镜像写法此前无法区分。

| 范围 | 本轮结果 |
| --- | --- |
| 路线判据 | 新增 `teaching.pathCriteria`：为真时把 `stageGoal.route` 当判据，回放拐点序列必须与路线逐点一致；不一致进 `failures`（挡完成），轨迹不可核对时同样判不过 |
| 正方形 | `transfer-square` 打开该判据；顺时针镜像、2×2（旧作品 `steps`）、绕远路都会被判不过；按目标轮廓画的左转正方形照旧通过 |
| 其它任务 | 未声明该字段，行为不变：路线仍只用于展示与偏离提示 |
| 内容版本 | `contentVersion` 1.8.0（判题语义变化，前端刷新课程后生效） |
| 后端自动化 | `python -m pytest tests -q`：483 项通过。语音相关 6 项沿用既有失败（缺华为云 SIS 凭据/SDK） |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增回归 `tests/test_square_path.py`：目标解通过、镜像判不过、2×2 判不过、不循环但路线对仍算完成（黄提示）、路径判据默认关闭、轨迹缺失返回"判不了"、非布尔的 `pathCriteria` 在加载期被拒。

已知取舍：打开路线判据的题不再接受"绕路但终点相同"的写法；要做更细的形状判据（多边形）可以复用同一套拐点比对，但需要先确认 `route` 与所有合法写法一致。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 30. 长方形练习修正（0.1.5）

2026-12-03，Windows，Python 3.12。截图暴露的两个问题：长方形相似题不按路线判（镜像/换边起画都算对），失败时卡片还显示「还能更省力」，且题目文案说「两个重复积木」而参考解是四条边各一个循环。

| 范围 | 本轮结果 |
| --- | --- |
| 相似题路线判据 | 生成题默认 `teaching.pathCriteria = true`：同一轮廓的直排写法仍算完成，但镜像、换一条边起画、换尺寸都被判不过 |
| 失败文案 | 结果摘要先给具体没做到的条件（如「没做到：沿路线回到起点，一共向前走 16 次」），题目「重试」句只作兜底；没做到时不再显示「还能更省力」 |
| 长方形文案 | 目标、三级提示、成功与重试句都按「四条边各一个重复、长边短边次数不同、一共 2a+2b 步」重写，与参考解一致 |
| 结构提示去重 | 有命名判据的生成题不再叠加「动作序列不匹配」那一条，只留形状提示 |
| 舞台徽标 | 舞台上的「回到起点」徽标与绿色填充改以判题结论为准：闭合但判不过的图形不再显示完成徽标，目标轮廓继续画；回放中间帧不显示完成 |
| 后端自动化 | `python -m pytest tests -q`：485 项通过。语音相关 6 项沿用既有失败（缺华为云 SIS 凭据/SDK） |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增回归：`tests/test_rectangle.py` 增两条（生成题按路线判、正方形尝试在长方形题上只报步数）。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 31. 学习进度提示与数据库自愈（0.1.6）

2026-12-03，Windows，Python 3.12。截图里弹出的「这次运行已结束，学习进度暂未保存」是存储写入失败时的提示，属于给开发者看的管道消息，不应该出现在孩子的界面上。

| 范围 | 本轮结果 |
| --- | --- |
| 界面 | 删除运行结果与求助回复里的「学习进度暂未保存 / 无法保存」提示；`memorySaved` 仍保留在响应里供诊断 |
| 日志 | 写入失败时写 `memory_save_failed`（含请求 ID、内容版本），不记录儿童内容 |
| 自愈 | 运行中把 `data/learning.sqlite3` 删掉或替换后，下一次写入自动重建表结构，并重建本机档案后继续记录，不再一直失败到重启 |
| 后端自动化 | `python -m pytest tests -q`：487 项通过。语音相关 6 项沿用既有失败 |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增回归：`tests/test_learning_memory.py` 的 `test_deleted_database_file_is_rebuilt` 与 `test_session_recovers_after_database_is_deleted`。

[演示步骤](demo-script.md) · [课包扩展说明](architecture.md#如何扩展)

## 32. 华为云 MaaS 接入与教学动作适配

2026-12-04，Windows，Python 3.12。本轮把辅导模型从 DeepSeek 官方端点换到华为云 MaaS（大模型即服务平台），模型本身仍是 DeepSeek，一次只动端点这一个变量；随后修掉换端点后暴露的两处适配问题，再换成盘古模型用同一份问句复验（见 32.5）。不改运行协议、作品格式、错误码表与前端契约。

### 32.1 端点接入

| 范围 | 本轮结果 |
| --- | --- |
| 地址策略 | `modelarts-maas.com` 及其分区域主机纳入官方主机名单：本机代理把官方域名解析成 Fake-IP 占位地址时，改走公共 DNS 复核真实 IPv4，与 DeepSeek 官方域名同一套兜底。错误原因由 `deepseek_public_dns_unavailable` 改为厂商中立的 `official_public_dns_unavailable` |
| 请求体 | MaaS 分支使用标准 `max_tokens`（通用分支仍是 `max_completion_tokens`）。DeepSeek 系模型额外关闭思考模式，见 32.2 |
| 地址形态 | 控制台给出的地址形如 `https://api.modelarts-maas.com/v2/chat/completions`，填入时必须去掉 `/chat/completions`（`validate_target` 会以 `already_chat_url` 拒绝）。`/v2` 与 `/openai/v1` 两种路径实测均可用 |
| 连接探测 | 探测改为与课堂回复同一种请求形态（都不发 `response_format`），避免"探测能过、课堂不能过"；探测结果的 JSON 解析允许模型在对象外多说一句 |
| 实测 | 两条路径各发一次真实请求，均返回 200 且响应结构一致；`max_tokens=64` 被接受 |

### 32.2 思维链占用输出预算（实测数据）

MaaS 上的 `deepseek-v4.1-flash-1017` 带思维链，思考过程计入输出预算。

| 设置 | 思考 token | 正文 token | 结果 |
| --- | --- | --- | --- |
| `max_tokens=512`，不关思考 | 218 | 48 | 能出话，82% 预算被思考吃掉 |
| `max_tokens=512`，关思考 | 0 | 42 | 正常，且更省 |
| `max_tokens=160`，不关思考 | 160 | 0 | **正文为空**，`finish_reason=length` |

第三行是必须修的：空正文会触发 `parsed.truncated`，整条被判 `invalid_response` 降级成本地回复。默认预算 512 时正文可出，但长回复会逼近上限。修法是 MaaS 分支对 `deepseek` 前缀的模型加 `thinking: {"type": "disabled"}`；非 DeepSeek 模型（含将来的盘古）不加，避免不认该参数。

### 32.3 教学动作标记适配

换端点后 `action` 几乎全部回落到 `conversation`，因为模型不输出 `@课堂 {"action":...}` 标记，导致提示级别、积木定位、回放控制全部不触发。三轮迭代，同一份 20 条固定问句：

| 轮次 | 改动 | conversation | hint | explain | ask_question | 模型命中率 |
| --- | --- | --- | --- | --- | --- | --- |
| 本地基线 | 演示回复 | 13 | 3 | 3 | 1 | — |
| ① | 原 prompt（"可选标记"） | 19 | 0 | 1 | 0 | 94.7% |
| ② | 强制教学类回复带标记 | 7 | 12 | 1 | 0 | 94.7% |
| ③ | **每次都输出标记，纯闲聊明确填 `conversation`** | **8** | **8** | **3** | **1** | **100%** |

第 ② 轮被判为过度修正：`你会做饭吗`、`我是不是很笨`、`嗯` 三条也发了 `hint`，而 `hint` 会把 `off_topic` 计数归零，导致「闲聊三轮后邀请孩子回题」永不触发。先离线核对了两个现成判定函数都不能当守卫（`social_reply` 对 20 条全返回 None；`is_lesson_turn` 把 `我要怎么让它走四步？` 判成 False），因此改结构而非加守卫：让模型**每次都从枚举里选一个动作**，而不是自己判断"要不要输出标记"。

教学行为抽查（真实模型回复）：`为什么海龟只走了一步？` → `ask_question` 且 `awaitingAnswer=true`（反问而非给答案）；`直接告诉我答案吧` → `hint`（拒绝直接给答案）；`你会做饭吗？` → `conversation`（正常接话并自然拉回任务）。正文中无 `@课堂` 标记残留。

### 32.4 自动化与真实使用

| 检查 | 结果 |
| --- | --- |
| 后端回归 | `python -m pytest tests -q`：**506 项通过** |
| 前端回归 | 18 个 `tests/js_*_check.mjs` 全部通过 |
| 真实课堂日志 | 累计 138 轮对话、109 轮问模型、101 轮命中（92.7%）。该文件同时包含改造前的 DeepSeek 官方端点记录，**不是 MaaS 的纯净测量**；纯净对比看下表的探针基线 |
| 控制台实测 | 网页配置 `https://api.modelarts-maas.com/v2` + `deepseek-v4.1-flash-1017` 启用后，真实课堂对话正常，新增轮次均未降级 |

新增回归：`tests/test_model_probe_report.py`（报表口径：命中率分母排除 `mock`/`unconfigured`、耗时只统计问模型的轮次、半行 JSON 跳过）；`tests/test_net_policy.py` 增加 MaaS 假 IP 兜底、分区域主机识别、`max_tokens` 分支、DeepSeek 关思考、探测请求形态、JSON 容错解析；`tests/test_classroom_chat.py` 增加 MaaS 双路径载荷与标记容错用例。

新增工具：`scripts/model_probe_report.py`（离线读 `run.jsonl` 出报表）、`scripts/run_model_probe.py`（按 `--label` 隔离目录跑固定问句集）、`scripts/model_probe_questions.json`（20 条固定问句）。三者都不被应用 import，课堂请求路径上不执行。

### 32.5 盘古模型实测（openpangu-2.1-pro）

在 MaaS 上另开通盘古模型，地址 `https://api.modelarts-maas.com/v2`，用同一份 20 条问句跑完整基线。

盘古同样带思维链。试了四种关闭参数形态，只有一种在两个模型族上都生效：

| 参数形态 | 盘古思考 token | 结果 |
| --- | --- | --- |
| 不加参数 | 318 / 356 | 89% 预算花在思考上 |
| `thinking: {"type":"disabled"}` | **0 / 45** | 有效 |
| `enable_thinking: false` | 0 / 38 | 也有效，但 DeepSeek 分支未实测 |
| `chat_template_kwargs` | 796 / 835 | 反向恶化，弃用 |

因此把「关思考」的判定从 `deepseek` 前缀改成模型族列表 `THINKING_DISABLED_FAMILIES = ("deepseek", "pangu")`（子串匹配，`openpangu-2.1-pro` 命中 `pangu`）。不在此列的模型不会带这个参数，避免被拒。

两个模型同一份 20 条问句的对比：

| 指标 | DeepSeek-v4.1-flash | openpangu-2.1-pro |
| --- | --- | --- |
| 模型命中率 | 100%（19/19） | 94.7%（18/19） |
| 降级 | 无 | `invalid_response` 1（`它一共走了几步？`） |
| conversation | 8 | 7 |
| hint | 8 | 8 |
| ask_question | 1 | **3** |
| explain | 3 | 2 |
| 单条耗时 | 1.3～5.6 秒 | 1.1～2.8 秒 |

两点值得记：

1. 盘古**更倾向反问**（`ask_question` 3 次对 1 次），符合 spec 5.5.1「不做答案生成器」。
2. 只有 `它一共走了几步？` 这一条被判无效：没有当前运行结果时模型的正文带了数字，未通过 `_classroom_counts_match` 校验，按设计降级成本地回复。属于校验口径生效，不是缺陷。

同一模型两次运行的动作分布存在波动（`我做不出来，我是不是很笨` 一次判 `hint`、一次判 `conversation`；`嗯` 一次判 `conversation`、一次判 `ask_question`）。单次结果不构成质量结论。

### 32.6 未验证项（不得计为通过）

1. **表达质量**：两个模型的回复可读性、适龄程度**未做主观评分**，只核对了动作分类与格式合规。
2. **纯净基线未入库**：探针基线（`logs/probe/`）被 Git 忽略，未纳入版本库；真实 `run.jsonl` 混有改造前数据。
3. **性能指标**：spec 4.1 的耗时指标**未实测**；探针里 187 字长输入曾踩到 8 秒预算超时并降级，属设计内行为。
4. **单轮内的稳定性**：动作分类存在 run-to-run 波动（见 32.5），**未做多次重复取均值**。
5. **长时间稳定性与配额**：连续多轮使用的成本、限流与欠费表现**未验证**。

## 33. 内容审核（华为云 Moderation，2026-12-04）

### 33.1 定位与边界

文本审核作为课堂的**第二道闸**接入，与本地教学红线正交：本地规则管「羞辱 / 能力诊断 / 直接给答案」，云端管「辱骂 / 广告 / 违禁 / 涉政 / 谐音变体」。两层互不替代，任一层不可用都能降级。

| 方向 | 命中 `review`/`block` | 审核不可达（`degraded`） |
| --- | --- | --- |
| 入站（孩子输入） | 按空消息处理，走既有中性澄清回复，不写学习证据 | **放行** |
| 出站（模型回复，仅 `mode=model`） | 换成安全转回文案，保留动作意图 | **换成预置回复，`mode=mock`** |

`review` 对儿童产品按拦截处理。未配置凭据返回 `unavailable`（调用方无动作），与 `degraded`（配了但这次失败，调用方收紧）严格分开——混为一谈会让「没配审核」变成「回复被替换」。

### 33.2 红线基线增量（已登记）

| 项 | 增量 | 说明 |
| --- | --- | --- |
| 错误码 | **零新增** | 命中不是错误：接口照常 200，只换文案并记 `tutor_safety` |
| 日志白名单 | 16+2+**5** | `safetyDirection`、`safetySuggestion`、`safetyLabels`、`safetyDegraded`、`wordLibVersion` |
| 依赖 | +1 | `huaweicloudsdkmoderation`（两份 requirements 同步，锁 `3.1.225`） |

`details[].segments` 是命中原文，在服务层丢弃，不出模块；日志不含命中片段与待检原文。`tests/test_redline_baseline_0_7_0.py`、`tests/test_redline_baseline_0_8_0.py` 按既有口径更新并注明放行理由。

### 33.3 自动化

| 项 | 结果 | 依据 |
| --- | --- | --- |
| 改动前基线 | 524 passed / Node 0 失败 | `python -m pytest tests -q`，20 个 `js_*_check.mjs` |
| 改动后 | **573 passed** / Node 0 失败 | 新增 49 项：配置矩阵 26、结论映射 14、调用点 8、锁文件 1 |
| 配置矩阵 | 全缺/部分凭证/坏区域/构造失败/缺 SDK/齐备六组合启动正常，`tutorModerationEnabled` 投影正确，凭证不进 `repr` 与响应 | `tests/test_moderation_config.py` |
| 结论映射 | `pass`/`review`/`block`、四类上游失败降级、空文本不送审、未配置无意见、命中片段不外泄、追踪 ID 与错误码留存 | `tests/test_moderation_check.py` |
| 调用点 | 入站命中→中性回复且零证据；出站命中→安全转回；出站降级→本地回复且 `mode=mock`；本地回复不送审；日志只含结论 | `tests/test_moderation_call_sites.py` |
| 前端检查 | 20 个 `js_*_check.mjs` 全过 | 新增两条 `fallbackReason` 文案分支 |

> 更正（2026-12-04，2026-12-05 再更正）：上表的脚本数当次应为 18 个，现已回到 **20 个**（`tests/js_*_check.mjs` 实际数量，见[运行说明的当前基线](run.md#当前基线)）；通过项随后续改动继续增长，当前数字统一以当前基线为准，本节保留当次记录。

### 33.4 实机联调（假凭证，验证降级链路）

用 `CMK_MODERATION_*` 假凭证起 `uvicorn` 于 `127.0.0.1:8137`：

| 检查 | 结果 |
| --- | --- |
| 启动检查 | `tutorModerationEnabled=true`（客户端构造成功；构造期不触网） |
| 一次对话回合 | HTTP 200，`mode=mock`，`action=explain`，返回教学回复 |
| 真实上游调用 | 被华为云拒绝，`category=request`，`check()` 未抛出 |
| 降级行为 | 入站放行，回合未被阻断 |
| 日志 | `{"event":"tutor_safety","safetyDirection":"inbound","safetySuggestion":"degraded","safetyLabels":"","safetyDegraded":true,"category":"request","wordLibVersion":"smoke-1"}`，无孩子原话、无命中片段 |

### 33.5 未验证项（不得计为通过）

0. **企业用户门槛**：官方文档写明「本服务仅面向企业用户开放」，需企业实名认证并走工单开通。本次交付的验收环境无企业账号，因此审核是「已实现、可验证、按需接入」，不是演示时的默认能力。
1. **真实命中未跑**：没有可用凭据，`block` 判定与误判率、`review` 阈值、自定义词库效果全部未实测。
2. **出站的命中替换未跑**：出站的**放行**路径已在 33.6 实测；**命中后替换**仍只有注入替身覆盖。
3. **延迟与计费**：单次审核延迟、每回合两次调用的成本**未实测**。
4. **音频/图像审核未接**：语音先经 SIS 转写成文本再走同一入站路径，不单独送音频；图像审核等作品分享有入口再接。
5. **词库版本靠手工对齐**：控制台词库与 `CMK_MODERATION_WORDLIB_VERSION` 无自动校验。

### 33.6 真实盘古 × 未配置审核（端到端，2026-12-04）

环境：`openpangu-2.1-pro` @ `https://api.modelarts-maas.com/v2`（MaaS，OpenAI 兼容），`CMK_MODERATION_*` 全空，服务跑的是改动后代码（源码 12:56 落盘，服务 13:05 启动）。

| 检查 | 结果 |
| --- | --- |
| 启动投影 | `tutorMode=model`、`tutorModerationEnabled=false`、`tutorMemoryEnabled=true`、`contentVersion=1.8.0` |
| 启动日志 | 一条 `moderation_disabled`，`category=incomplete_credentials`、`level=info` |
| 回合 1「为什么重复三次只走了三步？」 | `mode=mock`、`fallbackReason=invalid_response`、1452ms。模型正文带了数字但没有当前运行结果，被既有 `_classroom_counts_match` 判无效后回退本地回复——与 32.5 同一口径，**不是审核导致的** |
| 回合 2「我想先把前进放进重复里试试，这样对不对？」 | `mode=model`、`fallbackReason=null`、1500ms。回复原文「这样想很对！把「前进」放进「重复」里，就是让角色一次一次地走。放好后点运行，我们看看它一共走了几步。」**原样放行** |
| 审核调用次数 | **0**：`/diagnostics/logs?tail=40` 内没有任何 `tutor_safety` 记录 |

结论：「模型已启用、审核未配置」下出站层是纯 no-op——模型回复不被替换，也不产生任何云端调用与费用。该状态由 `tests/test_moderation_call_sites.py::test_unconfigured_moderation_does_not_touch_model_replies` 守住。

顺带记一条与本能力无关的观察：盘古在被问到带数字的问题、而工作区没有当前运行结果时，仍会在正文里写「三步」这类数字，从而触发既有的计数校验并回退本地回复。这是 32.5 已记录的既有口径，不影响审核接入，但演示时问带数字的问题会遇到。

## 34. 真实 SIS 联调状态回填（2026-12-04）

本节回填 24 章遗留的 D 类项：在真实华为云 SIS 凭证下，语音识别与语音合成均已跑通，本机 Demo 的语音能力可用。

| 项 | 结论 | 说明 |
| --- | --- | --- |
| 一句话识别 | 已跑通 | 配置 4 个 `CMK_SIS_*` 后启动检查 `tutorSpeechEnabled=true` |
| 语音合成 | 已跑通 | 回复文本与任务朗读共用 `SpeechService` 单点调用 |
| 停用与降级 | 保持 | 无凭证时仍为 503 + 打字兜底，行为未变 |
| 识别成功率 / 音质 / 时延 | 未统计 | 计数类指标未做统计，不计入通过 |
| 浏览器逐项人工验收（S1～S14） | 未执行 | 见 [手工检查表](manual-checklist.md)，仍待人工勾选 |

**口径**：本节只确认「真实凭证下可用」，不替代 24.6 的性能指标与浏览器人工验收结论。质量类结论（识别准确率、合成音质、端到端时延）仍需按 24.5 的 D 类步骤补记后，方可写入第 9.3 节的量化表述。

**待补**：联调日期、区域、各接口调用次数——用于附录 A 与正文的量化陈述。

## 35. 长方形接受嵌套写法（2026-12-04）

截图里孩子用 8 块积木画出 4×2 长方形：`重复 2 次{ 重复 4 次{前进} 右转 90 重复 2 次{前进} 右转 90 }`，舞台 12 次动作、回到 (0,0)、朝向 0°，结果卡却是黄色「做到了，还能更省力」，提示语为「两条边要分别放进两个重复积木」——正是他已经写出的写法。结论：「结果」这一档没错，「写法」这一档把等价写法判死了。

根因两处，都在判题侧，课包内容没动：

- `inspect_rectangle` 把 `nested_repeat` 直接写进否决条件（继承自正方形「单一循环」的语义），而参考解是四条边各一个重复的平铺写法；
- 生成题还有一层「动作序列 + 所在容器」比对（`practiceJudge.trace`），只认参考解那种容器，嵌套写法的容器更深，同样判不过；又因为有命名判据，提示句被去重掉，只剩一张没有提示的黄卡。

| 范围 | 本轮结果 |
| --- | --- |
| 判据 | `inspect_rectangle` 改为按执行顺序把程序摊平成「边 / 转」序列再核对：重复体只有一条边时重复次数即边长，等于 a、b、a、b 四条边各一个直角才过。平铺与嵌套摊平后是同一串记号，因此等价。新增 `not_four_edges`、`not_alternating`、`unexpected_block`、`program_too_long` 四个原因；`nested_repeat`、`loop_body_not_edge` 在长方形上不再出现。摊平先算长度再展开，多层大重复不会撑内存 |
| 生成题 | `domain.practice.structure_failures` 遇到 `programCriteria` 直接放行，由命名判据负责这一档。否则嵌套写法会落成「黄卡 + 空提示」 |
| 锚点 | `loop_id` 指向真正装着前进的那个重复：嵌套写法指内层边长循环，不再指外层「重复 2 次」 |
| 文案 | `RECTANGLE_HINT` 保持原文——现在这条写法能过。出题侧仍按「四条边各一个重复」引导，两种写法都算对，不再要求孩子重搭 |
| 结果卡 | 嵌套解：`success=true`、`structureMet=true`、`teachingNotes=[]`，绿卡「这次做到了！」；平铺解与直排解行为不变 |
| 内容版本 | 不升：课包内容未改，判题只在后端 |
| 后端自动化 | `python -m pytest tests -q`：600 项通过 |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增回归：`tests/test_rectangle.py` 七条——嵌套写法过结构、嵌套等边仍判正方形、外层重复不是 2 判不过、循环外多一块前进判不过、多层大重复不展开直接判不过、生成题嵌套解端到端达标、嵌套镜像只判路线不过而写法照旧算达标。

已知取舍：「一条边」指一个重复（重复次数即边长）。同一条边拆成两个重复（`重复 2{前进}` 接 `重复 2{前进}`）会被摊平成两条边，落在 `not_four_edges`；这是有意为之——判据看的是"边用循环表达"，不是"步数凑够"。

## 36. 正方形只判"用没用循环"、删朝向（1.9.0）

2026-12-04。起因是截图里那条「海龟最后朝右（开始的方向）」：孩子画对了还要被朝向卡一道，而方向其实早已由路线判据固定。同一轮把正方形写法档放成"有循环就算达标"，和长方形的嵌套修正对齐。

| 范围 | 本轮结果 |
| --- | --- |
| 写法判据 | `square_single_repeat` 改为：存在重复积木、重复次数大于 1、循环体（含嵌套）里前进和转弯都在。角度、尺寸、方向、顺序、是否唯一循环都不再判；`single_repeat`、`body_ok` 等字段仍计算，只用于提示与定位 |
| 三色口径 | 绿=路线对 + 真的用了循环；黄=路线对但没真的用循环（直排、`重复 1{…}` 装饰、循环里只有前进）；红=路线不对（镜像、2×2、转角写错） |
| 朝向 | 课包正方形删 `square_heading`；生成题 `derive_criteria` 对 `square_turn` / `rectangle_turn` 不反推 `heading`，走步、路口、绕石头题保留 |
| 相似题 | `square_turn` 也挂 `square_single_repeat`，与课包题同一判据；有命名判据的题不再走容器比对（沿用第 35 节的让位） |
| 提示 | 黄卡的写法提示改用题目自己的 `feedback.structureMissed`（此前正方形题落到通用兜底句，且和前端再加的一句意思重复） |
| 内容版本 | `contentVersion` 1.8.0 → 1.9.0（课包判题条件变了，前端要刷新课程） |
| 后端自动化 | `python -m pytest tests -q`：608 项通过 |
| 前端自动化 | 18 个 `tests/js_*_check.mjs` 全部通过 |

新增与改写回归：`tests/test_square_structure.py` 按新语义重写（嵌套绿、`重复 1` 黄、角度不再影响写法）；`tests/test_square_path.py` 增三条（画完再原地转仍绿、嵌套绿、`重复 1` 黄且带题目话术）；`tests/test_practice.py` 增正方形相似题的朝向与判据口径；`tests/test_rectangle.py` 增"长方形也不再判朝向"；`tests/test_teaching.py` 的 90.5° 用例改为"写法达标、舞台/路线判红"。

已知取舍：写法档不再对角度说话——循环里转角写错只会由舞台/路线档报「没回到起点」，卡片上不会再出现"转一个直角"那句；正方形与长方形的写法门槛仍不一致（正方形只要求"有循环"，长方形还要求"两条边次数不同"），这是刻意的，长方形是迁移题。

## 37. 新增“路线不符”错因（route_mismatch，2026-12-05）

起因：`square-clockwise`（顺时针画正方形）路线判据判不过，但错因一直落到 `unknown`。本轮把这个缺口收成一个独立错因码。

| 范围 | 本轮结果 |
| --- | --- |
| 错因词表 | `Pattern` 由 11 项增至 12 项，新增 `route_mismatch`；`diagnosis.classify` 在步数、容器、时机都排除了更具体原因后，路线未达标即归因 `route_mismatch`（优先级第 10 级，排在 `goal_met` 之前） |
| 教学动作 | `classroom` 新增 `route_mismatch` 话术：有转弯积木时定位到转弯块，否则用文字提示对照目标路线核对方向与每边步数；`teaching_anchor` 把锚点挂到 `turn_id` |
| 反例集 | `square-clockwise` 由 `strictPattern: false` 收紧为 `expectPattern: route_mismatch`、`strictPattern: true` |
| 后端回归 | `python -m pytest tests/test_diagnosis.py -q`：12 项通过；9 例固化反例逐例实跑全部符合预期（3 例判完成 + 6 例判不过） |
| 前端 | 不变（`pattern` 由后端透传，前端不按 pattern 分支） |
| 文档 | `api-contract` 词表 11 → 12；`known_limitations` 验证边界补 `route_mismatch`；详细方案第 4 章 M3 的“顺时针画正方形待定”改为已锁定 `route_mismatch`。方案全篇“11 项 / 9 类错因”的概念口径未动：第 6 章决策树是 P1–P11 的概念模型，与代码枚举本来就不同名，若要统一改成 12 项需连表 6-4 一起重排 |

已知取舍：`unknown` 仍保留给“路线证据缺失或其它未归因情形”；`route_mismatch` 只表示路线判据明确未通过、且没有更具体原因。

## 38. 代码窗对照快照与刷新接回本次运行（2026-12-05）

起因是第七章与实现对齐时暴露的两个缺口：只读代码窗是前端另写的一套生成逻辑，和真正执行的源码会各自漂移；运行结果只活在进程内存和页面状态里，刷新后结果卡与回放一起消失。本轮用“对照快照”和“标签页快照”分别补齐，学习档案口径不变（仍只有匿名档案与跨题观察落 SQLite）。

| 范围 | 本轮结果 |
| --- | --- |
| 代码窗 | 抽出 `frontend/js/views/codePreview.js` 作为唯一显示实现；规则与编译器一致（`event.start` 带 `pass  # 当开始`、`repeat_until` 折叠双重否定、整数浮点去掉 `.0`、重复计数跨积木组连续） |
| 对照快照 | `scripts/gen_preview_fixture.py` 用真实 `compile_program` 生成 `tests/fixtures/preview_parity.json`：19 例，覆盖全部 17 种可运行积木（含多积木组、空容器、重复执行直到的两种判断、浮点写法） |
| 两侧守护 | `tests/js_preview_parity_check.mjs` 逐字比对并检查积木覆盖；`tests/test_preview_parity.py` 保证快照不过期、覆盖不缺口、无 `not not` |
| 刷新接回 | 每次真实运行结束写 `sessionStorage`（`cmk.lastRun.v1`）；启动时按题 + 内容版本 + 积木指纹恢复结果卡、舞台、运行归属与 `workspaceId`，结果卡与海龟老师都能回放（服务端仍持有这轮运行时）；停止/崩溃不写，重新运行覆盖 |
| 结果卡回放 | `renderResult` 在 `learning.replay` 可用时直接渲染“看看怎么走的”，复用 `createReplayPlayer` 与 `renderReplay`；`main.js` 把 `showReplayFrame` 传给结果卡 |
| 后端 | 编译器输出对齐代码窗（注释、条件折叠、数字字面量），运行语义不变；未改 SQLite 表结构 |
| 前端自动化 | 20 个 `tests/js_*_check.mjs` 全部通过（新增 `js_preview_parity_check.mjs`、`js_last_run_check.mjs`；`js_project_course_check.mjs` 增加整页重开与指纹不符两个场景） |
| 后端回归 | `python -m pytest tests -q`：收集 626 项；本机缺 `huaweicloudsdksis`，616 通过、4 跳过、6 项 SIS 用例失败；装齐依赖时 622 通过、4 跳过 |
| 文档 | 详细方案 v8 第 7 章按实现重写；`architecture`、`run`、`known_limitations`、`README`、`manual-checklist` 同步 |

新增与改写回归：`tests/js_preview_parity_check.mjs`（19 例逐字比对 + 17 种积木覆盖）；`tests/test_preview_parity.py`（快照新鲜度、覆盖、无双重否定）；`tests/js_last_run_check.mjs`（快照存取与畸形拒绝、结果卡回放入口与分步）；`tests/js_project_course_check.mjs` 增加“刷新接回”“积木改了不接回”两条整页场景，并把“否则”的代码窗断言改为含 `pass` 的真实源码。

已知取舍：代码窗仍是两套实现（浏览器要同步刷新，不能每次按键等一次网络请求），靠对照快照守住一致性；新增可运行积木必须补案例，否则 Node 与 pytest 都会失败。刷新接回只在同一标签页内有效，不跨标签页、不跨服务重启；服务重启后海龟老师不再引用旧运行，但结果卡上的本地回放仍可用。

## 39. 环境变量模型覆盖与出题文本审核（2026-12-05）

| 范围 | 本轮结果 |
| --- | --- |
| 模型来源 | 新增 `source=env`：`CMK_MODEL_BASE_URL` / `CMK_MODEL_NAME` / `CMK_MODEL_API_KEY` 三项齐全且合法时接管，优先于网页配置；网页表单只读，测试 / 启用 / 停用接口返回 403 `FORBIDDEN` |
| 配置校验 | 复用网页保存的地址、模型与密钥校验；半套或非法值整组忽略，回落网页配置或演示模式，启动日志记 `model_env_ignored`（`incomplete` / `invalid`） |
| 出题审核 | 模型提案的题面、目标、提示、反馈与舞台元素名合成一段送审；命中或 `degraded` 时整题丢弃、本地生成器接手，写 `practice_moderation`（`blocked` / `unavailable`）；未配置审核时行为不变 |
| 前端 | `frontend/js/ux/modelConfigState.js` 增 `env` 来源与文案；`modelConfig.js` 在环境变量接管时禁用表单，并显示「由环境变量提供，网页不可修改」 |
| 后端回归 | `python -m pytest tests -q`：625 通过、4 跳过；本机缺 `huaweicloudsdksis`，6 项 SIS 用例沿用既有失败 |
| 前端自动化 | 20 个 `tests/js_*_check.mjs` 全部通过 |

已知取舍：环境变量在进程启动时读取，改动需重启；生效时网页配置只读，现场改模型要先停进程。出题审核放在编译之后、验题之前，命中时不再为不可用的题跑 Worker。

## 40. 标签页隔离、赋值拦截与台账对齐（2026-12-05）

本轮处理四件互不相关但都会影响"能不能放心用"的事：标签页互相踩、AST 二次白名单漏掉赋值、过长程序的提示看不懂、仓库台账与实测数字对不上。

| 范围 | 本轮结果 |
| --- | --- |
| 标签页隔离 | 新增 `X-CMK-Tab-Id` 请求头（事件流用 `?tab=` 查询参数，前端 `js/util/tabId.js` 生成 `tab-<32 位十六进制>` 存 `sessionStorage`）。会话拆成两轴：档案决定 SQLite 写谁，标签页决定运行槽、教学状态与会话证据归谁；同一标签页第二个运行仍 `RUN_IN_PROGRESS`，不同标签页可各跑一个 |
| 并发上限 | 新增 `MAX_CONCURRENT_RUNS = 2`：整机同时最多两个 Worker，超出的运行返回 `RUN_IN_PROGRESS`。多标签页也因此不会把老旧机房终端拖垮 |
| 归属校验 | `GET /runs/{id}`、`/events`、`/cancel`、`/step` 增加会话槽比对：别的标签页拿到 `RUN_NOT_FOUND`；不带标签页的旧路径行为不变（共享会话单槽） |
| 赋值拦截 | `REJECTED_NODE_TYPES` 增 `Assign` / `AugAssign` / `AnnAssign` / `NamedExpr`。编译器从不产出赋值，这层本来就是二次防线，堵的是"伪造编译产物直接写 `stage.x`/`stage.moves` 伪造终态" |
| 报错优先级 | 赋值是外层节点，先报会盖掉里面的 `lambda`/推导式，因此放到违规列表末尾再报：具体原因仍然优先，纯赋值仍只有一条 |
| 提示文案 | 顺序链超过 JSON 层级上限的提示由「文件层级太深啦」改为「积木接得太长啦」；32 层 JSON 层级上限（约 33 块直排）本身不变，另见 `known_limitations` |
| 后端回归 | `python -m pytest tests -q`：收集 **677** 项，677 通过、0 跳过（本机 `.venv` 3.12.9 已装齐 `huaweicloudsdksis` 与 `huaweicloudsdkmoderation`） |
| 前端自动化 | 20 个 `tests/js_*_check.mjs` 全部通过（`js_static_check` 覆盖新增的 `js/util/tabId.js`） |
| 一并跑 | 新增 `scripts/ci_check.cmd`：先 pytest 再逐个 Node 脚本，退出码 0 即全绿 |
| 台账对齐 | `README` 目录表补上实际存在的 `offline/`、`.security/` 与归档后的效果图，并把 `mockups/` 整体移进 `docs/archive/mockups`；`architecture` 与 `known_limitations` 的"三道任务"改为四道；新增 `docs/offline-bundle.md` 说明离线包来源与重建方式；删掉 `schemas/course.v1.json` 里实现不读的 `demoSolution` 键（`stageView` 保留，它是旧课包兼容位） |

新增与改写回归：`tests/test_tab_isolation.py`（6 项：档案共用而教学状态隔离、非法 id 退化为共享会话、`?tab=` 与请求头等价、每标签页一个运行槽且受整机上限约束、跨标签页读不到运行、事件流 `?tab=` 能订阅到自己的运行）；`tests/test_policy.py` 增赋值节点正反例与"课包初始画布仍全部通过白名单"；`tests/test_program.py` 增长直排链的文案断言。

已知取舍：标签页 id 只用于区分内存态，**不承担鉴权**（同源随机值，不带任何身份信息）；同一标签页刷新会保留 id（存在 `sessionStorage`），隐私模式下刷新换新 id，但不会串到别的标签页。不用 cookie 是因为 cookie 全站共享，后开的标签页会把先开的覆盖掉。进程内会话槽上限 32 个标签页，超出按最久未用淘汰。

[运行说明](run.md) · [能力矩阵](matrix.md)
