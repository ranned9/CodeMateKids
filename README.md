# 拾阶（CodeMateKids）

**拾阶**，取“拾级而上”之意：海龟一步一步走，提示一级一级加。工程代号仍为 CodeMateKids。

面向小学三年级及以上儿童的 **AI 少儿编程教学平台**（Windows Demo）。孩子在自研积木工作区搭积木、运行和修改。受约束的 Python 3.12 运行器返回结果，辅导界面用分层提示引导下一步。

> 默认课包内容版本为 `1.9.0`，依次包含走四步、画正方形、「路口转弯」和「绕过石头」。应用版本标识为 `0.1.0`，默认使用本地 `mock` 演示回复。

## 主要特性

- **积木可视化编程**。拖放或点击添加积木，在循环和条件分支中插入动作。重复次数和转角可直接编辑；「左转」「右转」分别向左、向右转，各自最多 180 度；「面向方向」按 0–360 度直接摆好朝向（右边是 0 度）。转角菜单提供常用角度。
- **受约束运行器**：Python 3.12 + 白名单 API，限制墙钟时间、内存、输出字节与递归深度，结构化结果回传给教学模块。
- **分层教学辅导**：根据本轮观察区分重复次数、动作位置和前进步长。提示可定位积木或回放运行，让孩子改一处后重新运行。
- **内容审核（可选）**。孩子输入和模型回复各过一道华为云 Moderation 文本审核，与本地教学红线正交：本地管羞辱、能力诊断和直接给答案，云端管辱骂、广告、违禁与谐音变体。入站命中按空消息处理，出站命中换成安全转回；审核连不上时入站放行、出站退回预置回复。模型出的相似题也先审后发，命中或审核不可信就整题丢弃、改由本地生成器出题。未配置 `CMK_MODERATION_*` 时课堂行为与没有这一层完全一致。[运行说明](docs/run.md#内容审核) · [接口契约](docs/api-contract.md#13-内容审核可选能力)
- **循环与分支练习**。「走四步」把前进放进重复积木作为教学目标：直排四次也**算完成**，但会留下「试试循环」的提示；画正方形先看路线（镜像、尺寸不对判红），再看有没有真的用上循环（嵌套、整圈拆成两个重复都算，直排和「重复 1」装饰算黄）；路口练习检查终点、转弯时机与次数。判题分两档：**结果做到没有**（舞台终态与路线拐点）与**写法够不够省力**（循环/分支），后者只提示、不挡完成。
- **可配置课包**。课包声明任务链接、舞台目标、结构条件、执行条件、命名判据（正方形/长方形）和分层提示，结构条件与执行条件共用积木与容器词表。设置 `CMK_COURSE_DIR` 后重启服务即可载入指定课包。[课包扩展说明](docs/architecture.md#如何扩展)
- **相似题**。做完当前题后「出一道相似题」才能按：模型（或本地生成器）给出题面、目标和一份参考解，后端用真实运行器跑参考解反推判题条件，并派生错误写法确认这道题判得出对错，通过的题才进入课堂。走步题可到 20 步，正方形来源还会出**长方形**。出题只看两件事——这道题做完了、新题跟这一串题都不一样；画布另走草稿保留，切题时恢复，所以出新题不会清空积木。新题直接顶替当前题目位、不新增标签；切到别的题时它留在原位，只有「返回原题」或直接打开原题才丢弃。成绩不进学习档案。[接口契约](docs/api-contract.md#12-临时练习生成题)
- **学习记录**。课堂总结使用本次会话的证据，学习观察写进本机默认档案（`本机学生`）的 SQLite；改动随时存成浏览器草稿，切题或重新打开都能接着搭；工作台只服务一个学生，不做档案切换。
- **代码对照**。只读 Python 代码窗与真正执行的源码逐字一致；对照快照由真实编译器生成。改动 `backend/runner/compiler.py` 的编译输出时，必须同步改 `frontend/js/views/codePreview.js`（两边各有一套等价实现），再重跑 `scripts/gen_preview_fixture.py` 刷新 `tests/fixtures/preview_parity.json`。
- **刷新接回**。刚跑完的一次结果留在当前标签页，刷新后结果卡、舞台和回放还在；快照不写学习档案，改过积木就不再恢复。
- **本机运行**。启动脚本监听回环地址，脱敏日志只保留白名单字段。模型在网页里配置，也可用 `CMK_MODEL_*` 环境变量整体覆盖；测试通过后会把配置和凭据保存在本机。模型不可用时回退到演示回复。[数据位置与模型配置](docs/run.md)

## 目录结构

| 路径 | 说明 |
|---|---|
| `backend/` | FastAPI 服务：`api/` 路由、`domain/` 程序模型与题目规格、`runner/` 受限运行器、`service/` 课程、校验与出题验题、`infra/` 配置与日志 |
| `frontend/` | 原生 JS 与 Canvas。`js/main.js` 装配页面，`js/workflows/` 管理工作区切换和作品读写，`js/editor/` 实现积木结构与拖放，`js/ux/` 和 `js/views/` 管理界面 |
| `content/demo-loop/` | 默认课包（任务、判题和展示配置、积木清单）；`content/admission-baseline.json` 是课包准入基线 |
| `schemas/` | 积木、课程、程序、运行协议与能力矩阵 JSON Schema |
| `tests/` | pytest 后端测试、Node 前端纯逻辑检查（`js_*_check.mjs`）与课包反例夹具 |
| `scripts/` | 环境与离线安装、课包准入、云服务探针、文档生成、回归与浸泡自检、出题基准、Demo 启动 |
| `docs/` | 当前架构、接口契约、运行说明、验收记录、能力矩阵、已知限制与离线包说明 |
| `harmony/` | HarmonyOS / ArkTS 示例，用 DevEco Studio 单独验证，不是 Demo 运行依赖 |
| `offline/` | Windows 离线依赖包（wheels + manifest，约 16 MB，不入库），由 `scripts/offline_env.py` 生成，见 [离线包说明](docs/offline-bundle.md) |
| `.security/` | 仓库级扫描配置 |
| `docs/archive/` | 开发基线、项目计划、UI/UX 方案、界面效果图与历史设计稿（归档，非当前口径） |

## 快速开始

要求：Windows 10/11 64 位 + **Python 3.12**（精确主次版本）。

```powershell
python -m pip install -r requirements.lock.txt
.\run_demo.cmd
```

然后打开 <http://127.0.0.1:8000> 开始学习。

虚拟环境、手动换端口、模型配置和排错见 [运行说明](docs/run.md)。

## 测试

两条命令覆盖全部回归；`scripts\ci_check.cmd` 就是把它们串起来，接 CI 或做提交前自检都跑这一条：

```powershell
.\scripts\ci_check.cmd
```

等价的手工写法：

```powershell
python -m pytest tests -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
foreach ($check in Get-ChildItem -LiteralPath tests -Filter 'js_*_check.mjs' | Sort-Object Name) {
    node $check.FullName
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

完整的检查项清单、单端口冒烟与常见启动失败处置见 [docs/run.md](docs/run.md)。

## 文档导航

- **维护与扩展**　[当前架构和扩展入口](docs/architecture.md) · [接口契约](docs/api-contract.md) · [Python 能力矩阵](docs/matrix.md)
- **运行与验证**　[运行与排错](docs/run.md) · [演示脚本](docs/demo-script.md) · [验收记录](docs/acceptance.md) · [手工检查表](docs/manual-checklist.md) · [已知限制](docs/known_limitations.md)
- **历史资料**　[归档说明与索引](docs/archive/README.md) —— 初版项目计划与开发基线、UI/UX 方案、AI 功能分版本设计、缺陷审查记录。[分版本设计任务](.codeartsdoer/specs/kids_coding_demo/) 只存在于 IDE 本地目录，不入库。
- **鸿蒙示例**　[工程说明与构建状态](harmony/README.md)

## 范围与限制

当前交付面向本机单人练习：学习档案固定是一份（`本机学生`），工作台不做档案切换；同一个浏览器里的两个标签页各有自己的运行槽与教学状态（靠随机 `X-CMK-Tab-Id` 区分，`运行槽` 整机同时最多 2 个），但写的是同一份学习观察。课堂总结的范围是本次会话。Python 支持范围以演示积木和能力矩阵为准。[已知限制](docs/known_limitations.md)
