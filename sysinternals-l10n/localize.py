#!/usr/bin/env python3
"""
Sysinternals Suite Data-Driven PE Resource Localization Runner.

Reads program definitions (name, expected_version, exe_32, exe_64, translation_file)
from tools.json and localizes all or selected tools in one invocation.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from l10n import (
    extract_all_strings,
    find_case_insensitive,
    get_file_version,
    load_translations,
    localize_tool,
    peek_ui_lang,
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
    parser.add_argument("--suffix", default=None, help=ui_msg("arg_suffix"))
    parser.add_argument("--tools", nargs="*", default=None, help=ui_msg("arg_tools"))
    parser.add_argument("--show-untranslated", action="store_true", help=ui_msg("arg_show_untr"))
    parser.add_argument("--dump", metavar="SLUG", default=None, help=ui_msg("arg_dump"))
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

    if args.dump:
        slug = args.dump.lower()
        if slug not in by_slug:
            print(ui_msg("unknown_tools", unknown=[slug], available=sorted(by_slug.keys())), file=sys.stderr)
            sys.exit(1)
        entry = by_slug[slug]
        target = find_case_insensitive(args.dir, entry.get("exe_64") or entry.get("exe_32"))
        if not target:
            print(ui_msg("dump_not_found", name=entry.get("exe_64") or entry.get("exe_32"), dir=args.dir), file=sys.stderr)
            sys.exit(1)
        print(json.dumps({
            "slug": entry["slug"],
            "name": entry["name"],
            "file": target.name,
            "version": get_file_version(str(target)),
            "strings": extract_all_strings(str(target)),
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

    suffix = args.suffix if args.suffix is not None else f"-{args.locale}"
    all_results = []
    version_warnings = []
    errors = []

    for entry in selected:
        try:
            tr_path = resolve_translation_path(entry, config_dir, args.locale)
            translations = load_translations(entry["slug"], args.locale, dict_path=tr_path)
            res = localize_tool(
                tool_name=entry["name"],
                expected_version=entry.get("expected_version", ""),
                exe_32=entry.get("exe_32"),
                exe_64=entry.get("exe_64"),
                translations=translations,
                suite_dir=args.dir,
                out_dir=args.out_dir,
                suffix=suffix,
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
