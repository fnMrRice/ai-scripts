# Sysinternals Suite PE 资源与 `.rdata` 本地化工具集

[English](README.md) | [简体中文](README.zh_CN.md)

一个轻量、**数据驱动**、零第三方依赖的 Python 工具集，通过修补 Win32 PE 资源（`RT_MENU`、`RT_DIALOG`、`RT_STRING`）实现 Microsoft Sysinternals Suite 图形界面工具的本地化，并提供可选的 `--patch-hardcoded` 模式用于修补 `.rdata` 中的硬编码 UTF-16LE 字符串（支持超长字符串自动追加 `.l10n` 节并重定向代码/`.reloc` 引用）。

## 两种本地化模式

| 模式 | 参数 | PE 资源 (`LANGID`) | `.rdata` 硬编码字符串 | 默认文件名后缀 | 默认输出目录 |
| --- | --- | --- | --- | --- | --- |
| **仅改资源（默认）** | *(无)* | 保留原 `0x0409` 并**追加**目标 `LANGID`（如 `zh_CN` 为 `0x0804`）→ 单文件多语言共存 | 不修改 | *(无后缀)* — 如 `procexp64.exe` | `<dir>/localized/`（不覆盖原文件） |
| **含硬编码修补** | `--patch-hardcoded` | 替换原语言资源以与 `.rdata` 保持一致 | 修补 `hardcoded` 词条（原地写入或重定位到 `.l10n`） | `-<locale>` — 如 `procexp64-zh_CN.exe` | `<dir>` |

## 核心特性

- **纯 Python + Win32 API**：零第三方依赖（`ctypes` + `kernel32` / `version` / `imagehlp`），无需安装 Resource Hacker 或 Visual Studio。
- **数据驱动配置**：全部 26 款 GUI 工具（49 个可执行文件，含 WinUI 的 `CoreinfoEx` 与 ANSI 的 `LoadOrd`）的元信息集中声明在 [`tools.json`](tools.json) 中。
- **区分 `resources` / `hardcoded` / `hardcoded_ansi` 的 JSON 结构**：
  - 各工具词典位于 `translations/<LANG_ID>/<程序>.json`，明确区分资源字段与硬编码字段：
    ```json
    {
      "resources": { "&File": "文件(&F)" },
      "hardcoded": { "Path": "路径", "Read": "读取" },
      "hardcoded_ansi": { "Time": "时间", "Disk": "磁盘" }
    }
    ```
    （`hardcoded` 用于 UTF-16LE `.rdata` 字符串；可选的 `hardcoded_ansi` 用于老式 ANSI `.rdata` 字符串，按目标语言代码页编码，如 `zh_CN` 使用 `gbk`。）
  - 脚本自身 CLI 提示默认使用英文，并内置多语言加载，读取 `translations/<LANG_ID>/ui.json`（可通过 `--ui-lang zh_CN` 或环境变量 `SYSINTERNALS_L10N_UI_LANG=zh_CN` 切换中文）。
- **安全的 `.rdata` 硬编码修补与引用重定向（`l10n/rdata_patcher.py`）**：
  - **内置 `ShowEula()` 安全白名单保护**：自动跳过 Sysinternals 共用 `ShowEula()` 中编译期写死字节偏移的字符串，彻底杜绝许可证弹窗空白或无法确认的问题。
  - **原地修补**：更短/等长译文直接原地覆写并补零（同时检查 MSVC `/GF` 字符串尾部合并，防止误伤共享后缀的子串）。
  - **超长重定位**：当译文更长或存在尾部共享时，自动在 PE 末尾追加只读 `.l10n` 节存放新字符串，并自动重定向 `.reloc` 指针（x86 `HIGHLOW` / x64 `DIR64`）以及 x64 `.text` 中的 RIP 相对寻址 `LEA` 指令；若无法可靠定位引用则安全跳过并告警。
- **32 位 / 64 位共用 + 内嵌 64 位 `BINRES` 自动同步**：
  - 同一工具的 32 位与 64 位共用同一份 JSON 词典。
  - 对于在 `BINRES` 中内嵌 64 位 EXE 副本的 32 位封装程序（`ADExplorer`、`ADInsight`、`DiskView`、`procexp`、`Procmon`、`RAMMap`、`vmmap`、`ZoomIt`），按 SHA-256 自动替换为已本地化的 64 位版本，内核驱动 `.sys` 保持原样不破坏签名。
- **无损生成与版本告警**：
  - 自动清理副本上失效的 Authenticode 签名表，并回读校验资源二进制完整性。
  - 比对当前 EXE 的 `FileVersion` 与 `tools.json` 中的 `expected_version`，套件更新版本变化时发出醒目警告并继续尽量完成匹配。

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
│   ├── rdata_patcher.py      # .rdata UTF-16LE 修补、.reloc/x64 LEA 引用扫描与 .l10n 节追加
│   └── patcher.py            # 高层编排、多语言 LANGID、BINRES 自动同步与回读校验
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

### 1. 仅修改 PE 资源（默认多语言模式，无后缀，输出至 `<dir>/localized/`）
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.11.05"
```

### 2. 同时修改 PE 资源与 `.rdata` 硬编码字符串（默认自动加 `-zh_CN` 后缀）
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.11.05" --patch-hardcoded
```

### 3. 使用中文提示或仅处理指定工具
```powershell
python .\sysinternals-l10n\localize.py --ui-lang zh_CN --tools procexp procmon accessenum
```

### 4. 查看清单或导出词条用于补充翻译/版本升级排查
```powershell
python .\sysinternals-l10n\localize.py --list
python .\sysinternals-l10n\localize.py --dir "<套件目录>" --dump procexp
python .\sysinternals-l10n\localize.py --dir "<套件目录>" --dump-hardcoded accessenum
python .\sysinternals-l10n\localize.py --dir "<套件目录>" --tools procexp --show-untranslated
```

### 常用参数说明
| 参数 | 说明 |
| --- | --- |
| `--dir, -d <路径>` | 源 SysinternalsSuite 目录（默认取脚本上一级目录） |
| `--out-dir, -o <路径>` | 输出目录（无后缀时默认 `<dir>/localized`，有后缀时默认 `<dir>`） |
| `--config, -c <路径>` | 自定义 `tools.json` 清单路径 |
| `--locale, -l <语言>` | 目标语言代码，对应 `translations/<语言>/<程序>.json`（默认 `zh_CN`） |
| `--lang-id <数值>` | 手动覆盖 Win32 PE 资源 `LANGID`（如 `zh_CN` 为 `0x0804`） |
| `--replace-lang` | 直接覆写原始 `0x0409` 资源，而非追加目标 `LANGID` 多语言资源 |
| `--patch-hardcoded` | 同时修补 `.rdata` 硬编码 UTF-16LE 字符串（超长自动追加 `.l10n` 节）；默认启用 `-<locale>` 后缀 |
| `--in-place` | 无后缀时允许直接覆盖源目录 EXE（覆盖前自动生成 `.bak` 备份） |
| `--suffix <后缀>` | 自定义文件名后缀（仅改资源默认无后缀，`--patch-hardcoded` 默认 `-<locale>`） |
| `--tools <标识...>` | 仅处理指定的工具标识 |
| `--show-untranslated` | 输出未匹配到的资源字符串 |
| `--dump <标识>` | 仅提取指定工具所有可翻译 PE 资源字符串并输出 JSON |
| `--dump-hardcoded <标识>` | 仅提取指定工具 `.rdata` 中被引用的 UTF-16LE 字符串并输出 JSON |
| `--list` | 列出 `tools.json` 中配置的全部工具信息 |
| `--ui-lang <语言>` | 脚本自身提示语言，对应 `translations/<语言>/ui.json`（默认 `en`） |

## 注意事项与技术边界

- **谨慎填写 `hardcoded` 词条**：`.rdata` 中混有注册表路径、DLL/API 名称、内核对象类型及命令行开关等程序逻辑依赖字符串，只应将确认属于界面显示的文本放入 `"hardcoded"`，且必须严格保持 `printf` 占位符（`%s`、`%d` 等）的顺序与类型一致。
- **超长重定位能力边界**：x86 架构下指向 `.rdata` 的绝对地址均位于 `.reloc` 表中；x64 架构下支持重定向 `.reloc` (`DIR64`) 指针表与标准 RIP 相对寻址 `LEA` 指令。若极少数超长字符串通过非常规指令计算地址而无法确认全部引用，脚本会安全跳过并提示警告，避免破坏可执行文件。
- **未覆盖工具**：纯命令行工具（`handle`、`PsExec`、`sigcheck` 等）、`.NET` 单文件自包含程序 `RDCMan.exe`（68 MB），以及 `NotMyFault` v4.60+（已使用 Rust 重写且不再包含 Win32 对话框资源；词典中仍保留 v4.30 旧版译文以向下兼容）。
- **BgInfo 配置文件提示**：开启 `--patch-hardcoded` 后，BgInfo 右侧字段列表翻译为中文，新建配置会使用对应的 `<字段名>` 占位符；若需加载旧版英文 `.bgi` 配置文件，请使用默认仅改资源模式。
- **数字签名说明**：修改 PE 资源或 `.rdata` 会使生成副本的 Microsoft Authenticode 签名失效（原版 EXE 不受任何影响）。
