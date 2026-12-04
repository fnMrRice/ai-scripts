# Sysinternals Suite PE 资源本地化工具集

[English](README.md) | [简体中文](README.zh_CN.md)

一个轻量、**数据驱动**、零第三方依赖的 Python 工具集，通过直接修补 Win32 PE 资源（`RT_MENU`、`RT_DIALOG`、`RT_STRING`）实现 Microsoft Sysinternals Suite 图形界面工具的本地化。

## 核心特性

- **纯 Python + Win32 API**：零第三方依赖（仅使用标准库 `ctypes` 调用 `kernel32` / `version` / `imagehlp`），无需安装 Resource Hacker 或 Visual Studio。
- **数据驱动配置**：全部 24 款 GUI 工具的元信息（名称、32/64 位文件名、适配 PE `FileVersion` 版本号、翻译 JSON 路径模板）统一声明在 [`tools.json`](tools.json) 中，运行一次即可全部完成。
- **翻译数据完全解耦**：
  - 各工具的界面翻译词典独立存放在 `translations/<LANG_ID>/<程序>.json`（已内置全部 24 款工具的 `zh_CN` 简体中文词典）。
  - 脚本自身 CLI 提示默认使用英文，并内置多语言加载机制，读取 `translations/<LANG_ID>/ui.json`（可通过 `--ui-lang zh_CN` 或环境变量 `SYSINTERNALS_L10N_UI_LANG=zh_CN` 切换为中文）。
- **32 位 / 64 位共用 + 内嵌 64 位 `BINRES` 自动同步**：
  - 同一工具的 32 位与 64 位共用同一份 JSON 词典。
  - 对于在 `BINRES` 中内嵌 64 位 EXE 副本的 32 位封装程序（`ADExplorer`、`ADInsight`、`DiskView`、`procexp`、`Procmon`、`RAMMap`、`vmmap`、`ZoomIt`），引擎会按 SHA-256 自动同步替换为已汉化的 64 位版本，同时严格保留内核驱动 `.sys` 不触碰其签名。
- **无损生成与版本告警**：
  - 绝不修改原始 EXE，始终输出带 `-zh_CN`（或自定义 `--suffix`）后缀的新文件。
  - 自动清理副本上失效的 Authenticode 签名表，并在写入后回读校验二进制资源完整性。
  - 自动比对当前 EXE 的 `FileVersion` 与 `tools.json` 中记录的 `expected_version`，套件更新后若版本变化会发出醒目警告，并继续按英文原文词典尽量完成本地化。

## 目录结构

```text
sysinternals-l10n/
├── localize.py               # 统一执行入口（读取 tools.json 一次完成）
├── tools.json                # 24 款 GUI 工具清单（版本、32/64位文件名、翻译文件路径）
├── l10n/                     # 模块化核心包
│   ├── __init__.py           # 公共接口导出
│   ├── i18n.py               # 脚本自身 CLI 多语言加载（默认英文 + translations/<LANG_ID>/ui.json）
│   ├── win32_api.py          # Win32 ctypes 绑定、版本读取、签名清理、资源读写
│   ├── pe_resources.py       # 纯 Python 二进制 RT_MENU / RT_DIALOG / RT_STRING 解析与重建
│   └── patcher.py            # 高层编排、内嵌 64 位 BINRES 自动同步与回读校验
├── translations/
│   ├── en/
│   │   └── ui.json           # 脚本自身提示文案（英文参考）
│   └── zh_CN/
│       ├── ui.json           # 脚本自身提示文案（简体中文）
│       ├── accessenum.json
│       ├── procexp.json
│       └── ...               # 24 个工具各自的简体中文翻译 JSON
├── README.md                 # 英文说明文档
└── README.zh_CN.md           # 本文件（简体中文说明文档）
```

## 使用方法

### 一键汉化全部 24 款工具（45 个 EXE）
```powershell
python .\sysinternals-l10n\localize.py
```

### 使用中文命令行提示运行
```powershell
python .\sysinternals-l10n\localize.py --ui-lang zh_CN
```

### Sysinternals 更新新版后指定新目录运行
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.xx.xx"
```

### 仅汉化指定的几款工具
```powershell
python .\sysinternals-l10n\localize.py --tools procexp procmon autoruns tcpview
```

### 查看工具清单或排查新版新增词条
```powershell
python .\sysinternals-l10n\localize.py --list
python .\sysinternals-l10n\localize.py --dump procexp
python .\sysinternals-l10n\localize.py --tools procexp --show-untranslated
```

### 常用参数说明
| 参数 | 说明 |
| --- | --- |
| `--dir, -d <路径>` | 源 SysinternalsSuite 目录（默认取脚本上一级目录） |
| `--out-dir, -o <路径>` | 输出目录（默认与 `--dir` 相同） |
| `--config, -c <路径>` | 指定自定义 `tools.json` 清单路径 |
| `--locale, -l <语言>` | 目标语言代码，对应 `translations/<语言>/<程序>.json`（默认 `zh_CN`） |
| `--suffix <后缀>` | 输出文件名后缀（默认 `-<locale>`，即 `-zh_CN`） |
| `--tools <标识...>` | 仅处理指定的工具标识 |
| `--show-untranslated` | 输出未匹配词条（套件更新排查新增英文文本用） |
| `--dump <标识>` | 仅提取指定工具所有可翻译资源字符串并输出 JSON，不修改文件 |
| `--list` | 列出 `tools.json` 中配置的全部工具信息 |
| `--ui-lang <语言>` | 脚本自身提示语言，对应 `translations/<语言>/ui.json`（默认 `en`） |

## 扩展新语言或新工具

- **新增语言**：在 `translations/<LANG_ID>/` 下放入 `<程序>.json`（以及可选的 `ui.json`），执行 `python localize.py --locale <LANG_ID>` 即可。
- **新增工具或升级版本号**：直接编辑 [`tools.json`](tools.json) 与对应的 `translations/<LANG_ID>/<程序>.json`，无需改动任何 Python 代码。

## 覆盖范围与已知限制

- **已覆盖**：全部 24 款包含 Win32 `MENU` / `DIALOG` / `STRING` 资源的 GUI 工具（共 45 个 32/64 位可执行文件）。
- **无法仅靠修改 Win32 PE 资源汉化的部分**：
  - 命令行工具（`handle`、`PsExec`、`sigcheck`、`procdump`、`strings`、`sdelete` 等）：输出文本硬编码在 `.rdata` 代码段中；
  - `RDCMan.exe` / `RDCMan-x86.exe`：.NET 单文件自包含程序，不使用 Win32 界面资源；
  - `LoadOrd.exe`、`CoreinfoEx.exe`：无 Win32 界面资源，文字由代码动态生成；
  - 部分 GUI 工具中运行时动态拼接的列标题或状态文本同样硬编码在代码段中，仅修改 PE 资源无法覆盖。
- **数字签名说明**：修改 PE 资源会使生成的 `-zh_CN.exe` 副本原有的 Microsoft Authenticode 签名失效（原版 EXE 不受任何影响）。
