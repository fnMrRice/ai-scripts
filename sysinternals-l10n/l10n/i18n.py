"""Built-in CLI UI i18n support (defaults to English; loads translations/<lang>/ui.json)."""

import json
import os
from pathlib import Path
from typing import Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_UI_MESSAGES: Dict[str, str] = {
    "dict_not_found": "Translation file not found: {path}",
    "dict_invalid": "Invalid translation file (root must be a JSON object): {path}",
    "version_warn": (
        "  [!] WARNING: Version mismatch for {name}! "
        "Expected={expected}, Actual={actual} "
        "(continuing best-effort string matching; use --show-untranslated to inspect new strings)"
    ),
    "embedded_sync": " | synced embedded 64-bit BINRES x{count}",
    "rdata_info": " | .rdata: {inplace} in-place, {reloc} relocated ({refs} refs)",
    "rdata_skip_warn": "  [!] WARNING: Skipped {count} overflow/shared .rdata string(s) with no locatable refs: {samples}",
    "exe_ok": (
        "  [OK] {src} (v{ver}) -> {dst} "
        "| resources {tr}/{total} ({res_cnt} updated, LANGID=0x{lang:04x}){rdata}{extra}"
    ),
    "untranslated_hdr": "       Untranslated resource strings ({count}):",
    "tool_hdr": "=== {name} (target version: {ver}) ===",
    "skip_64": "  [-] 64-bit executable not found: {name} (skipped)",
    "skip_32": "  [-] 32-bit executable not found: {name} (skipped)",
    "skip_hardcoded_only": "  [-] {name} has no Win32 PE UI resources (run with --patch-hardcoded to localize)",
    "out_dir_notice": "Mode: {mode} | Output dir: {out_dir} | Suffix: {suffix}",
    "mode_resource_only": "PE resources only (multi-language LANGID)",
    "mode_hardcoded": "PE resources + hardcoded .rdata patching",
    "arg_dir": "SysinternalsSuite directory (default: {default})",
    "arg_out_dir": "Output directory (default: <dir>/localized when suffix is empty, else <dir>)",
    "arg_locale": "Target locale ID for translations/<locale>/<program>.json (default: zh_CN)",
    "arg_lang_id": "Override Win32 resource LANGID in hex/dec (e.g. 0x0804 for zh_CN)",
    "arg_replace_lang": "Overwrite original 0x0409 resource instead of adding target LANGID alongside it",
    "arg_patch_hardcoded": "Also patch hardcoded UTF-16LE strings in .rdata (and relocate overflow strings via .l10n section); defaults suffix to -<locale>",
    "arg_in_place": "Allow overwriting source executables directly when suffix is empty (creates .bak backup first)",
    "arg_suffix": "Output filename suffix (default: empty for resource-only mode, -<locale> for --patch-hardcoded)",
    "arg_show_untr": "Print unmatched resource strings after localization (useful after suite updates)",
    "arg_dump": "Extract all translatable PE resource strings for the given tool slug as JSON without modifying files",
    "arg_dump_hardcoded": "Extract referenced UTF-16LE .rdata strings for the given tool slug as JSON without modifying files",
    "arg_ui_lang": "Script CLI output language from translations/<lang>/ui.json (default: en)",
    "arg_config": "Path to tools manifest JSON file (default: {default})",
    "arg_list": "List all configured tools from tools.json and exit",
    "dump_not_found": "Error: Could not find {name} in {dir}",
    "batch_desc": "Sysinternals Suite data-driven PE resource & .rdata localization tool",
    "arg_tools": "Limit run to specific tool slugs (e.g. procexp procmon autoruns)",
    "unknown_tools": "[!] Unknown tool slug(s): {unknown}. Available: {available}",
    "tool_err": "  [ERR] Failed to localize {name}: {err}",
    "batch_done": "Localization finished: {ok} executable(s) generated, {err} error(s)",
    "batch_ver_warn_hdr": "Version mismatch warnings ({count}):",
    "batch_ver_warn_item": "  - {tool} ({file}): expected {expected}, actual {actual}",
    "batch_err_hdr": "Errors:",
}

_ACTIVE_UI_LANG = "en"
_ACTIVE_UI_MESSAGES: Dict[str, str] = dict(DEFAULT_UI_MESSAGES)


def set_ui_lang(lang: str) -> None:
    """Switch CLI output language by loading translations/<lang>/ui.json (fallback: English)."""
    global _ACTIVE_UI_LANG, _ACTIVE_UI_MESSAGES
    _ACTIVE_UI_LANG = lang or "en"
    merged = dict(DEFAULT_UI_MESSAGES)
    if _ACTIVE_UI_LANG != "en":
        ui_file = BASE_DIR / "translations" / _ACTIVE_UI_LANG / "ui.json"
        if ui_file.exists():
            try:
                loaded = json.loads(ui_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if isinstance(k, str) and isinstance(v, str):
                            merged[k] = v
            except Exception:
                pass
    _ACTIVE_UI_MESSAGES = merged


def ui_msg(key: str, **kwargs) -> str:
    """Format a localized CLI message by key."""
    template = _ACTIVE_UI_MESSAGES.get(key, DEFAULT_UI_MESSAGES[key])
    return template.format(**kwargs)


def peek_ui_lang(argv: List[str]) -> str:
    """Detect --ui-lang early so argparse --help output uses the requested language."""
    for i, arg in enumerate(argv):
        if arg == "--ui-lang" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--ui-lang="):
            return arg.split("=", 1)[1]
    return _ACTIVE_UI_LANG


set_ui_lang(os.environ.get("SYSINTERNALS_L10N_UI_LANG", "en"))
