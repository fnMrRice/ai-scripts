"""Built-in CLI UI i18n support (defaults to English; loads translations/ui/<lang>.json)."""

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
    "exe_ok": (
        "  [OK] {src} (v{ver}) -> {dst} "
        "| localized {tr}/{total} strings ({res_cnt} resources updated){extra}"
    ),
    "untranslated_hdr": "       Untranslated strings ({count}):",
    "tool_hdr": "=== {name} (target version: {ver}) ===",
    "skip_64": "  [-] 64-bit executable not found: {name} (skipped)",
    "skip_32": "  [-] 32-bit executable not found: {name} (skipped)",
    "arg_dir": "SysinternalsSuite directory (default: {default})",
    "arg_out_dir": "Output directory (default: same as --dir)",
    "arg_locale": "Target locale ID used for translations/<locale>/<program>.json (default: zh_CN)",
    "arg_suffix": "Output filename suffix (default: -<locale>, e.g. -zh_CN)",
    "arg_show_untr": "Print unmatched strings after localization (useful after suite updates)",
    "arg_dump": "Extract all translatable resource strings for the given tool slug as JSON without modifying files",
    "arg_ui_lang": "Script CLI output language from translations/<lang>/ui.json (default: en)",
    "arg_config": "Path to tools manifest JSON file (default: {default})",
    "arg_list": "List all configured tools from tools.json and exit",
    "dump_not_found": "Error: Could not find {name} in {dir}",
    "batch_desc": "Sysinternals Suite data-driven PE resource localization tool",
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
    """Switch CLI output language by loading translations/ui/<lang>.json (fallback: English)."""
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
