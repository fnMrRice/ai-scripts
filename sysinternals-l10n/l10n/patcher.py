"""High-level orchestration: loading dictionaries, patching EXEs, BINRES sync, and verification."""

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .i18n import BASE_DIR, ui_msg
from .pe_resources import TranslateContext, transform_dialog, transform_menu, transform_string_table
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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_localized_name(exe_name: str, suffix: str = "-zh_CN") -> str:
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


def load_translations(slug: str, locale: str = "zh_CN", dict_path: Optional[Path] = None) -> Dict[str, str]:
    """Load translation dictionary JSON from translations/<locale>/<slug>.json or custom path."""
    path = dict_path if dict_path is not None else (BASE_DIR / "translations" / locale / f"{slug}.json")
    if not path.exists():
        raise FileNotFoundError(ui_msg("dict_not_found", path=path))
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(ui_msg("dict_invalid", path=path))
    return {str(k): str(v) for k, v in data.items()}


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
    translations: Dict[str, str],
    expected_version: str,
    embedded_replace: Optional[Tuple[str, bytes]] = None,
    show_untranslated: bool = False,
) -> Dict:
    """Copy src_path -> dst_path, strip invalid signature, update UI resources & embedded BINRES, and verify."""
    actual_version = get_file_version(str(src_path))
    version_mismatch = bool(expected_version and actual_version != expected_version)
    if version_mismatch:
        print(ui_msg("version_warn", name=src_path.name, expected=expected_version, actual=actual_version))

    updates = []
    total_seen = 0
    total_translated = 0
    all_untranslated: Set[str] = set()

    for rtype, rname, lid, data in read_resources(str(src_path)):
        _, fn = TRANSFORMERS[rtype]
        ctx = TranslateContext(translations, collect_only=False)
        new_data = fn(data, ctx)
        total_seen += len(ctx.seen)
        total_translated += ctx.translated_count
        all_untranslated.update(ctx.untranslated)
        if ctx.changed:
            updates.append((rtype, rname, lid, new_data))

    embedded_synced = 0
    if embedded_replace is not None:
        orig_sha256, localized_64_bytes = embedded_replace
        for rname, lid, raw in read_binres(str(src_path)):
            if hashlib.sha256(raw).hexdigest() == orig_sha256:
                updates.append(("BINRES", rname, lid, localized_64_bytes))
                embedded_synced += 1

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_suffix(dst_path.suffix + ".tmp")
    shutil.copy2(src_path, tmp_path)

    try:
        strip_authenticode_signature(str(tmp_path))
        write_resources(str(tmp_path), updates)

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

    extra = ui_msg("embedded_sync", count=embedded_synced) if embedded_synced else ""
    print(
        ui_msg(
            "exe_ok",
            src=src_path.name,
            ver=actual_version,
            dst=dst_path.name,
            tr=total_translated,
            total=total_seen,
            res_cnt=len(updates),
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
    }


def localize_tool(
    tool_name: str,
    expected_version: str,
    exe_32: Optional[str],
    exe_64: Optional[str],
    translations: Dict[str, str],
    suite_dir: Path,
    out_dir: Optional[Path] = None,
    suffix: str = "-zh_CN",
    show_untranslated: bool = False,
) -> List[Dict]:
    """Localize 64-bit first, then 32-bit (auto-syncing embedded 64-bit BINRES if present)."""
    out_dir = out_dir or suite_dir
    results: List[Dict] = []
    print(ui_msg("tool_hdr", name=tool_name, ver=expected_version))

    embedded_replace = None

    path_64 = find_case_insensitive(suite_dir, exe_64)
    if exe_64:
        if path_64:
            dst_64 = out_dir / make_localized_name(path_64.name, suffix)
            orig_64_sha = sha256_file(path_64)
            results.append(
                localize_exe(path_64, dst_64, translations, expected_version, show_untranslated=show_untranslated)
            )
            embedded_replace = (orig_64_sha, dst_64.read_bytes())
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
                    translations,
                    expected_version,
                    embedded_replace=embedded_replace,
                    show_untranslated=show_untranslated,
                )
            )
        else:
            print(ui_msg("skip_32", name=exe_32))

    return results
