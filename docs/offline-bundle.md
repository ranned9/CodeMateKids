# 离线依赖包（`offline/`）

本目录是**不进仓库**的 Windows 离线安装包，用来在没有外网的机房机器上装依赖。
体积约 16 MB，已被 `.gitignore` 忽略；换机器或重装时按本文重新生成即可。

## 目录内容

| 文件 / 目录 | 说明 |
|---|---|
| `CodeMateKids-offline-wheels.zip` | 39 个 wheel 的打包（约 8.1 MB），拷到目标机后直接解压 |
| `wheels/` | 与 zip 内容一致的 39 个 `.whl`，供本机安装与校验 |
| `manifest.json` | 生成记录：`format: 1`、`python: 3.12.9`、`win32/AMD64`、`binaryOnly: true`、生成时间、锁定文件与每个 wheel 的 sha256 |

`manifest.json` 是这份包的来源凭证：目标机上装完可以用它逐个核对 sha256，
也可以据此判断这份包是不是用当前 `requirements.lock.txt` 打出来的。

## 重新生成

在**已装好依赖**的机器上（Python 3.12，能访问 PyPI 或用内网镜像）：

```powershell
python scripts\offline_env.py build      # 生成 wheels/、zip 与 manifest.json
python scripts\offline_env.py verify     # 按 manifest.json 校验 sha256
```

目标机上安装：

```powershell
python scripts\offline_env.py install    # 创建 .venv 并从 wheels/ 安装 requirements.lock.txt
```

## 注意

- 包里**只有 wheel，没有 Python 解释器**。目标机需要预装 Python 3.12（精确主次版本，
  见 [运行与排错](run.md)）；解释器版本不对时启动检查会直接标红。
- 生成时间与 sha256 只对这一次构建有效；换 Python 小版本或换平台要重新生成。
- 这个目录不入库是刻意的：二进制包进 Git 会让仓库膨胀，且无法在不同机器间稳定复现。
  需要分发时把整个 `offline/` 目录单独打包。
