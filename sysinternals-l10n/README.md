# Sysinternals Suite PE Resource & `.rdata` Localization Toolkit

[English](README.md) | [简体中文](README.zh_CN.md)

A lightweight, **data-driven**, zero-dependency Python toolkit for localizing Microsoft Sysinternals Suite GUI executables by patching Win32 PE resources (`RT_MENU`, `RT_DIALOG`, `RT_STRING`), with an optional `--patch-hardcoded` mode for patching hardcoded UTF-16LE strings in `.rdata` (including automatic `.l10n` section relocation and code/`.reloc` pointer redirection when translated strings overflow).

## Two Localization Modes

| Mode | Flag | PE Resources (`LANGID`) | `.rdata` Hardcoded Strings | Default Filename Suffix | Default Output Dir |
| --- | --- | --- | --- | --- | --- |
| **Resource-only (default)** | *(none)* | Adds target `LANGID` (e.g. `0x0804` for `zh_CN`) **alongside** original `0x0409` → true multi-language binary | Untouched | *(none)* — e.g. `procexp64.exe` | `<dir>/localized/` (originals safe) |
| **Hardcoded `.rdata` mode** | `--patch-hardcoded` | Replaces original resource language to match patched `.rdata` | Patches `hardcoded` UTF-16LE entries (in-place or relocated to `.l10n`) | `-<locale>` — e.g. `procexp64-zh_CN.exe` | `<dir>` |

## Features

- **Pure Python + Win32 API**: Zero third-party dependencies (`ctypes` + `kernel32` / `version` / `imagehlp`). No Resource Hacker or Visual Studio `rc.exe` required.
- **Data-Driven Configuration**: All 26 GUI tools (49 executables — including WinUI `CoreinfoEx` and ANSI `LoadOrd`) are defined in [`tools.json`](tools.json) with names, 32/64-bit filenames, expected PE `FileVersion`, and translation file templates.
- **Separated `resources` / `hardcoded` / `hardcoded_ansi` JSON Schema**:
  - Program translations live in `translations/<LANG_ID>/<program>.json`:
    ```json
    {
      "resources": { "&File": "文件(&F)" },
      "hardcoded": { "Path": "路径", "Read": "读取" },
      "hardcoded_ansi": { "Time": "时间", "Disk": "磁盘" }
    }
    ```
    (`hardcoded` patches UTF-16LE `.rdata` strings; optional `hardcoded_ansi` patches legacy ANSI `.rdata` strings using the locale's Windows codepage such as `gbk` for `zh_CN`.)
  - Script CLI messages default to English and support externalized translations under `translations/<LANG_ID>/ui.json` (`--ui-lang zh_CN` or `SYSINTERNALS_L10N_UI_LANG=zh_CN`).
- **Safe `.rdata` Patching & Reference Relocation (`l10n/rdata_patcher.py`)**:
  - **Built-in `ShowEula()` safety guard**: Automatically skips Sysinternals' shared `ShowEula()` strings whose `wcslen` is baked into compile-time constant offsets inside its runtime `DLGTEMPLATE` builder, preventing broken/unconfirmable license dialogs.
  - **In-place patching**: Shorter/equal translations are written directly in-place (with MSVC `/GF` tail-pooling collision checks).
  - **Overflow relocation**: Longer or tail-shared strings are placed in a newly appended read-only PE section (`.l10n`), automatically updating PE `.reloc` pointers (`HIGHLOW` on x86 / `DIR64` on x64) and x64 `.text` RIP-relative `LEA` instructions. Strings whose references cannot be reliably located are safely skipped with a warning.
- **32-bit & 64-bit Shared + Embedded `BINRES` Auto-Sync**:
  - 32-bit and 64-bit binaries share the exact same translation JSON.
  - For 32-bit wrapper executables embedding a 64-bit copy inside `BINRES` (`ADExplorer`, `ADInsight`, `DiskView`, `procexp`, `Procmon`, `RAMMap`, `vmmap`, `ZoomIt`), the engine automatically replaces the embedded 64-bit copy (matched by SHA-256) with the newly localized 64-bit binary while leaving kernel drivers (`.sys`) untouched.
- **Non-Destructive & Version-Aware**:
  - Strips stale Authenticode signature tables from modified copies and performs binary round-trip verification.
  - Warns when an EXE's `FileVersion` differs from `expected_version` in `tools.json` while continuing best-effort matching.

## Directory Layout

```text
sysinternals-l10n/
├── localize.py               # Unified CLI runner driven by tools.json
├── tools.json                # Manifest of all 24 GUI tools (versions, 32/64-bit exes, JSON paths)
├── l10n/                     # Modular core package
│   ├── __init__.py           # Public exports
│   ├── i18n.py               # Script CLI UI i18n (English defaults + translations/<LANG_ID>/ui.json)
│   ├── win32_api.py          # Win32 ctypes bindings, version info, Authenticode strip, resource I/O
│   ├── pe_resources.py       # Pure binary RT_MENU / RT_DIALOG / RT_STRING parsers & rebuilders
│   ├── rdata_patcher.py      # .rdata UTF-16LE patcher, .reloc/x64 LEA scanner & .l10n section appender
│   └── patcher.py            # High-level orchestration, multi-lang LANGID, BINRES sync & verifier
├── translations/
│   ├── en/
│   │   └── ui.json           # Script CLI messages (English reference)
│   └── zh_CN/
│       ├── ui.json           # Script CLI messages (Simplified Chinese)
│       ├── accessenum.json
│       ├── procexp.json
│       └── ...               # 24 per-tool Simplified Chinese translation JSON files
├── README.md                 # This file (English)
└── README.zh_CN.md           # Chinese documentation
```

## Usage

### 1. Resource-only multi-language localization (default, no suffix → `<dir>/localized/`)
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.11.05"
```

### 2. Patch both PE resources and hardcoded `.rdata` strings (auto `-zh_CN` suffix)
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.11.05" --patch-hardcoded
```

### 3. Use Chinese CLI output or select specific tools
```powershell
python .\sysinternals-l10n\localize.py --ui-lang zh_CN --tools procexp procmon accessenum
```

### 4. Inspect tools or dump strings for translation/updates
```powershell
python .\sysinternals-l10n\localize.py --list
python .\sysinternals-l10n\localize.py --dir "<suite_dir>" --dump procexp
python .\sysinternals-l10n\localize.py --dir "<suite_dir>" --dump-hardcoded accessenum
python .\sysinternals-l10n\localize.py --dir "<suite_dir>" --tools procexp --show-untranslated
```

### Common CLI Options
| Option | Description |
| --- | --- |
| `--dir, -d <path>` | Source SysinternalsSuite directory (default: parent of this folder) |
| `--out-dir, -o <path>` | Output directory (default: `<dir>/localized` when suffix is empty, else `<dir>`) |
| `--config, -c <path>` | Custom `tools.json` manifest path |
| `--locale, -l <locale>` | Target locale ID for `translations/<locale>/<program>.json` (default: `zh_CN`) |
| `--lang-id <id>` | Override Win32 PE resource `LANGID` (e.g. `0x0804` for `zh_CN`) |
| `--replace-lang` | Replace original `0x0409` resource in-place instead of adding target `LANGID` alongside it |
| `--patch-hardcoded` | Also patch hardcoded UTF-16LE `.rdata` strings (and append `.l10n` section on overflow); defaults suffix to `-<locale>` |
| `--in-place` | Allow overwriting source EXEs when suffix is empty (automatically creates `.bak` backups first) |
| `--suffix <suffix>` | Custom output filename suffix (default: empty for resource-only, `-<locale>` for `--patch-hardcoded`) |
| `--tools <slug...>` | Process only the listed tool slugs |
| `--show-untranslated` | Print unmatched resource strings after localization |
| `--dump <slug>` | Dump extractable Win32 PE resource strings as JSON without patching |
| `--dump-hardcoded <slug>` | Dump referenced UTF-16LE `.rdata` strings as JSON without patching |
| `--list` | List all tools configured in `tools.json` |
| `--ui-lang <lang>` | Script CLI output language from `translations/<lang>/ui.json` (default: `en`) |

## Caveats & Safety Notes

- **Curating `hardcoded` entries**: `.rdata` also holds registry keys, API/DLL names, kernel object types, and command-line flags. Only add verified UI display strings to `"hardcoded"`, and always preserve `printf` format specifiers (`%s`, `%d`, etc.) in their exact argument order.
- **Overflow relocation scope**: On x86, all absolute pointers to `.rdata` are listed in `.reloc`. On x64, pointer tables (`.reloc` `DIR64`) and standard RIP-relative `LEA` instructions are relocated; if an overflow string is referenced through an unconventional instruction pattern that cannot be verified, it is skipped safely rather than corrupting code.
- **Not covered**: Pure CLI tools (`handle`, `PsExec`, `sigcheck`, etc.), `.NET` self-contained single-file `RDCMan.exe` (68 MB), and `NotMyFault` v4.60+ (rewritten in Rust without Win32 dialog resources; v4.30 Win32 dialog translations are kept for backward compatibility).
- **BgInfo `.bgi` note**: In `--patch-hardcoded` mode, translating BgInfo's `Fields` list also localizes the `<Field>` placeholder tokens used in new templates; existing English `.bgi` config files expect the original English field tokens.
- **Digital signatures**: Modifying PE resources or `.rdata` invalidates Microsoft's Authenticode signature on the generated copies (originals remain untouched).
