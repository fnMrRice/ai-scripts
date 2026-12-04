"""Sysinternals Suite PE resource localization package."""

from .i18n import peek_ui_lang, set_ui_lang, ui_msg
from .patcher import (
    extract_all_strings,
    find_case_insensitive,
    load_translations,
    localize_exe,
    localize_tool,
    make_localized_name,
    verify_pe_resources,
)
from .win32_api import get_file_version, read_binres, read_resources

__all__ = [
    "extract_all_strings",
    "find_case_insensitive",
    "get_file_version",
    "load_translations",
    "localize_exe",
    "localize_tool",
    "make_localized_name",
    "peek_ui_lang",
    "read_binres",
    "read_resources",
    "set_ui_lang",
    "ui_msg",
    "verify_pe_resources",
]
