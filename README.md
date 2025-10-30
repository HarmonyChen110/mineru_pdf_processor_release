# Mineru PDF Processor

双语说明（中文 / English）

---

## 概述 | Overview

本包将单文件脚本 `1.Process_pdfs.py` 模块化，封装为可复用的 Python 库与命令行工具，用于批量上传本地 PDF 至 Mineru 平台，并自动下载解析后的 HTML 与资源。借助灵活的配置参数，可轻松集成至现有工作流或自动化流水线。

This library is a refactored version of `1.Process_pdfs.py` that packages the same functionality into a reusable Python module and CLI. It scans a folder of PDFs, uploads them to the Mineru service, polls task status, and downloads the generated HTML and assets with optional renaming for easier archiving.

## 功能特性 | Key Features

- 批量发现并上传 PDF；Batch discovery and upload of PDF files.
- 轮询任务状态并自动下载 HTML、图片等资源；Automatic polling and download of HTML and assets.
- 可选资源重命名，生成 `<PDF>_序号` 命名；Optional asset renaming for predictable filenames.
- 可配置语言、表格识别、OCR、轮询间隔及超时；Configurable language, table extraction, OCR, polling interval, and timeouts.
- 同时提供命令行入口与 Python API；Available via CLI and Python API.

## 安装 | Installation

```powershell
cd mineru_pdf_processor_package
pip install .
```

或构建发行物后安装：

```powershell
cd mineru_pdf_processor_package
python -m build
pip install dist\mineru_pdf_processor-0.1.0-py3-none-any.whl
```

> **提示 Tip**：如未安装 `build`，请执行 `pip install build`。

## 快速开始 | Quick Start

### 命令行 | Command Line

```powershell
python -m mineru_pdf_processor --api-token "<YOUR_TOKEN>" `
    --pdf-folder "./input" `
    --output-folder "./output" `
    --language ch `
    --poll-interval 5 `
    --log-level INFO
```

### Python API

```python
from pathlib import Path
from mineru_pdf_processor import MineruPDFProcessor

processor = MineruPDFProcessor(
    api_token="<YOUR_TOKEN>",
    language="ch",
    poll_interval=5,
    rename_assets=True,
)

processor.process_directory(
    pdf_folder=Path("./input"),
    output_folder=Path("./output"),
)
```

可选进度回调（中文示例）：

```python
from mineru_pdf_processor import MineruTaskState

def handle_progress(filename: str, state: MineruTaskState) -> None:
    print(f"{filename}: {state.value}")

processor.process_directory(
    pdf_folder=Path("./input"),
    output_folder=Path("./output"),
    on_progress=handle_progress,
)
```

## 参数速查 | CLI & API Parameters

| Flag / 参数 | 说明 Description | 默认值 Default |
| --- | --- | --- |
| `--api-token` | Mineru API Token，或通过环境变量 `MINERU_API_TOKEN` | 必填 Required |
| `--base-url` | Mineru 服务地址 Mineru base URL | `https://mineru.net` |
| `--pdf-folder` | 待上传 PDF 目录 PDF source folder | 必填 Required |
| `--output-folder` | HTML/资源输出目录 Output folder | 必填 Required |
| `--language` | 语言参数 Language passed to Mineru | `ch` |
| `--extra-format` | 额外输出格式 Additional formats | `html` |
| `--poll-interval` | 轮询间隔 Polling interval (s) | `3` |
| `--request-timeout` | 元数据请求超时 Request timeout | `30` |
| `--upload-timeout` | 上传超时 Upload timeout | `600` |
| `--download-timeout` | 下载超时 Download timeout | `300` |
| `--download-retries` | 下载重试次数 Download retry attempts | `3` |
| `--disable-ocr` | 禁用 OCR Disable OCR | 启用 OCR Enabled |
| `--no-table` | 禁用表格识别 Disable table extraction | 启用 Enabled |
| `--no-rename-assets` | 保留原始资源名 Keep original asset names | 自动重命名 Renamed |

## 配置建议 | Configuration Tips

- 使用环境变量 `MINERU_API_TOKEN` 避免在命令行暴露密钥。 Prefer setting `MINERU_API_TOKEN` to hide credentials.
- 可按网络状况调整 `request_timeout`、`upload_timeout`、`download_timeout`。 Tune timeouts when network is unreliable.
- 对于不稳定网络，可增加 `download_retries` 以提高下载成功率。 Increase `download_retries` when downloads are flaky.
- 默认重命名资源，可通过 `rename_assets=False` 或 `--no-rename-assets` 关闭。 Disable renaming when original names are required.
- 将 `log_level` 设为 `DEBUG` 便于调试。 Set `--log-level DEBUG` for verbose diagnostics.

## 项目结构 | Project Layout

```
mineru_pdf_processor_package/
├─ pyproject.toml
├─ README.md
└─ src/
   └─ mineru_pdf_processor/
      ├─ __init__.py
      ├─ __main__.py
      ├─ cli.py
      └─ processor.py
```

## 测试 | Testing

示例输入/输出存放于 `example/`，可通过以下脚本运行端到端测试：

```powershell
cd example
python test_integration.py
```

运行前请设置 `MINERU_API_TOKEN` 环境变量，或在命令行中通过 `--api-token` 参数覆盖默认值。

Sample PDFs live in `example/`; run the integration script above to exercise the full upload → extract → download pipeline. Provide a valid token via `MINERU_API_TOKEN` to authorize requests.

## 更新日志 | Changelog

- 0.1.0
  - 模块化初始版本，提供 CLI 与 API；新增资源重命名与进度回调。 Initial release with CLI, Python API, asset renaming, and progress callbacks.
