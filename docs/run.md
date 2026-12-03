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
| `CMK_COURSE_DIR`、`CMK_LOG_DIR` | `content/demo-loop`、`logs` | 课程包和脱敏日志目录 |
| `CMK_LEARNING_DB_PATH` | `data/learning.sqlite3` | 本机学生档案和结构化学习观察 |
| `CMK_PRACTICE_ENABLED` | `1` | 设为 `0` 关闭临时练习出题，接口返回 `PRACTICE_UNAVAILABLE` |
| `CMK_PRACTICE_TIMEOUT_MS` | `10000` | 出题时模型提案的调用预算；验题另有时长上限，超时即不发布 |
| `CMK_SIS_REGION` | `cn-north-4` | 华为云 SIS 区域，也支持 `cn-east-3`；其他区域视为不支持 |
| `CMK_SIS_PROJECT_ID` | 空 | 已开通 SIS 的区域项目 ID |
| `CMK_SIS_AK` | 空 | SIS 访问密钥 ID |
| `CMK_SIS_SK` | 空 | SIS 访问密钥（仅保存在后端进程内存） |
| `CMK_SIS_TTS_VOICE` | `chinese_huaxiaorui_common` | 可选。任务和老师回复使用「华小蕊」精品音色，设为 `chinese_xiaoyan_common` 可切回普通音色「小燕」 |

项目 ID、AK、SK 均配置后才启用语音。区域默认为北京四。语音停用时 Demo 正常启动，学生照常打字聊天。更改配置后重启服务即可生效。AK/SK 通过后端环境变量传入。 [语音对话开发文档](archive/CodeMateKids_AI老师语音对话开发文档.md)

不想每次新开终端都重设变量时，把 4 个值写进 `logs\sis.env.local`（`logs/` 已被 Git 忽略）。`run_demo.cmd` 启动时会自动读取它，语音因此常开；文件不存在或值不全时按无语音启动，不会拦住课堂。模板见 `scripts\sis.env.example`，值不要加引号或空格。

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

## AI 老师语音对话

「AI 小老师」输入框右侧有「听写」麦克风和「语音对话」波形。点击开始录音，再点结束，也可以按住说话、松手转写。听写支持 `Alt+Shift+D`。转写结果可以先编辑再发送，使用「语音对话」发出的提问会自动尝试播报老师回复，听写和打字的回复可手动播放。 [语音对话开发文档](archive/CodeMateKids_AI老师语音对话开发文档.md)

- 使用前在启动终端配置 SIS 凭证和区域并重启。启动检查中 `tutorSpeechEnabled` 为 `true` 后，可以录音并试听回复。
- 精品音色按每 50 字符计一次合成，普通音色按每 100 字符计一次。 [华为云合成参数与计费](https://support.huaweicloud.com/api-sis/sis_03_0111.html)
- 开始录音时，界面会提示录音结束后发往华为云转写。每次最多录 15 秒，录音结束后释放麦克风，服务端在内存中处理音频。
- 转写文字需学生确认后才发送，发送路径与打字完全一致。识别或播放失败时可以随时改用打字。
- 浏览器需要支持麦克风采集（`getUserMedia`）与 WebM/Opus 录音（Chrome、Edge 当前版本）。SIS 或浏览器录音不可用时，两个语音按钮保持可见并置灰，点击可查看原因，文字聊天照常使用。

### 网页接入真实模型

在回环地址打开 Demo，进入「系统信息 → 模型接入」。输入服务商给出的 HTTPS API 基础地址、模型名和 API 密钥。后端会拼接 `/chat/completions`。通用适配器使用 JSON 模式和 `max_completion_tokens`。 [Chat Completions 接口文档](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

使用 DeepSeek 官方服务时，基础地址填 `https://api.deepseek.com`，模型名可填 `deepseek-flash`。适配器为官方域名使用 `max_tokens` 并关闭思考模式。当本地 DNS 只返回代理虚拟地址时，项目通过 Cloudflare 公共 DNS 查找 IPv4 公网地址，再按原域名验证 TLS 证书。 [DeepSeek 官方接入](https://api-docs.deepseek.com/) · [DeepSeek 请求参数](https://api-docs.deepseek.com/api/create-chat-completion/)

点「测试连接」，通过后点「启用模型」。连接测试验证模型返回可解析的 JSON，课堂回复另外核对事实及教学动作。进入「让角色走四步」，用重复积木让角色前进两次并运行，再点轻提示。该条回复应显示「真实模型」，并引用本次运行的事实。

「测试连接」通过后，地址、模型名和密钥自动保存到 `logs/model-config.local.json`，网页提示「密钥已保存」。即使还没点「启用模型」，重启后也能直接启用。已启用的模型会在重启后继续使用，切回「使用演示回复」也会保留配置。同一 API 地址重新测试时，密钥栏可留空以复用已保存的密钥。该文件存的是明文，Git 已忽略。使用 `CMK_LOG_DIR` 时，文件位于指定目录中。

## 切换课包

在启动终端设置 `$env:CMK_COURSE_DIR = "content/你的课包目录"`，再运行 `.\run_demo.cmd`。每个服务进程同时使用一个课包。工作台读取课包的实际 ID 和入口任务，已有作品按照自身的 `courseRef` 匹配当前课包。[课包扩展说明](architecture.md#如何扩展)

## 本机数据位置

| 数据 | 位置与恢复方式 |
|---|---|
| 导出的作品 | 浏览器下载的 JSON，可通过「打开作品」载入 |
| 课堂草稿 | 同一浏览器和站点地址的本地存储。回到同一任务时可恢复 |
| 会话小结和当前运行 | 后端进程内存。重启后从新会话开始 |
| 本机学生档案与学习观察 | `CMK_LEARNING_DB_PATH` 指定的 SQLite 文件。启动时自动建立并复用一条本机默认档案（`本机学生`），运行观察写进这条档案；删掉文件即清空记忆：运行中删掉也会在下一次写入时自动重建表结构，退出后删更稳妥 |
| 跨题教学取向 | 由上面的观察推导（先核对次数 / 先自己试 / 先给机会独立完成）。存储不可用时启动检查 `tutorMemoryEnabled=false`，课堂照常 |
| 网页模型配置 | 日志目录的 `model-config.local.json`，包括连接测试成功后保存的凭据 |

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

### 当前基线

全量回归的“当前数字”只记在这里：其他章节与对外材料引用本节，不再各自手写一套。改动代码或依赖后重跑并更新下表。

| 项 | 命令 | 当前结果 |
|---|---|---|
| 后端回归 | `python -m pytest tests -q` | 收集 450 项，全部通过（约 40 秒） |
| 前端断言 | `foreach ($check in Get-ChildItem -LiteralPath tests -Filter 'js_*_check.mjs') { node $check.FullName }` | 18 个脚本全部通过 |

- 测试要用 `run_demo.cmd` 的同一个 Python 执行（PATH 上的 3.12，已按 `requirements.lock.txt` 装齐依赖）。换用编辑器或 IDE 自带的解释器时，若它没装 `huaweicloudsdksis`，`tests/test_speech_config.py`、`tests/test_speech_recognize.py` 里会有 6 项因 `ModuleNotFoundError` 失败——那是解释器选错，不是代码缺陷。
- 数字随代码失效。引用时写明“截至某次提交”，不要沿用旧的通过项与耗时。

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
