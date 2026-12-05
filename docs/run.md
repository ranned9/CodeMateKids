# Windows Demo 运行说明

在 Windows 10 或 11 的 64 位环境使用 Python 3.12。默认使用本地 `mock` 辅导，启动和练习可离线进行。 [实现架构](architecture.md)

## 环境准备和启动

在仓库根目录运行。新环境使用锁定依赖安装。

```powershell
python --version
python -m pip install -r requirements.lock.txt
.\run_demo.cmd
```

也可以执行 `.\scripts\bootstrap_env.cmd`，由脚本创建 `.venv` 并安装锁定依赖。随后在命令提示符执行 `.venv\Scripts\activate.bat`，或在 PowerShell 中直接使用 `.\.venv\Scripts\python.exe`。 [初始化脚本](../scripts/bootstrap_env.cmd)

打开 [本机课堂](http://127.0.0.1:8000)。如需换端口，手动启动并使用相同端口访问。

```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8011
```

`run_demo.cmd` 会运行环境预检，`0` 表示通过，`1` 表示 Python 版本不符，`2` 表示缺少依赖。课堂「系统信息」可查看 Worker 实测版本、课程和积木定义版本、辅导模式与各项检查。处于受限状态时，运行能力取决于 `runCapability` 及当前任务。点击「重新检查」可刷新报告。 [启动和运行契约](api-contract.md)

`run_demo.cmd` 只保留 ASCII，中文提示由 [scripts/run_demo.py](../scripts/run_demo.py) 打印；[.gitattributes](../.gitattributes) 与 [.editorconfig](../.editorconfig) 把 `.cmd` 行尾固定为 CRLF。原因：cmd.exe 在 LF/混合行尾下遇到中文会把一行切成两段，把注释或 echo 的后半截当成命令执行。

## 常用配置

在启动服务的终端设置环境变量。手动运行 Uvicorn 时，监听地址与端口以命令行的 `--host` 和 `--port` 为准。Demo 仅在本机回环地址使用。 [配置代码](../backend/infra/config.py)

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `CMK_HOST`、`CMK_PORT` | `127.0.0.1`、`8000` | Demo 默认运行地址与端口 |
| `CMK_RUN_WALL_MS` | `3000` | 单次运行墙钟上限 |
| `CMK_RUN_MEMORY_MB` | `128` | 运行进程内存上限 |
| `CMK_RUN_OUTPUT_BYTES` | `16384` | 可见输出字节上限 |
| `CMK_RUN_RECURSION_DEPTH` | `200` | 执行递归深度上限 |
| `CMK_TUTOR_TIMEOUT_MS` | `8000` | 辅导模型单次调用超时 |
| `CMK_MODEL_BASE_URL`、`CMK_MODEL_NAME`、`CMK_MODEL_API_KEY` | 空 | 部署期模型覆盖；三项齐全才生效，优先于网页配置，网页随即只读。地址写到 `/v1` 或 `/v2`，不要带 `/chat/completions` |
| `CMK_COURSE_DIR`、`CMK_LOG_DIR` | `content/demo-loop`、`logs` | 课程包和脱敏日志目录 |
| `CMK_LEARNING_DB_PATH` | `data/learning.sqlite3` | 本机学生档案和结构化学习观察 |
| `CMK_PRACTICE_ENABLED` | `1` | 设为 `0` 关闭临时练习出题，接口返回 `PRACTICE_UNAVAILABLE` |
| `CMK_PRACTICE_TIMEOUT_MS` | `10000` | 出题时模型提案的调用预算；验题另有时长上限，超时即不发布 |
| `CMK_SIS_REGION` | `cn-north-4` | 华为云 SIS 区域，也支持 `cn-east-3`；其他区域视为不支持 |
| `CMK_SIS_PROJECT_ID` | 空 | 已开通 SIS 的区域项目 ID |
| `CMK_SIS_AK` | 空 | SIS 访问密钥 ID |
| `CMK_SIS_SK` | 空 | SIS 访问密钥（进程内使用；按下方说明写进 `logs\sis.env.local` 时为明文落盘） |
| `CMK_SIS_TTS_VOICE` | `chinese_huaxiaorui_common` | 可选。任务和老师回复使用「华小蕊」精品音色，设为 `chinese_xiaoyan_common` 可切回普通音色「小燕」 |
| `CMK_MODERATION_REGION` | `cn-north-4` | 内容审核区域，另支持 `cn-east-3`、`cn-north-1`、`cn-southwest-2`、`ap-southeast-3` |
| `CMK_MODERATION_PROJECT_ID` | 空 | 已开通内容审核的区域项目 ID |
| `CMK_MODERATION_AK` | 空 | 内容审核访问密钥 ID |
| `CMK_MODERATION_SK` | 空 | 内容审核访问密钥（进程内使用；按下方说明写进 `logs\sis.env.local` 时为明文落盘） |
| `CMK_MODERATION_GLOSSARY` | 空 | 可选。黑名单词库名称，逗号分隔，放课堂红线词 |
| `CMK_MODERATION_WHITE_GLOSSARY` | 空 | 可选。白名单词库名称，逗号分隔，放过「海龟」「路口」等课程术语 |
| `CMK_MODERATION_WORDLIB_VERSION` | 空 | 可选。词库版本标记，写进审核日志的 `wordLibVersion` |

项目 ID、AK、SK 均配置后才启用语音。区域默认为北京四。语音停用时 Demo 正常启动，学生照常打字聊天。更改配置后重启服务即可生效。AK/SK 通过后端环境变量传入。 [语音对话开发文档](archive/CodeMateKids_AI老师语音对话开发文档.md)

不想每次新开终端都重设变量时，把值写进 `logs\sis.env.local`（`logs/` 已被 Git 忽略）。这个文件会注入其中出现的**所有** `CMK_*` 变量，语音与内容审核共用一份。`run_demo.cmd` 启动时会自动读取它，语音与审核因此常开；文件不存在或值不全时按无语音、无审核启动，不会拦住课堂。模板见 `scripts\sis.env.example`，值不要加引号或空格。**注意：该文件与 `logs\model-config.local.json` 都是明文密钥，只放演示机；整包拷贝、压缩或录屏都会带走它们，泄露后需在华为云控制台轮换。**

```powershell
Copy-Item scripts\sis.env.example logs\sis.env.local
# 编辑 logs\sis.env.local 填入真值，然后照常启动
.\run_demo.cmd
```

启动前可先自检；`--probe` 会真实合成一次并保存到 `logs\sis-probe.mp3`（会计费）。

```powershell
python scripts\check_sis.py
python scripts\check_sis.py --probe
```

语音不可用时，启动日志 `logs\run.jsonl` 会记一条 `speech_disabled`，`category` 是停用原因（缺凭证、区域不支持或客户端初始化失败）；识别/合成失败会记 `cloudErrorCode`（SIS 错误码，如 `SIS.0411`）与云端请求 ID。排障先看这两项，再跑 `check_sis.py`。

## AI 老师语音对话

「AI 小老师」输入框右侧有「听写」麦克风和「语音对话」波形。点击开始录音，再点结束，也可以按住说话、松手转写。听写支持 `Alt+Shift+D`。转写结果可以先编辑再发送，使用「语音对话」发出的提问会自动尝试播报老师回复，听写和打字的回复可手动播放。 [语音对话开发文档](archive/CodeMateKids_AI老师语音对话开发文档.md)

- 使用前在启动终端配置 SIS 凭证和区域并重启。启动检查中 `tutorSpeechEnabled` 为 `true` 后，可以录音并试听回复。
- 精品音色按每 50 字符计一次合成，普通音色按每 100 字符计一次。 [华为云合成参数与计费](https://support.huaweicloud.com/api-sis/sis_03_0111.html)
- 开始录音时，界面会提示录音结束后发往华为云转写。每次最多录 15 秒，录音结束后释放麦克风，服务端在内存中处理音频。
- 转写文字需学生确认后才发送，发送路径与打字完全一致。识别或播放失败时可以随时改用打字。
- 浏览器需要支持麦克风采集（`getUserMedia`）与 WebM/Opus 录音（Chrome、Edge 当前版本）。SIS 或浏览器录音不可用时，两个语音按钮保持可见并置灰，点击可查看原因，文字聊天照常使用。

### 网页接入真实模型

在回环地址打开 Demo，进入「系统信息 → 模型接入」。输入服务商给出的 HTTPS API 基础地址、模型名和 API 密钥。后端会拼接 `/chat/completions`：课堂回复不发送 `response_format`，按模型主机选择 `max_tokens` 或 `max_completion_tokens`。 [Chat Completions 接口文档](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

使用 DeepSeek 官方服务时，基础地址填 `https://api.deepseek.com`，模型名可填 `deepseek-flash`。适配器为官方域名使用 `max_tokens` 并关闭思考模式。当本地 DNS 只返回代理虚拟地址时，项目通过 Cloudflare 公共 DNS 查找 IPv4 公网地址，再按原域名验证 TLS 证书。 [DeepSeek 官方接入](https://api-docs.deepseek.com/) · [DeepSeek 请求参数](https://api-docs.deepseek.com/api/create-chat-completion/)

使用华为云 MaaS（大模型即服务平台）时，基础地址填 `https://api.modelarts-maas.com/openai/v1`，模型名填控制台「调用说明」里给出的值，密钥填在 MaaS 创建的 API Key。地址只写到 `/v1`，后端会自己拼 `/chat/completions`；写全了反而会被拒。适配器为 `*.modelarts-maas.com` 使用标准 `max_tokens`，不加 `thinking` 参数。分区域主机（例如 `api-ap-southeast-1.modelarts-maas.com`）同样识别。 [MaaS 模型即服务](https://www.huaweicloud.com/product/modelarts/studio.html) · [OpenAI 兼容接口说明](https://support.huaweicloud.com/intl/zh-cn/bulletin-maas/MaaS模型即服务 服务公告-pdf.pdf#1#1#1)

更换服务商时先改地址、再改模型名，一次只动一项：连接测试能过、课堂回复显示「真实模型」，才算换成功。只看配置页的「真实模型已启用」不够，那一项只反映本机配置。

点「测试连接」，通过后点「启用模型」。连接测试验证模型返回可解析的 JSON，课堂回复另外核对事实及教学动作。连接测试刻意不发 `response_format`，与课堂回复走同一种请求形态，避免出现「探测能过、课堂却不能过」或反过来的情况。进入「让角色走四步」，用重复积木让角色前进两次并运行，再点轻提示。该条回复应显示「真实模型」，并引用本次运行的事实。

### 看模型到底有没有生效

模型命中率与降级原因不显示在课堂界面上，避免干扰学生。它们记在脱敏日志里，用离线脚本读：

```powershell
python scripts\model_probe_report.py                    # 统计 logs\run.jsonl
python scripts\model_probe_report.py --log-dir logs\probe --json
```

报表只读日志、不写日志目录，也不在课堂请求路径上，学生上课时可以另开一个终端运行。`mock` / `unconfigured` 表示这一轮根本没问模型（社交寒暄、本地教学回复直接命中），不计入命中率分母；其余取值都是「问了模型但降级」。

换模型前先跑一次基线，换完再跑一次，两次的差别才是模型带来的差别。每次给不同的 `--label`，日志和学习档案库会各自落在 `logs\probe\<label>\`，互不掺杂：

```powershell
python scripts\run_model_probe.py --no-model --label baseline-mock
python scripts\run_model_probe.py --label deepseek-maas
python scripts\run_model_probe.py --label pangu-maas
python scripts\model_probe_report.py --log-dir logs\probe\deepseek-maas
```

**每次运行必须换 `--label`**。共用一个日志目录会让两次结果混在一起；共用一份学习档案库更糟——上一轮的教学取向会写进下一轮的提示词，两次对比就不干净了。`--label` 只允许字母、数字、下划线和连字符。

基线探测不碰真实的课堂日志和学习档案：日志在 `logs\probe\<label>\run.jsonl`，档案库在同一个目录下的 `probe.sqlite3`。没有凭据时 `--no-model` 直接跑演示回复基线。真实模型那次要设 `CMK_PROBE_BASE_URL`、`CMK_PROBE_MODEL`、`CMK_PROBE_API_KEY` 三个环境变量；没设或模型没启用成功时，脚本会在结尾说明，并退化成演示回复基线。

「测试连接」通过后，地址、模型名和密钥自动保存到 `logs/model-config.local.json`，网页提示「密钥已保存」。即使还没点「启用模型」，重启后也能直接启用。已启用的模型会在重启后继续使用，切回「使用演示回复」也会保留配置。同一 API 地址重新测试时，密钥栏可留空以复用已保存的密钥。该文件存的是明文，Git 已忽略。使用 `CMK_LOG_DIR` 时，文件位于指定目录中。

不想在网页里配置模型时，也可以在启动前设置 `CMK_MODEL_BASE_URL`、`CMK_MODEL_NAME`、`CMK_MODEL_API_KEY`。三项齐全且地址、密钥合法时才生效：它优先于网页配置，网页表单转为只读，系统信息显示「由环境变量提供」；三项缺一或地址非法时整组忽略，回落网页配置或演示模式，启动日志记一条 `model_env_ignored`（`category` 为 `incomplete` / `invalid`）。环境变量在进程启动时读取，改动后需重启。

## 内容审核

华为云 Moderation 的文本审核是课堂的**第二道闸**，不是教学红线。羞辱、能力诊断、直接给答案由 `backend/tutor/guard.py` 与课堂规则负责；谐音脏话、广告链接、违禁与涉政由云端补。两层独立，任一层不可用都能降级。 [接口契约](api-contract.md#13-内容审核可选能力)

- **入站**：孩子打字或语音转写后的文本，紧接本地输入过滤之后送审。命中（`review`/`block`）按空消息处理，走既有的中性澄清回复，不写学习证据。
- **出站**：只审模型来源的回复。命中换成安全转回文案，转回当前任务；课包生成的本机回复不送审。
- **出题文本**：模型生成的相似题题面、提示与反馈先审后发；命中或审核不可信时整题丢弃，改由本地生成器出题，并记一条 `practice_moderation`（`category` 为 `blocked` / `unavailable`）。未配置审核时行为与没有这一层一致。
- **降级方向相反**：审核连不上时，入站**放行**（本地规则已过滤、原文不落库，拦住会破坏离线可用），出站**换成预置回复**（不采用未审内容）。
- **不新增错误码**：命中不是错误，接口照常 200，只换文案并记一条 `tutor_safety`。前端「回复详情」按 `fallbackReason` 显示原因，同时 `mode` 为 `mock` 表示这条不是模型说的。
- **词库建议**：黑名单放「你太笨」「已掌握」「直接给你答案」这类课堂红线词；白名单放「海龟」「路口」「石头」「转弯」，避免通用审核把课程术语误判。词库在控制台配置，`CMK_MODERATION_WORDLIB_VERSION` 只负责把版本记进日志。

配好 4 个 `CMK_MODERATION_*`（区域 + 项目 ID + AK + SK）后重启，启动检查 `tutorModerationEnabled` 为 `true`，启动日志不再出现 `moderation_disabled`。未配置时审核整体停用，课堂行为与没有这一层完全一致。

**开通前提**：官方文档写明「本服务仅面向企业用户开放」，需要企业实名认证的华为云账号，个人实名账号可能开不了。开通走工单：内容审核控制台 → 「总览」→ 「申请开通服务」→ 问题类型选「服务开通」→ 输入「申请开通内容审核服务」→ 「未解决，提交工单」→ 等客服审核。计费按月累计，**每月前 1000 次调用免费**，超出后 0.3 元/千次。 [开通服务步骤说明](https://support.huaweicloud.com/qs-moderation/moderation_07_0008.md) · [计费项](https://support.huaweicloud.com/price-moderation/moderation_09_0002.html)

配好先自检，`--probe` 会真实审两条固定句子（会计费）：一条课程术语、一条辱骂类，用来确认术语不被误判、辱骂真能拦下，并给出单次耗时。

```powershell
python scripts\check_moderation.py            # 只验凭证与客户端，不触网
python scripts\check_moderation.py --probe    # 真实审核两条固定句子
python scripts\check_moderation.py --probe --text "你写的句子"   # 只审这一句
```

失败时脚本会打 `errorCode`：`APIG.0602` 多为项目 ID 不对或服务未在该区域开通，401/403 多为子用户未授权，429 为限流。

审核日志只记结论：`safetySuggestion`、`safetyLabels`、`safetyDegraded`、`category`、`wordLibVersion`，**不含命中片段，也不含孩子的原话**。命中片段（SDK 的 `details[].segments`）本身就是原文，在服务层就丢弃了。

`CMK_MODERATION_REGION` 支持 `cn-north-4`、`cn-east-3`、`cn-north-1`、`cn-southwest-2`、`ap-southeast-3`；其他区域按 `region_unsupported` 停用，不静默回退。 [内容审核 API 参考](https://support.huaweicloud.com/api-moderation/moderation_04_0003.html) · [自定义词库](https://support.huaweicloud.com/usermanual-moderation/moderation_02_0114.html)

## 切换课包

在启动终端设置 `$env:CMK_COURSE_DIR = "content/你的课包目录"`，再运行 `.\run_demo.cmd`。每个服务进程同时使用一个课包。工作台读取课包的实际 ID 和入口任务，已有作品按照自身的 `courseRef` 匹配当前课包。[课包扩展说明](architecture.md#如何扩展)

## 本机数据位置

| 数据 | 位置与恢复方式 |
|---|---|
| 导出的作品 | 浏览器下载的 JSON，可通过「打开作品」载入 |
| 课堂草稿 | 同一浏览器和站点地址的本地存储。回到同一任务时可恢复 |
| 最近一次运行快照 | 当前标签页的 `sessionStorage`（键 `cmk.lastRun.v1`）。刷新后题、内容版本与积木指纹都对得上时，恢复结果卡、舞台和回放；关标签页即失效，不写 SQLite，判题仍以服务端这次会话为准 |
| 会话小结和当前运行 | 后端进程内存。重启后从新会话开始 |
| 本机学生档案与学习观察 | `CMK_LEARNING_DB_PATH` 指定的 SQLite 文件。启动时自动建立并复用一条本机默认档案（`本机学生`），运行观察写进这条档案；删掉文件即清空记忆：运行中删掉也会在下一次写入时自动重建表结构，退出后删更稳妥 |
| 跨题教学取向 | 由上面的观察推导（先核对次数 / 先自己试 / 先给机会独立完成）。存储不可用时启动检查 `tutorMemoryEnabled=false`，课堂照常 |
| 网页模型配置 | 日志目录的 `model-config.local.json`，包括连接测试成功后保存的凭据 |
| 基线探测数据 | `logs\probe\<label>\` 下的 `run.jsonl`、`baseline.json` 与 `probe.sqlite3`。与课堂数据物理分开，删掉目录即重置该次基线 |

要清理本机档案与网页模型配置，先退出服务，再按需备份和移除相应文件。浏览器数据可在浏览器中按站点清理。开发诊断和积木支持范围详见以下入口。[本机日志接口](http://127.0.0.1:8000/api/v1/diagnostics/logs?tail=20) · [能力矩阵](matrix.md)

## 测试与验收

Python 测试覆盖 API、作品兼容性和真实 Worker。前端检查使用 Node.js 运行，以下脚本会自动包含新增的 `js_*_check.mjs`。

```powershell
python -m pytest tests -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

foreach ($check in Get-ChildItem -LiteralPath tests -Filter 'js_*_check.mjs' | Sort-Object Name) {
    node $check.FullName
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

本机冒烟检查可使用独立端口 `8011`。访问课堂首页，确认「系统信息」中运行小助手可用、当前内容版本与课程包一致，再走一遍编辑、运行、保存、打开。课堂页和静态资产以 `Cache-Control: no-store` 返回。尺寸、拖放、焦点及异常流程按[浏览器检查表](manual-checklist.md)验证，历次结论见[验收记录](acceptance.md)。

两个可选的补强检查（都在仓库根目录，用启动 Demo 的同一个 Python 3.12）：

```powershell
python scripts/check_offline.py      # 进程级断网：拒绝全部非回环外连，跑课堂主流程
python scripts/soak.py --minutes 60  # 长时浸泡：真实 HTTP + SSE 循环主流程，输出时延与 RSS
```

`check_offline.py` 退出码为 0 表示主流程在无外连条件下全部通过；`soak.py` 结束时打印 JSON 摘要（轮数、失败、p50/p95、RSS 起止与峰值），失败轮会列在 `failures` 里。

### 当前基线

全量回归的“当前数字”只记在这里：其他章节与对外材料引用本节，不再各自手写一套。改动代码或依赖后重跑并更新下表。

| 项 | 命令 | 当前结果 |
|---|---|---|
| 后端回归 | `python -m pytest tests -q` | 收集 677 项；本机 `.venv`（3.12.9，装齐 `requirements.lock.txt`）677 项全部通过、0 跳过（2026-12-05，含标签页隔离 6 项） |
| 前端断言 | `foreach ($check in Get-ChildItem -LiteralPath tests -Filter 'js_*_check.mjs') { node $check.FullName }` | 20 个脚本全部通过 |
| 一并跑 | `scripts\ci_check.cmd` | 上面两条串起来执行，退出码 0 表示全部通过 |

- 测试要用 `run_demo.cmd` 的同一个 Python 执行（PATH 上的 3.12，已按 `requirements.lock.txt` 装齐依赖）。换用编辑器或 IDE 自带的解释器时，若它没装 `huaweicloudsdksis`，`tests/test_speech_config.py`、`tests/test_speech_recognize.py` 里会有 6 项因 `ModuleNotFoundError` 失败；若没装 `huaweicloudsdkmoderation`，`tests/test_moderation_config.py` 的 4 项会按 `importorskip` 跳过。两种情况都是解释器选错，不是代码缺陷。
- 数字随代码失效。引用时写明“截至某次提交”，不要沿用旧的通过项与耗时。
- 只读代码窗的对照快照由 `scripts/gen_preview_fixture.py` 从真实编译器生成（`tests/fixtures/preview_parity.json`，19 例覆盖 17 种可运行积木）。有意改编译输出后先重跑该脚本，否则 `tests/test_preview_parity.py` 会失败；只改 `views/codePreview.js` 而不改编译器时，`tests/js_preview_parity_check.mjs` 会失败。

## 排错

| 现象 | 处理 |
| --- | --- |
| Python 版本或依赖错误 | 用 `python --version`、`python scripts/check_env.py` 确认当前解释器及依赖 |
| 端口占用 | 更换回环监听端口，沿用相同端口访问网页 |
| Worker 检查失败 | 查看系统信息并重新检查，确认 Python 可创建子进程 |
| 课程加载失败 | 检查课程目录的 JSON 文件是否齐全，确认积木定义和课程引用匹配 |
| 样式或脚本 404 | 确认从仓库根目录启动，且 `frontend/` 完整 |
| 模型回复回到演示模式 | 查看环境变量和系统信息。凭据缺失或模型回复失败时使用本地回复 |

当前限制及待验收项目见[已知限制](known_limitations.md)。历史修复见[验收记录](acceptance.md)及[版本设计与任务](../.codeartsdoer/specs/kids_coding_demo/)。
