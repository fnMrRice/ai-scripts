"""
PE .rdata hardcoded string patcher with safe in-place patching and .l10n section relocation.

Supports both UTF-16LE ('hardcoded') and locale ANSI codepage ('hardcoded_ansi') strings.

Strategy for each matched string in .rdata:
  1. Skip known unsafe strings (e.g. Sysinternals ShowEula() strings whose wcslen is baked
     into compile-time constant offsets inside an in-memory DLGTEMPLATE builder).
  2. Verify exact whole-string boundary (not a substring inside a longer string).
  3. Scan all references to .rdata from:
     - PE Base Relocation Table (.reloc): x86 HIGHLOW (32-bit) & x64 DIR64 (64-bit) pointers.
     - x64 .text RIP-relative LEA instructions (REX.W 0x48/0x4C + 0x8D + ModRM[mod=00,rm=101]).
  4. If encoded new bytes fit inside the original buffer AND no reference points inside the
     tail of the string (MSVC /GF string pooling guard): patch in-place and zero-pad.
  5. Otherwise (overflow or tail-shared): allocate the new string in a newly appended read-only
     PE section ('.l10n') and redirect all discovered .reloc and x64 RIP-relative LEA references.
     If no references can be reliably located for an overflow string, skip it safely with a warning.
"""

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

IMAGE_SCN_CNT_INITIALIZED_DATA = 0x00000040
IMAGE_SCN_MEM_READ = 0x40000000

# Sysinternals shared ShowEula() embeds compile-time sizeof(L"...") offsets into its
# runtime DLGTEMPLATE builder. Changing the length of these strings corrupts the EULA dialog.
UNSAFE_RDATA_STRINGS: Set[str] = {
    "Sysinternals License",
    "%s License Agreement",
    "License Agreement",
    "You can also use the /accepteula command-line switch to accept the EULA.",
    "&Agree",
    "&Decline",
    "&Print",
}

LOCALE_TO_ANSI_CP: Dict[str, str] = {
    "zh_CN": "gbk",
    "zh-CN": "gbk",
    "zh_TW": "cp950",
    "zh-TW": "cp950",
    "zh_HK": "cp950",
    "zh-HK": "cp950",
    "ja_JP": "cp932",
    "ja": "cp932",
    "ko_KR": "cp949",
    "ko": "cp949",
}


def resolve_ansi_encoding(locale: str) -> str:
    return LOCALE_TO_ANSI_CP.get(locale, "cp1252")


@dataclass
class SectionInfo:
    name: str
    vsize: int
    vrva: int
    rsize: int
    rptr: int
    characteristics: int
    header_offset: int


@dataclass
class PEInfo:
    is64: bool
    e_lfanew: int
    num_sections: int
    opt_header_off: int
    opt_header_size: int
    section_table_off: int
    image_base: int
    section_alignment: int
    file_alignment: int
    size_of_image: int
    reloc_rva: int
    reloc_size: int
    sections: List[SectionInfo]

    def section_by_name(self, name: str) -> Optional[SectionInfo]:
        for s in self.sections:
            if s.name == name:
                return s
        return None

    def rva_to_offset(self, rva: int) -> Optional[int]:
        for s in self.sections:
            span = max(s.vsize, s.rsize)
            if s.vrva <= rva < s.vrva + span:
                off = rva - s.vrva
                if off < s.rsize:
                    return s.rptr + off
                return None
        return None


def _align_up(val: int, align: int) -> int:
    return (val + align - 1) & ~(align - 1) if align else val


def parse_pe_info(data: bytes) -> PEInfo:
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError("Not a valid MZ executable")
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[e_lfanew : e_lfanew + 4] != b"PE\x00\x00":
        raise ValueError("Missing PE signature")

    _, num_sec, _, _, _, opt_sz, _ = struct.unpack_from("<HHIIIHH", data, e_lfanew + 4)
    opt_off = e_lfanew + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic == 0x20B:
        is64 = True
        image_base = struct.unpack_from("<Q", data, opt_off + 24)[0]
        dd_off = opt_off + 112
    elif magic == 0x10B:
        is64 = False
        image_base = struct.unpack_from("<I", data, opt_off + 28)[0]
        dd_off = opt_off + 96
    else:
        raise ValueError(f"Unsupported PE optional header magic: 0x{magic:x}")

    sec_align, file_align = struct.unpack_from("<II", data, opt_off + 32)
    size_of_image = struct.unpack_from("<I", data, opt_off + 56)[0]
    reloc_rva, reloc_size = struct.unpack_from("<II", data, dd_off + 5 * 8)

    sec_table_off = opt_off + opt_sz
    sections: List[SectionInfo] = []
    for i in range(num_sec):
        hoff = sec_table_off + i * 40
        raw_name = data[hoff : hoff + 8].rstrip(b"\x00").decode("ascii", errors="replace")
        vsize, vrva, rsize, rptr, _, _, _, _, chars = struct.unpack_from("<IIIIIIHHI", data, hoff + 8)
        sections.append(SectionInfo(raw_name, vsize, vrva, rsize, rptr, chars, hoff))

    return PEInfo(
        is64=is64,
        e_lfanew=e_lfanew,
        num_sections=num_sec,
        opt_header_off=opt_off,
        opt_header_size=opt_sz,
        section_table_off=sec_table_off,
        image_base=image_base,
        section_alignment=sec_align,
        file_alignment=file_align,
        size_of_image=size_of_image,
        reloc_rva=reloc_rva,
        reloc_size=reloc_size,
        sections=sections,
    )


def _scan_reloc_refs(data: bytes, pe: PEInfo) -> Dict[int, List[int]]:
    """Map target_rva -> list of file offsets holding an absolute VA listed in .reloc."""
    refs: Dict[int, List[int]] = {}
    if not pe.reloc_rva or not pe.reloc_size:
        return refs
    off = pe.rva_to_offset(pe.reloc_rva)
    if off is None:
        return refs

    pos = off
    end = min(len(data), off + pe.reloc_size)
    expected_type = 10 if pe.is64 else 3  # DIR64 vs HIGHLOW
    ptr_fmt = "<Q" if pe.is64 else "<I"
    ptr_sz = 8 if pe.is64 else 4

    while pos + 8 <= end:
        page_rva, blk_sz = struct.unpack_from("<II", data, pos)
        if blk_sz < 8 or pos + blk_sz > end:
            break
        cnt = (blk_sz - 8) // 2
        for i in range(cnt):
            entry = struct.unpack_from("<H", data, pos + 8 + i * 2)[0]
            if (entry >> 12) == expected_type:
                p_rva = page_rva + (entry & 0xFFF)
                p_off = pe.rva_to_offset(p_rva)
                if p_off is not None and p_off + ptr_sz <= len(data):
                    va = struct.unpack_from(ptr_fmt, data, p_off)[0]
                    target_rva = va - pe.image_base
                    if 0 <= target_rva < pe.size_of_image:
                        refs.setdefault(target_rva, []).append(p_off)
        pos += blk_sz
    return refs


def _scan_x64_rip_lea_refs(data: bytes, pe: PEInfo, rdata_rva_start: int, rdata_rva_end: int) -> Dict[int, List[Tuple[int, int]]]:
    """
    On x64, scan .text for RIP-relative LEA instructions targeting [rdata_rva_start, rdata_rva_end).
    Returns map: target_rva -> list of (instr_next_rva, disp32_file_offset).
    """
    refs: Dict[int, List[Tuple[int, int]]] = {}
    if not pe.is64:
        return refs
    text_sec = pe.section_by_name(".text")
    if text_sec is None:
        return refs

    text = data[text_sec.rptr : text_sec.rptr + text_sec.rsize]
    n = len(text)
    base_rva = text_sec.vrva
    base_off = text_sec.rptr

    for i in range(n - 7):
        b0 = text[i]
        if (b0 == 0x48 or b0 == 0x4C) and text[i + 1] == 0x8D and (text[i + 2] & 0xC7) == 0x05:
            disp = struct.unpack_from("<i", text, i + 3)[0]
            next_rva = base_rva + i + 7
            target = next_rva + disp
            if rdata_rva_start <= target < rdata_rva_end:
                refs.setdefault(target, []).append((next_rva, base_off + i + 3))
    return refs


def _iter_exact_utf16_matches(rdata: bytes, rdata_rva: int, needle: str, all_ref_rvas: Set[int]) -> List[Tuple[int, int]]:
    pat = needle.encode("utf-16le") + b"\x00\x00"
    results: List[Tuple[int, int]] = []
    start = 0
    while True:
        idx = rdata.find(pat, start)
        if idx < 0:
            break
        start = idx + 2
        if idx & 1:
            continue
        rva = rdata_rva + idx
        if rva in all_ref_rvas or idx == 0 or rdata[idx - 2 : idx] == b"\x00\x00":
            results.append((idx, rva))
    return results


def _iter_exact_ascii_matches(rdata: bytes, rdata_rva: int, needle: str, all_ref_rvas: Set[int]) -> List[Tuple[int, int]]:
    pat = needle.encode("ascii") + b"\x00"
    results: List[Tuple[int, int]] = []
    start = 0
    while True:
        idx = rdata.find(pat, start)
        if idx < 0:
            break
        start = idx + 1
        rva = rdata_rva + idx
        if rva in all_ref_rvas or idx == 0 or rdata[idx - 1] == 0:
            results.append((idx, rva))
    return results


def dump_referenced_rdata_strings(exe_path: str, min_len: int = 2, max_len: int = 200) -> Dict[str, List[str]]:
    """Extract unique referenced UTF-16LE and ASCII strings from .rdata."""
    data = Path(exe_path).read_bytes()
    pe = parse_pe_info(data)
    rd_sec = pe.section_by_name(".rdata")
    if rd_sec is None:
        return {"utf16": [], "ascii": []}

    rd = data[rd_sec.rptr : rd_sec.rptr + rd_sec.rsize]
    rd_start, rd_end = rd_sec.vrva, rd_sec.vrva + rd_sec.rsize

    reloc_refs = _scan_reloc_refs(data, pe)
    rip_refs = _scan_x64_rip_lea_refs(data, pe, rd_start, rd_end)
    candidate_rvas = sorted(
        rva for rva in (set(reloc_refs.keys()) | set(rip_refs.keys()))
        if rd_start <= rva < rd_end
    )

    seen_u16: Set[str] = set()
    u16_list: List[str] = []
    seen_asc: Set[str] = set()
    asc_list: List[str] = []

    for rva in candidate_rvas:
        off = rva - rd_start
        # Try UTF-16LE
        if (off & 1) == 0:
            end = off
            limit = min(len(rd), off + max_len * 2)
            while end + 2 <= limit:
                if rd[end] == 0 and rd[end + 1] == 0:
                    break
                end += 2
            if end + 2 <= len(rd) and rd[end : end + 2] == b"\x00\x00":
                try:
                    s = rd[off:end].decode("utf-16le")
                    if len(s) >= min_len and all((0x20 <= ord(c) <= 0x7E) or c in "\r\n\t" for c in s):
                        if s not in seen_u16:
                            seen_u16.add(s)
                            u16_list.append(s)
                        continue
                except UnicodeDecodeError:
                    pass

        # Try ASCII
        end_a = rd.find(b"\x00", off, min(len(rd), off + max_len))
        if end_a > off and end_a - off >= min_len:
            raw_a = rd[off:end_a]
            if all((0x20 <= b <= 0x7E) or b in (9, 10, 13) for b in raw_a):
                sa = raw_a.decode("ascii")
                if sa not in seen_asc:
                    seen_asc.add(sa)
                    asc_list.append(sa)

    return {"utf16": u16_list, "ascii": asc_list}


def _append_l10n_section(buf: bytearray, pe: PEInfo, payload: bytes) -> Tuple[int, int]:
    """Append a new read-only PE section '.l10n' containing payload."""
    first_raw = min(s.rptr for s in pe.sections if s.rptr > 0)
    new_hdr_off = pe.section_table_off + pe.num_sections * 40
    if new_hdr_off + 40 > first_raw:
        raise RuntimeError("Insufficient PE header slack to append '.l10n' section")

    last_sec = max(pe.sections, key=lambda s: s.vrva)
    new_rva = _align_up(last_sec.vrva + max(last_sec.vsize, last_sec.rsize), pe.section_alignment)

    raw_ptr = _align_up(len(buf), pe.file_alignment)
    if raw_ptr > len(buf):
        buf.extend(b"\x00" * (raw_ptr - len(buf)))

    vsize = len(payload)
    rsize = _align_up(max(vsize, 1), pe.file_alignment)
    buf.extend(payload)
    if rsize > vsize:
        buf.extend(b"\x00" * (rsize - vsize))

    sec_hdr = struct.pack(
        "<8sIIIIIIHHI",
        b".l10n\x00\x00\x00",
        vsize,
        new_rva,
        rsize,
        raw_ptr,
        0,
        0,
        0,
        0,
        IMAGE_SCN_CNT_INITIALIZED_DATA | IMAGE_SCN_MEM_READ,
    )
    buf[new_hdr_off : new_hdr_off + 40] = sec_hdr

    new_num_sec = pe.num_sections + 1
    new_size_of_image = _align_up(new_rva + vsize, pe.section_alignment)
    struct.pack_into("<H", buf, pe.e_lfanew + 6, new_num_sec)
    struct.pack_into("<I", buf, pe.opt_header_off + 56, new_size_of_image)
    struct.pack_into("<I", buf, pe.opt_header_off + 64, 0)

    return new_rva, raw_ptr


def patch_rdata_strings(
    exe_path: Path,
    hardcoded_utf16: Dict[str, str],
    hardcoded_ansi: Optional[Dict[str, str]] = None,
    locale: str = "zh_CN",
) -> Dict:
    """
    Patch hardcoded UTF-16LE (and optional ANSI) strings in .rdata of exe_path in-place,
    or relocate overflow / tail-shared strings into a newly appended '.l10n' section and
    redirect code/.reloc references.
    """
    hardcoded_ansi = hardcoded_ansi or {}
    stats = {
        "in_place": 0,
        "relocated": 0,
        "skipped_no_ref": [],
        "skipped_unsafe": [],
        "not_found": [],
        "refs_redirected": 0,
        "section_added": False,
    }
    if not hardcoded_utf16 and not hardcoded_ansi:
        return stats

    raw = exe_path.read_bytes()
    pe = parse_pe_info(raw)
    rd_sec = pe.section_by_name(".rdata")
    if rd_sec is None:
        return stats

    rd_start, rd_end = rd_sec.vrva, rd_sec.vrva + rd_sec.rsize
    rdata_bytes = raw[rd_sec.rptr : rd_sec.rptr + rd_sec.rsize]

    reloc_refs = _scan_reloc_refs(raw, pe)
    rip_refs = _scan_x64_rip_lea_refs(raw, pe, rd_start, rd_end)
    all_ref_rvas = set(reloc_refs.keys()) | set(rip_refs.keys())

    buf = bytearray(raw)
    reloc_queue: List[Tuple[int, bytes, List[int], List[Tuple[int, int]]]] = []
    patched_rvas: Set[int] = set()

    def _queue_entries(mapping: Dict[str, str], is_utf16: bool) -> None:
        ansi_cp = resolve_ansi_encoding(locale)
        step = 2 if is_utf16 else 1
        for src_text, dst_text in mapping.items():
            if not src_text or dst_text == src_text:
                continue
            if src_text in UNSAFE_RDATA_STRINGS:
                stats["skipped_unsafe"].append(src_text)
                continue
            if is_utf16:
                matches = _iter_exact_utf16_matches(rdata_bytes, rd_start, src_text, all_ref_rvas)
                old_encoded = src_text.encode("utf-16le") + b"\x00\x00"
                new_encoded = dst_text.encode("utf-16le") + b"\x00\x00"
            else:
                matches = _iter_exact_ascii_matches(rdata_bytes, rd_start, src_text, all_ref_rvas)
                old_encoded = src_text.encode("ascii") + b"\x00"
                new_encoded = dst_text.encode(ansi_cp, errors="replace") + b"\x00"

            if not matches:
                stats["not_found"].append(src_text)
                continue

            for rd_off, str_rva in matches:
                if str_rva in patched_rvas:
                    continue
                tail_shared = any(
                    r in all_ref_rvas for r in range(str_rva + step, str_rva + len(old_encoded), step)
                )
                if len(new_encoded) <= len(old_encoded) and not tail_shared:
                    file_off = rd_sec.rptr + rd_off
                    padded = new_encoded + b"\x00" * (len(old_encoded) - len(new_encoded))
                    buf[file_off : file_off + len(old_encoded)] = padded
                    patched_rvas.add(str_rva)
                    stats["in_place"] += 1
                else:
                    r_ptrs = reloc_refs.get(str_rva, [])
                    r_leas = rip_refs.get(str_rva, [])
                    if not r_ptrs and not r_leas:
                        stats["skipped_no_ref"].append(src_text)
                        continue
                    reloc_queue.append((str_rva, new_encoded, r_ptrs, r_leas))
                    patched_rvas.add(str_rva)

    _queue_entries(hardcoded_utf16, is_utf16=True)
    _queue_entries(hardcoded_ansi, is_utf16=False)

    if reloc_queue:
        payload = bytearray()
        offsets_in_sec: List[int] = []
        for _, new_encoded, _, _ in reloc_queue:
            while len(payload) & 3:
                payload.append(0)
            offsets_in_sec.append(len(payload))
            payload.extend(new_encoded)

        new_sec_rva, _ = _append_l10n_section(buf, pe, bytes(payload))
        stats["section_added"] = True
        ptr_fmt = "<Q" if pe.is64 else "<I"

        for (_, _, r_ptrs, r_leas), off_in_sec in zip(reloc_queue, offsets_in_sec):
            target_rva = new_sec_rva + off_in_sec
            target_va = pe.image_base + target_rva

            for p_off in r_ptrs:
                struct.pack_into(ptr_fmt, buf, p_off, target_va)
                stats["refs_redirected"] += 1

            for next_rva, disp_off in r_leas:
                new_disp = target_rva - next_rva
                if not (-0x80000000 <= new_disp <= 0x7FFFFFFF):
                    raise OverflowError(f"x64 RIP-relative displacement overflow: {new_disp}")
                struct.pack_into("<i", buf, disp_off, new_disp)
                stats["refs_redirected"] += 1

            stats["relocated"] += 1

    if stats["in_place"] > 0 or stats["relocated"] > 0:
        parse_pe_info(bytes(buf))
        exe_path.write_bytes(bytes(buf))

    return stats
