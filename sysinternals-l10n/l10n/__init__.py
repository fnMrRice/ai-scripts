"""Sysinternals Suite PE resource & .rdata localization package."""

from .i18n import peek_ui_lang, set_ui_lang, ui_msg
from .patcher import (
    LOCALE_TO_LANGID,
    TranslationBundle,
    extract_all_strings,
    find_case_insensitive,
    load_translations,
    localize_exe,
    localize_tool,
    make_localized_name,
    resolve_lang_id,
    verify_pe_resources,
)
from .rdata_patcher import dump_referenced_rdata_strings, parse_pe_info, patch_rdata_strings
from .win32_api import get_file_version, read_binres, read_resources

__all__ = [
    "LOCALE_TO_LANGID",
    "TranslationBundle",
    "dump_referenced_rdata_strings",
    "extract_all_strings",
    "find_case_insensitive",
    "get_file_version",
    "load_translations",
    "localize_exe",
    "localize_tool",
    "make_localized_name",
    "parse_pe_info",
    "patch_rdata_strings",
    "peek_ui_lang",
    "read_binres",
    "read_resources",
    "resolve_lang_id",
    "set_ui_lang",
    "ui_msg",
    "verify_pe_resources",
]
