"""High-level orchestration: loading dictionaries, patching PE resources & .rdata, BINRES sync, verification."""

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .i18n import BASE_DIR, ui_msg
from .pe_resources import TranslateContext, transform_dialog, transform_menu, transform_string_table
from .rdata_patcher import parse_pe_info, patch_rdata_strings
from .win32_api import (
    RT_DIALOG,
    RT_MENU,
    RT_STRING,
    get_file_version,
    read_binres,
    read_resources,
    strip_authenticode_signature,
    write_resources,
)

TRANSFORMERS = {
    RT_MENU: ("MENU", transform_menu),
    RT_DIALOG: ("DIALOG", transform_dialog),
    RT_STRING: ("STRING", transform_string_table),
}

# Standard Win32 LANGID mapping for multi-language PE resource injection
LOCALE_TO_LANGID: Dict[str, int] = {
    "zh_CN": 0x0804,
    "zh-CN": 0x0804,
    "zh_TW": 0x0404,
    "zh-TW": 0x0404,
    "zh_HK": 0x0C04,
    "zh-HK": 0x0C04,
    "ja_JP": 0x0411,
    "ja": 0x0411,
    "ko_KR": 0x0412,
    "ko": 0x0412,
    "en_US": 0x0409,
    "en": 0x0409,
    "de_DE": 0x0407,
    "fr_FR": 0x040C,
    "es_ES": 0x0C0A,
    "ru_RU": 0x0419,
    "pt_BR": 0x0416,
}


@dataclass
class TranslationBundle:
    resources: Dict[str, str]
    hardcoded: Dict[str, str]
    hardcoded_ansi: Dict[str, str]


def resolve_lang_id(locale: str, explicit_lang_id: Optional[int] = None) -> int:
    if explicit_lang_id is not None:
        return explicit_lang_id
    return LOCALE_TO_LANGID.get(locale, 0x0409)


def pe_body_fingerprint(data: bytes) -> Optional[str]:
    """Hash .text + .rdata sections (ignoring Authenticode signature & CheckSum differences)."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        return None
    try:
        pe = parse_pe_info(data)
    except Exception:
        return None
    h = hashlib.sha256()
    for name in (".text", ".rdata"):
        sec = pe.section_by_name(name)
        if sec is not None:
            h.update(data[sec.rptr : sec.rptr + sec.rsize])
    return h.hexdigest()


def make_localized_name(exe_name: str, suffix: str = "") -> str:
    if not suffix:
        return exe_name
    p = Path(exe_name)
    return f"{p.stem}{suffix}{p.suffix}"


def find_case_insensitive(directory: Path, filename: Optional[str]) -> Optional[Path]:
    if not filename:
        return None
    direct = directory / filename
    if direct.exists():
        return direct
    target = filename.lower()
    for entry in directory.iterdir():
        if entry.is_file() and entry.name.lower() == target:
            return entry
    return None


def load_translations(slug: str, locale: str = "zh_CN", dict_path: Optional[Path] = None) -> TranslationBundle:
    """
    Load translation JSON from translations/<locale>/<slug>.json or custom path.
    Supports structured {"resources": {...}, "hardcoded": {...}} as well as legacy flat dicts.
    """
    path = dict_path if dict_path is not None else (BASE_DIR / "translations" / locale / f"{slug}.json")
    if not path.exists():
        raise FileNotFoundError(ui_msg("dict_not_found", path=path))
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(ui_msg("dict_invalid", path=path))

    if "resources" in data or "hardcoded" in data or "hardcoded_ansi" in data:
        res_map = data.get("resources") or {}
        hc_map = data.get("hardcoded") or {}
        hc_ansi_map = data.get("hardcoded_ansi") or {}
        if not isinstance(res_map, dict) or not isinstance(hc_map, dict) or not isinstance(hc_ansi_map, dict):
            raise ValueError(ui_msg("dict_invalid", path=path))
        return TranslationBundle(
            resources={str(k): str(v) for k, v in res_map.items()},
            hardcoded={str(k): str(v) for k, v in hc_map.items()},
            hardcoded_ansi={str(k): str(v) for k, v in hc_ansi_map.items()},
        )

    # Backward compatibility for flat {en: translated} JSON
    return TranslationBundle(
        resources={str(k): str(v) for k, v in data.items()},
        hardcoded={},
        hardcoded_ansi={},
    )


def extract_all_strings(exe_path: str) -> Dict[str, List[str]]:
    """Extract all translatable strings from MENU, DIALOG, and STRING resources."""
    result: Dict[str, List[str]] = {"MENU": [], "DIALOG": [], "STRING": []}
    for rtype, _, _, data in read_resources(exe_path):
        label, fn = TRANSFORMERS[rtype]
        ctx = TranslateContext({}, collect_only=True)
        fn(data, ctx)
        result[label].extend(ctx.seen)
    return result


def verify_pe_resources(exe_path: str) -> Tuple[bool, str]:
    """Re-parse every MENU, DIALOG, and STRING resource to verify binary integrity."""
    try:
        items = read_resources(exe_path)
        for rtype, rname, _, data in items:
            _, fn = TRANSFORMERS[rtype]
            ctx = TranslateContext({}, collect_only=True)
            rebuilt = fn(data, ctx)
            if len(rebuilt) < 2 and len(data) >= 2:
                return False, f"Unexpected empty rebuild for {rtype}/{rname}"
        return True, f"Verified {len(items)} UI resources"
    except Exception as exc:
        return False, str(exc)


def localize_exe(
    src_path: Path,
    dst_path: Path,
    bundle: TranslationBundle,
    expected_version: str,
    locale: str = "zh_CN",
    target_lang_id: int = 0x0804,
    replace_lang: bool = False,
    patch_hardcoded: bool = False,
    embedded_replace: Optional[Tuple[str, bytes]] = None,
    show_untranslated: bool = False,
    backup_if_inplace: bool = True,
) -> Dict:
    """
    Copy src_path -> dst_path, strip invalid signature, update PE UI resources
    (either adding target_lang_id alongside original language or replacing in-place),
    optionally patch hardcoded .rdata strings (in-place or via appended .l10n section),
    and run binary verification.
    """
    actual_version = get_file_version(str(src_path))
    version_mismatch = bool(expected_version and actual_version != expected_version)
    if version_mismatch:
        print(ui_msg("version_warn", name=src_path.name, expected=expected_version, actual=actual_version))

    # Pick one source language per (rtype, rname) — prefer 0x0409 (en-US)
    raw_items = read_resources(str(src_path))
    by_key: Dict[Tuple, List[Tuple[int, bytes]]] = {}
    for rtype, rname, lid, data in raw_items:
        by_key.setdefault((rtype, rname), []).append((lid, data))

    updates = []
    total_seen = 0
    total_translated = 0
    all_untranslated: Set[str] = set()

    for (rtype, rname), variants in by_key.items():
        # Prefer en-US (0x0409) as source template when multiple languages already exist
        src_lid, data = next(((l, d) for l, d in variants if l == 0x0409), variants[0])
        _, fn = TRANSFORMERS[rtype]
        ctx = TranslateContext(bundle.resources, collect_only=False)
        new_data = fn(data, ctx)
        total_seen += len(ctx.seen)
        total_translated += ctx.translated_count
        all_untranslated.update(ctx.untranslated)
        if ctx.changed:
            write_lid = src_lid if replace_lang else target_lang_id
            updates.append((rtype, rname, write_lid, new_data))

    embedded_synced = 0
    if embedded_replace is not None:
        orig_fp, localized_64_bytes = embedded_replace
        for rname, lid, raw in read_binres(str(src_path)):
            if pe_body_fingerprint(raw) == orig_fp:
                updates.append(("BINRES", rname, lid, localized_64_bytes))
                embedded_synced += 1

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    if dst_path.resolve() == src_path.resolve() and backup_if_inplace:
        bak = src_path.with_suffix(src_path.suffix + ".bak")
        if not bak.exists():
            shutil.copy2(src_path, bak)

    tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")
    shutil.copy2(src_path, tmp_path)

    rdata_stats = None
    try:
        strip_authenticode_signature(str(tmp_path))
        if updates:
            write_resources(str(tmp_path), updates)

        # IMPORTANT: Patch .rdata / append .l10n AFTER UpdateResourceW finishes
        if patch_hardcoded and (bundle.hardcoded or bundle.hardcoded_ansi):
            rdata_stats = patch_rdata_strings(tmp_path, bundle.hardcoded, bundle.hardcoded_ansi, locale=locale)

        verified, vmsg = verify_pe_resources(str(tmp_path))
        if not verified:
            raise RuntimeError(f"Resource verification failed for {tmp_path}: {vmsg}")

        os.replace(tmp_path, dst_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise

    rdata_msg = ""
    if rdata_stats is not None:
        rdata_msg = ui_msg(
            "rdata_info",
            inplace=rdata_stats["in_place"],
            reloc=rdata_stats["relocated"],
            refs=rdata_stats["refs_redirected"],
        )
        if rdata_stats["skipped_no_ref"]:
            samples = ", ".join(repr(s) for s in rdata_stats["skipped_no_ref"][:5])
            print(ui_msg("rdata_skip_warn", count=len(rdata_stats["skipped_no_ref"]), samples=samples))

    extra = ui_msg("embedded_sync", count=embedded_synced) if embedded_synced else ""
    written_lang = 0x0409 if replace_lang else target_lang_id
    print(
        ui_msg(
            "exe_ok",
            src=src_path.name,
            ver=actual_version,
            dst=dst_path.name,
            tr=total_translated,
            total=total_seen,
            res_cnt=len(updates),
            lang=written_lang,
            rdata=rdata_msg,
            extra=extra,
        )
    )
    if show_untranslated and all_untranslated:
        print(ui_msg("untranslated_hdr", count=len(all_untranslated)))
        for s in sorted(all_untranslated):
            print(f"         {s!r}")

    return {
        "src": str(src_path),
        "dst": str(dst_path),
        "version": actual_version,
        "version_mismatch": version_mismatch,
        "seen": total_seen,
        "translated": total_translated,
        "untranslated": sorted(all_untranslated),
        "embedded_synced": embedded_synced,
        "rdata": rdata_stats,
    }


def localize_tool(
    tool_name: str,
    expected_version: str,
    exe_32: Optional[str],
    exe_64: Optional[str],
    bundle: TranslationBundle,
    suite_dir: Path,
    out_dir: Optional[Path] = None,
    suffix: str = "",
    locale: str = "zh_CN",
    target_lang_id: int = 0x0804,
    replace_lang: bool = False,
    patch_hardcoded: bool = False,
    show_untranslated: bool = False,
) -> List[Dict]:
    """Localize 64-bit first, then 32-bit (auto-syncing embedded 64-bit BINRES if present)."""
    out_dir = out_dir or suite_dir
    results: List[Dict] = []
    print(ui_msg("tool_hdr", name=tool_name, ver=expected_version))

    if not bundle.resources and not patch_hardcoded:
        print(ui_msg("skip_hardcoded_only", name=tool_name))
        return results

    embedded_replace = None

    path_64 = find_case_insensitive(suite_dir, exe_64)
    if exe_64:
        if path_64:
            dst_64 = out_dir / make_localized_name(path_64.name, suffix)
            orig_64_fp = pe_body_fingerprint(path_64.read_bytes())
            results.append(
                localize_exe(
                    path_64,
                    dst_64,
                    bundle,
                    expected_version,
                    locale=locale,
                    target_lang_id=target_lang_id,
                    replace_lang=replace_lang,
                    patch_hardcoded=patch_hardcoded,
                    show_untranslated=show_untranslated,
                )
            )
            if orig_64_fp:
                embedded_replace = (orig_64_fp, dst_64.read_bytes())
        else:
            print(ui_msg("skip_64", name=exe_64))

    path_32 = find_case_insensitive(suite_dir, exe_32)
    if exe_32:
        if path_32:
            dst_32 = out_dir / make_localized_name(path_32.name, suffix)
            results.append(
                localize_exe(
                    path_32,
                    dst_32,
                    bundle,
                    expected_version,
                    locale=locale,
                    target_lang_id=target_lang_id,
                    replace_lang=replace_lang,
                    patch_hardcoded=patch_hardcoded,
                    embedded_replace=embedded_replace,
                    show_untranslated=show_untranslated,
                )
            )
        else:
            print(ui_msg("skip_32", name=exe_32))

    return results
