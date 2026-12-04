# Sysinternals Suite PE Resource Localization Toolkit

[English](README.md) | [简体中文](README.zh_CN.md)

A lightweight, **data-driven**, zero-dependency Python toolkit for localizing Microsoft Sysinternals Suite GUI executables by patching standard Win32 PE resources (`RT_MENU`, `RT_DIALOG`, `RT_STRING`).

## Features

- **Pure Python + Win32 API**: Zero third-party dependencies (`ctypes` + `kernel32` / `version` / `imagehlp`). No Resource Hacker or Visual Studio `rc.exe` required.
- **Data-Driven Configuration**: All 24 GUI tools (names, 32-bit/64-bit filenames, expected PE `FileVersion`, and translation file templates) are defined in [`tools.json`](tools.json).
- **Decoupled Translation Files**:
  - Program UI strings live in `translations/<LANG_ID>/<program>.json` (currently includes full `zh_CN` dictionaries for all 24 GUI tools).
  - Script CLI messages default to English and support externalized translations under `translations/<LANG_ID>/ui.json` (switchable via `--ui-lang zh_CN` or `SYSINTERNALS_L10N_UI_LANG=zh_CN`).
- **32-bit & 64-bit Shared + Embedded `BINRES` Auto-Sync**:
  - 32-bit and 64-bit binaries share the exact same translation JSON.
  - For 32-bit wrapper executables that embed the 64-bit executable inside `BINRES` (`ADExplorer`, `ADInsight`, `DiskView`, `procexp`, `Procmon`, `RAMMap`, `vmmap`, `ZoomIt`), the engine automatically replaces the embedded 64-bit copy (matched by SHA-256) with the newly localized 64-bit binary, while leaving embedded kernel drivers (`.sys`) completely untouched.
- **Non-Destructive & Version-Aware**:
  - Originals are never modified; localized copies are written with `-zh_CN` (or custom `--suffix`).
  - Strips stale Authenticode signature tables from modified copies and performs binary round-trip verification after every write.
  - Compares each EXE's `FileVersion` against `expected_version` in `tools.json` and prints a clear warning when Sysinternals updates to a newer version while still performing best-effort string matching.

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
│   └── patcher.py            # High-level orchestration, BINRES 64-bit sync & round-trip verifier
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

### Localize all 24 GUI tools (45 executables) in one run
```powershell
python .\sysinternals-l10n\localize.py
```

### Use Chinese CLI output
```powershell
python .\sysinternals-l10n\localize.py --ui-lang zh_CN
```

### Point to a newer SysinternalsSuite directory after an update
```powershell
python .\sysinternals-l10n\localize.py --dir "D:\Software\Tools\SysinternalsSuite-2026.xx.xx"
```

### Localize only specific tools
```powershell
python .\sysinternals-l10n\localize.py --tools procexp procmon autoruns tcpview
```

### Inspect configured tools or dump strings from a new build
```powershell
python .\sysinternals-l10n\localize.py --list
python .\sysinternals-l10n\localize.py --dump procexp
python .\sysinternals-l10n\localize.py --tools procexp --show-untranslated
```

### Common CLI Options
| Option | Description |
| --- | --- |
| `--dir, -d <path>` | Source SysinternalsSuite directory (default: parent of this folder) |
| `--out-dir, -o <path>` | Output directory (default: same as `--dir`) |
| `--config, -c <path>` | Custom `tools.json` manifest path |
| `--locale, -l <locale>` | Target locale ID for `translations/<locale>/<program>.json` (default: `zh_CN`) |
| `--suffix <suffix>` | Output filename suffix (default: `-<locale>`, i.e. `-zh_CN`) |
| `--tools <slug...>` | Process only the listed tool slugs |
| `--show-untranslated` | Print unmatched strings after localization (helpful after updates) |
| `--dump <slug>` | Dump all extractable Win32 UI strings of a tool as JSON without patching |
| `--list` | Print all tools configured in `tools.json` |
| `--ui-lang <lang>` | Script CLI output language from `translations/<lang>/ui.json` (default: `en`) |

## Adding a New Language or Tool

- **New language**: Create `translations/<LANG_ID>/<program>.json` (and optionally `translations/<LANG_ID>/ui.json`), then run `python localize.py --locale <LANG_ID>`.
- **New tool / version bump**: Edit [`tools.json`](tools.json) and add/update `translations/<LANG_ID>/<program>.json`. No Python code changes required.

## Scope & Known Limitations

- **Covered**: All 24 Sysinternals GUI utilities containing Win32 `MENU` / `DIALOG` / `STRING` resources (45 x86/x64 executables total).
- **Not covered by PE resource patching alone**:
  - Command-line tools (`handle`, `PsExec`, `sigcheck`, `procdump`, `strings`, `sdelete`, etc.): console text is hardcoded in `.rdata`.
  - `RDCMan.exe` / `RDCMan-x86.exe`: self-contained .NET single-file executable without Win32 UI resources.
  - `LoadOrd.exe` and `CoreinfoEx.exe`: UI text is constructed dynamically in code rather than Win32 resources.
  - Even within GUI tools, certain runtime-generated column headers or status strings are hardcoded in binary sections and remain English when only PE resources are modified.
- **Digital signatures**: Modifying PE resources invalidates Microsoft's Authenticode signature on the generated `-zh_CN.exe` copies (originals remain untouched and validly signed).
