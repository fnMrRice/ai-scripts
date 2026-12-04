"""Pure-Python binary parsers and rebuilders for Win32 RT_MENU, RT_DIALOG, and RT_STRING."""

import struct
from typing import Dict, List, Set, Tuple

# Standard Win32 dialog control class atom & STATIC non-text styles
ATOM_STATIC = 0x0082
SS_TYPEMASK = 0x0000001F
SS_NON_TEXT_STYLES = {0x03, 0x0E}  # SS_ICON, SS_BITMAP


class TranslateContext:
    """Tracks string lookups, match counts, and unmatched strings during a transform pass."""

    def __init__(self, translations: Dict[str, str], collect_only: bool = False):
        self.translations = translations
        self.collect_only = collect_only
        self.seen: List[str] = []
        self.translated_count = 0
        self.untranslated: Set[str] = set()
        self.changed = False

    def apply(self, text: str) -> str:
        if not text:
            return text
        self.seen.append(text)
        if self.collect_only:
            return text
        if text in self.translations:
            new_text = self.translations[text]
            if new_text != text:
                self.changed = True
                self.translated_count += 1
            return new_text
        self.untranslated.add(text)
        return text


# ---------------------------------------------------------------------------
# Binary UTF-16LE / sz_Or_Ord helpers
# ---------------------------------------------------------------------------
def _read_wstr(buf: bytes, off: int) -> Tuple[str, int]:
    end = off
    n = len(buf)
    while end + 2 <= n:
        if buf[end] == 0 and buf[end + 1] == 0:
            return buf[off:end].decode("utf-16le"), end + 2
        end += 2
    raise ValueError(f"Unterminated UTF-16LE string at offset {off}")


def _encode_wstr(s: str) -> bytes:
    return s.encode("utf-16le") + b"\x00\x00"


def _read_sz_or_ord(buf: bytes, off: int):
    if off + 2 > len(buf):
        raise ValueError(f"Truncated sz_Or_Ord at offset {off}")
    first = struct.unpack_from("<H", buf, off)[0]
    if first == 0x0000:
        return "empty", 0, off + 2
    if first == 0xFFFF:
        if off + 4 > len(buf):
            raise ValueError(f"Truncated ordinal at offset {off}")
        return "ord", struct.unpack_from("<H", buf, off + 2)[0], off + 4
    s, new_off = _read_wstr(buf, off)
    return "str", s, new_off


def _encode_sz_or_ord(kind: str, val) -> bytes:
    if kind == "empty":
        return b"\x00\x00"
    if kind == "ord":
        return struct.pack("<HH", 0xFFFF, val)
    return _encode_wstr(val)


def _align4(out: bytearray) -> None:
    rem = len(out) & 3
    if rem:
        out.extend(b"\x00" * (4 - rem))


def _is_non_text_control(cls_kind: str, cls_val, style: int) -> bool:
    """Skip STATIC controls with SS_ICON / SS_BITMAP whose title is a resource name."""
    is_static = (cls_kind == "ord" and cls_val == ATOM_STATIC) or (
        cls_kind == "str" and str(cls_val).upper() == "STATIC"
    )
    return is_static and (style & SS_TYPEMASK) in SS_NON_TEXT_STYLES


# ---------------------------------------------------------------------------
# RT_MENU (Standard MENU & MENUEX)
# ---------------------------------------------------------------------------
def transform_menu(buf: bytes, ctx: TranslateContext) -> bytes:
    if len(buf) < 4:
        return buf
    ver, offset = struct.unpack_from("<HH", buf, 0)
    out = bytearray(buf[: 4 + offset])
    pos = 4 + offset

    if ver == 0:
        while pos < len(buf):
            if pos + 2 > len(buf):
                out.extend(buf[pos:])
                break
            flags = struct.unpack_from("<H", buf, pos)[0]
            pos += 2
            if flags & 0x0010:  # MF_POPUP
                text, pos = _read_wstr(buf, pos)
                out.extend(struct.pack("<H", flags))
                out.extend(_encode_wstr(ctx.apply(text)))
            else:
                if pos + 2 > len(buf):
                    raise ValueError(f"Truncated MENU item at {pos}")
                item_id = struct.unpack_from("<H", buf, pos)[0]
                pos += 2
                text, pos = _read_wstr(buf, pos)
                out.extend(struct.pack("<HH", flags, item_id))
                out.extend(_encode_wstr(ctx.apply(text)))
        return bytes(out)

    if ver == 1:
        def walk_ex(p: int) -> int:
            while p < len(buf):
                p = (p + 3) & ~3
                _align4(out)
                if p + 14 > len(buf):
                    out.extend(buf[p:])
                    return len(buf)
                dwType, dwState, uId, bResInfo = struct.unpack_from("<IIIH", buf, p)
                p += 14
                text, p = _read_wstr(buf, p)
                out.extend(struct.pack("<IIIH", dwType, dwState, uId, bResInfo))
                out.extend(_encode_wstr(ctx.apply(text)))
                p = (p + 3) & ~3
                _align4(out)
                if bResInfo & 0x01:  # POPUP
                    if p + 4 > len(buf):
                        raise ValueError(f"Truncated MENUEX popup helpId at {p}")
                    help_id = struct.unpack_from("<I", buf, p)[0]
                    p += 4
                    out.extend(struct.pack("<I", help_id))
                    p = walk_ex(p)
                if bResInfo & 0x80:  # LAST item at this level
                    break
            return p

        pos = walk_ex(pos)
        if pos < len(buf):
            out.extend(buf[pos:])
        return bytes(out)

    raise ValueError(f"Unsupported MENU version: {ver}")


# ---------------------------------------------------------------------------
# RT_DIALOG (Standard DLGTEMPLATE & DLGTEMPLATEEX)
# ---------------------------------------------------------------------------
def transform_dialog(buf: bytes, ctx: TranslateContext) -> bytes:
    if len(buf) < 18:
        return buf
    sig1, sig2 = struct.unpack_from("<HH", buf, 0)
    is_ex = sig1 == 1 and sig2 == 0xFFFF
    out = bytearray()

    if is_ex:
        _, _, style, cDlgItems = struct.unpack_from("<IIIH", buf, 4)
        header_len, item_len, font_meta_len, font_mask = 26, 24, 6, (0x40 | 0x48)
    else:
        style, _, cDlgItems = struct.unpack_from("<IIH", buf, 0)
        header_len, item_len, font_meta_len, font_mask = 18, 18, 2, 0x40

    out.extend(buf[:header_len])
    pos = header_len

    m_kind, m_val, pos = _read_sz_or_ord(buf, pos)
    out.extend(_encode_sz_or_ord(m_kind, m_val))

    c_kind, c_val, pos = _read_sz_or_ord(buf, pos)
    out.extend(_encode_sz_or_ord(c_kind, c_val))

    title, pos = _read_wstr(buf, pos)
    out.extend(_encode_wstr(ctx.apply(title)))

    if style & font_mask:
        out.extend(buf[pos : pos + font_meta_len])
        pos += font_meta_len
        typeface, pos = _read_wstr(buf, pos)
        out.extend(_encode_wstr(typeface))

    for _ in range(cDlgItems):
        pos = (pos + 3) & ~3
        _align4(out)
        if pos + item_len > len(buf):
            raise ValueError(f"Truncated dialog item at {pos}")
        item_style = struct.unpack_from("<I", buf, pos + (8 if is_ex else 0))[0]
        out.extend(buf[pos : pos + item_len])
        pos += item_len

        ic_kind, ic_val, pos = _read_sz_or_ord(buf, pos)
        out.extend(_encode_sz_or_ord(ic_kind, ic_val))

        t_kind, t_val, pos = _read_sz_or_ord(buf, pos)
        if t_kind == "str" and not _is_non_text_control(ic_kind, ic_val, item_style):
            t_val = ctx.apply(t_val)
        out.extend(_encode_sz_or_ord(t_kind, t_val))

        if pos + 2 > len(buf):
            raise ValueError(f"Truncated extraCount at {pos}")
        extra_count = struct.unpack_from("<H", buf, pos)[0]
        out.extend(buf[pos : pos + 2 + extra_count])
        pos += 2 + extra_count

    if pos < len(buf):
        out.extend(buf[pos:])
    return bytes(out)


# ---------------------------------------------------------------------------
# RT_STRING (16-entry UTF-16LE string table block)
# ---------------------------------------------------------------------------
def transform_string_table(buf: bytes, ctx: TranslateContext) -> bytes:
    out = bytearray()
    pos = 0
    for _ in range(16):
        if pos + 2 > len(buf):
            break
        slen = struct.unpack_from("<H", buf, pos)[0]
        pos += 2
        if slen == 0:
            out.extend(b"\x00\x00")
        else:
            raw = buf[pos : pos + slen * 2]
            pos += slen * 2
            new_text = ctx.apply(raw.decode("utf-16le"))
            encoded = new_text.encode("utf-16le")
            out.extend(struct.pack("<H", len(encoded) // 2))
            out.extend(encoded)
    if pos < len(buf):
        out.extend(buf[pos:])
    return bytes(out)
