#!/usr/bin/env python3
"""
Sysinternals Suite Data-Driven PE Resource & .rdata Localization Runner.

Modes:
  - Default (resource-only): Adds target LANGID PE resources (e.g. 0x0804 for zh_CN)
    alongside original 0x0409 resources. No filename suffix is added by default (outputs
    to <dir>/localized/ so originals remain untouched, unless --in-place or --out-dir is given).
  - Hardcoded mode (--patch-hardcoded): Also patches hardcoded UTF-16LE strings in .rdata
    (in-place when shorter/equal, or relocated into a new .l10n section with code/.reloc
    pointer redirection when longer). Defaults filename suffix to -<locale> (e.g. -zh_CN).
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from l10n import (
    dump_referenced_rdata_strings,
    extract_all_strings,
    find_case_insensitive,
    get_file_version,
    load_translations,
    localize_tool,
    peek_ui_lang,
    resolve_lang_id,
    set_ui_lang,
    ui_msg,
)


def load_manifest(config_path: Path) -> List[Dict]:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("tools"), list):
        return data["tools"]
    if isinstance(data, list):
        return data
    raise ValueError(f"Invalid manifest format in {config_path}")


def resolve_translation_path(entry: Dict, config_dir: Path, locale: str) -> Path:
    tmpl = entry.get("translation_file") or "translations/{locale}/{slug}.json"
    rel = tmpl.format(locale=locale, slug=entry["slug"])
    p = Path(rel)
    return p if p.is_absolute() else (config_dir / p)


def main() -> None:
    set_ui_lang(peek_ui_lang(sys.argv[1:]))

    default_dir = SCRIPT_DIR.parent
    default_config = SCRIPT_DIR / "tools.json"

    parser = argparse.ArgumentParser(description=ui_msg("batch_desc"))
    parser.add_argument("--config", "-c", type=Path, default=default_config, help=ui_msg("arg_config", default=default_config))
    parser.add_argument("--dir", "-d", type=Path, default=default_dir, help=ui_msg("arg_dir", default=default_dir))
    parser.add_argument("--out-dir", "-o", type=Path, default=None, help=ui_msg("arg_out_dir"))
    parser.add_argument("--locale", "-l", default="zh_CN", help=ui_msg("arg_locale"))
    parser.add_argument("--lang-id", type=lambda v: int(v, 0), default=None, help=ui_msg("arg_lang_id"))
    parser.add_argument("--replace-lang", action="store_true", help=ui_msg("arg_replace_lang"))
    parser.add_argument("--patch-hardcoded", action="store_true", help=ui_msg("arg_patch_hardcoded"))
    parser.add_argument("--in-place", action="store_true", help=ui_msg("arg_in_place"))
    parser.add_argument("--suffix", default=None, help=ui_msg("arg_suffix"))
    parser.add_argument("--tools", nargs="*", default=None, help=ui_msg("arg_tools"))
    parser.add_argument("--show-untranslated", action="store_true", help=ui_msg("arg_show_untr"))
    parser.add_argument("--dump", metavar="SLUG", default=None, help=ui_msg("arg_dump"))
    parser.add_argument("--dump-hardcoded", metavar="SLUG", default=None, help=ui_msg("arg_dump_hardcoded"))
    parser.add_argument("--list", action="store_true", help=ui_msg("arg_list"))
    parser.add_argument("--ui-lang", default=peek_ui_lang(sys.argv[1:]), help=ui_msg("arg_ui_lang"))
    args = parser.parse_args()
    set_ui_lang(args.ui_lang)

    manifest = load_manifest(args.config)
    config_dir = args.config.resolve().parent
    by_slug = {e["slug"].lower(): e for e in manifest}

    if args.list:
        for e in manifest:
            exes = ", ".join(x for x in (e.get("exe_32"), e.get("exe_64")) if x)
            tr_rel = e.get("translation_file", f"translations/{{locale}}/{e['slug']}.json")
            print(f"{e['slug']:12s} | {e['name']:18s} | v{e['expected_version']:10s} | {exes:36s} | {tr_rel}")
        return

    if args.dump or args.dump_hardcoded:
        slug = (args.dump or args.dump_hardcoded).lower()
        if slug not in by_slug:
            print(ui_msg("unknown_tools", unknown=[slug], available=sorted(by_slug.keys())), file=sys.stderr)
            sys.exit(1)
        entry = by_slug[slug]
        target = find_case_insensitive(args.dir, entry.get("exe_64") or entry.get("exe_32"))
        if not target:
            print(ui_msg("dump_not_found", name=entry.get("exe_64") or entry.get("exe_32"), dir=args.dir), file=sys.stderr)
            sys.exit(1)
        if args.dump:
            print(json.dumps({
                "slug": entry["slug"],
                "name": entry["name"],
                "file": target.name,
                "version": get_file_version(str(target)),
                "resources": extract_all_strings(str(target)),
            }, ensure_ascii=False, indent=2))
        else:
            print(json.dumps({
                "slug": entry["slug"],
                "name": entry["name"],
                "file": target.name,
                "version": get_file_version(str(target)),
                "hardcoded_candidates": dump_referenced_rdata_strings(str(target)),
            }, ensure_ascii=False, indent=2))
        return

    selected = manifest
    if args.tools:
        wanted = [t.lower() for t in args.tools]
        unknown = [t for t in wanted if t not in by_slug]
        if unknown:
            print(ui_msg("unknown_tools", unknown=unknown, available=sorted(by_slug.keys())), file=sys.stderr)
            sys.exit(1)
        selected = [by_slug[t] for t in wanted]

    # Default suffix & output directory rules:
    # - Resource-only mode: no suffix (multi-language PE resources); write to <dir>/localized/ unless --out-dir or --in-place
    # - Hardcoded (.rdata) mode: default suffix -<locale> (single-language binary); write to <dir> unless --out-dir
    if args.suffix is not None:
        suffix = args.suffix
    else:
        suffix = f"-{args.locale}" if args.patch_hardcoded else ""

    if args.out_dir is not None:
        out_dir = args.out_dir
    elif suffix == "" and not args.in_place:
        out_dir = args.dir / "localized"
    else:
        out_dir = args.dir

    target_lang_id = resolve_lang_id(args.locale, args.lang_id)
    # In --patch-hardcoded mode, replace original language resource by default so UI matches patched .rdata on any OS locale
    replace_lang = args.replace_lang or args.patch_hardcoded

    mode_label = ui_msg("mode_hardcoded" if args.patch_hardcoded else "mode_resource_only")
    print(ui_msg("out_dir_notice", mode=mode_label, out_dir=out_dir, suffix=suffix or "(none)"))

    all_results = []
    version_warnings = []
    errors = []

    for entry in selected:
        try:
            tr_path = resolve_translation_path(entry, config_dir, args.locale)
            bundle = load_translations(entry["slug"], args.locale, dict_path=tr_path)
            res = localize_tool(
                tool_name=entry["name"],
                expected_version=entry.get("expected_version", ""),
                exe_32=entry.get("exe_32"),
                exe_64=entry.get("exe_64"),
                bundle=bundle,
                suite_dir=args.dir,
                out_dir=out_dir,
                suffix=suffix,
                locale=args.locale,
                target_lang_id=target_lang_id,
                replace_lang=replace_lang,
                patch_hardcoded=args.patch_hardcoded,
                show_untranslated=args.show_untranslated,
            )
            all_results.extend(res)
            for r in res:
                if r["version_mismatch"]:
                    version_warnings.append((entry["name"], Path(r["src"]).name, entry.get("expected_version", ""), r["version"]))
        except Exception as exc:
            print(ui_msg("tool_err", name=entry["name"], err=exc))
            errors.append((entry["name"], str(exc)))

    print("\n" + "=" * 68)
    print(ui_msg("batch_done", ok=len(all_results), err=len(errors)))
    if version_warnings:
        print(ui_msg("batch_ver_warn_hdr", count=len(version_warnings)))
        for tname, fname, exp, act in version_warnings:
            print(ui_msg("batch_ver_warn_item", tool=tname, file=fname, expected=exp, actual=act))
    if errors:
        print(ui_msg("batch_err_hdr"))
        for tname, err in errors:
            print(f"  - {tname}: {err}")
        sys.exit(1)


if __name__ == "__main__":
    main()
