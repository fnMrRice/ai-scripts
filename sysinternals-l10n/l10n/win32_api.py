"""Win32 ctypes bindings for PE version reading, certificate stripping, and resource I/O."""

import ctypes
from ctypes import wintypes
from typing import List, Tuple, Union

RT_MENU = 4
RT_DIALOG = 5
RT_STRING = 6

LOAD_LIBRARY_AS_DATAFILE = 0x00000002
LOAD_LIBRARY_AS_IMAGE_RESOURCE = 0x00000020

ResId = Union[int, str]
ResourceRecord = Tuple[ResId, ResId, int, bytes]

# ---------------------------------------------------------------------------
# DLL handles & signatures
# ---------------------------------------------------------------------------
k32 = ctypes.windll.kernel32
ver_dll = ctypes.windll.version
try:
    imagehlp = ctypes.windll.imagehlp
except OSError:
    imagehlp = None

k32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
k32.LoadLibraryExW.restype = wintypes.HMODULE
k32.FreeLibrary.argtypes = [wintypes.HMODULE]
k32.FreeLibrary.restype = wintypes.BOOL
k32.FindResourceExW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wintypes.WORD]
k32.FindResourceExW.restype = wintypes.HRSRC
k32.LoadResource.argtypes = [wintypes.HMODULE, wintypes.HRSRC]
k32.LoadResource.restype = wintypes.HGLOBAL
k32.LockResource.argtypes = [wintypes.HGLOBAL]
k32.LockResource.restype = ctypes.c_void_p
k32.SizeofResource.argtypes = [wintypes.HMODULE, wintypes.HRSRC]
k32.SizeofResource.restype = wintypes.DWORD

k32.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
k32.BeginUpdateResourceW.restype = wintypes.HANDLE
k32.UpdateResourceW.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.WORD,
    ctypes.c_void_p,
    wintypes.DWORD,
]
k32.UpdateResourceW.restype = wintypes.BOOL
k32.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
k32.EndUpdateResourceW.restype = wintypes.BOOL

k32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
k32.CreateFileW.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.CloseHandle.restype = wintypes.BOOL

ENUMRESNAMEPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wintypes.LPARAM)
ENUMRESLANGPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wintypes.WORD, wintypes.LPARAM)
k32.EnumResourceNamesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ENUMRESNAMEPROC, wintypes.LPARAM]
k32.EnumResourceNamesW.restype = wintypes.BOOL
k32.EnumResourceLanguagesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p, ENUMRESLANGPROC, wintypes.LPARAM]
k32.EnumResourceLanguagesW.restype = wintypes.BOOL

ver_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
ver_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
ver_dll.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
ver_dll.GetFileVersionInfoW.restype = wintypes.BOOL
ver_dll.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
ver_dll.VerQueryValueW.restype = wintypes.BOOL

if imagehlp is not None:
    imagehlp.ImageEnumerateCertificates.argtypes = [
        wintypes.HANDLE, wintypes.WORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
    ]
    imagehlp.ImageEnumerateCertificates.restype = wintypes.BOOL
    imagehlp.ImageRemoveCertificate.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    imagehlp.ImageRemoveCertificate.restype = wintypes.BOOL


class VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [
        ("dwSignature", wintypes.DWORD),
        ("dwStrucVersion", wintypes.DWORD),
        ("dwFileVersionMS", wintypes.DWORD),
        ("dwFileVersionLS", wintypes.DWORD),
        ("dwProductVersionMS", wintypes.DWORD),
        ("dwProductVersionLS", wintypes.DWORD),
        ("dwFileFlagsMask", wintypes.DWORD),
        ("dwFileFlags", wintypes.DWORD),
        ("dwFileOS", wintypes.DWORD),
        ("dwFileType", wintypes.DWORD),
        ("dwFileSubtype", wintypes.DWORD),
        ("dwFileDateMS", wintypes.DWORD),
        ("dwFileDateLS", wintypes.DWORD),
    ]


# ---------------------------------------------------------------------------
# Internal pointer conversion helpers
# ---------------------------------------------------------------------------
def _res_id_from_ptr(ptr: int) -> ResId:
    return int(ptr) if ptr < 0x10000 else ctypes.wstring_at(ptr)


def _to_res_ptr(res_id: ResId):
    if isinstance(res_id, int):
        return ctypes.c_void_p(res_id), None
    buf = ctypes.create_unicode_buffer(res_id)
    return ctypes.cast(buf, ctypes.c_void_p), buf


# ---------------------------------------------------------------------------
# Public Win32 PE operations
# ---------------------------------------------------------------------------
def get_file_version(path: str) -> str:
    """Read VS_FIXEDFILEINFO FileVersion as 'major.minor.build.revision'."""
    dummy = wintypes.DWORD(0)
    size = ver_dll.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
    if not size:
        return "unknown"
    buf = ctypes.create_string_buffer(size)
    if not ver_dll.GetFileVersionInfoW(path, 0, size, buf):
        return "unknown"
    ptr = ctypes.c_void_p()
    length = wintypes.UINT()
    if ver_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
        ffi = ctypes.cast(ptr, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
        return (
            f"{ffi.dwFileVersionMS >> 16}."
            f"{ffi.dwFileVersionMS & 0xFFFF}."
            f"{ffi.dwFileVersionLS >> 16}."
            f"{ffi.dwFileVersionLS & 0xFFFF}"
        )
    return "unknown"


def strip_authenticode_signature(path: str) -> None:
    """Remove Authenticode certificates so UpdateResourceW leaves a clean PE file."""
    if imagehlp is None:
        return
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    hfile = k32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
    if not hfile or hfile == INVALID_HANDLE_VALUE:
        return
    try:
        count = wintypes.DWORD(0)
        if imagehlp.ImageEnumerateCertificates(hfile, 255, ctypes.byref(count), None, 0):
            for idx in range(count.value - 1, -1, -1):
                imagehlp.ImageRemoveCertificate(hfile, idx)
    finally:
        k32.CloseHandle(hfile)


def read_resources(exe_path: str, rtypes: Tuple[ResId, ...] = (RT_MENU, RT_DIALOG, RT_STRING)) -> List[ResourceRecord]:
    """Enumerate and read raw bytes for all resources matching rtypes."""
    hmod = k32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE)
    if not hmod:
        raise OSError(f"LoadLibraryExW failed for {exe_path} (err={ctypes.GetLastError()})")
    items: List[ResourceRecord] = []
    try:
        for rtype in rtypes:
            rt_ptr, rt_ref = _to_res_ptr(rtype)

            def on_name(hm, rt, rn, lp):
                rname = _res_id_from_ptr(rn)

                def on_lang(hm2, rt2, rn2, lid, lp2):
                    hr = k32.FindResourceExW(hm2, rt2, rn2, lid)
                    if hr:
                        sz = k32.SizeofResource(hm2, hr)
                        ptr = k32.LockResource(k32.LoadResource(hm2, hr))
                        items.append((rtype, rname, int(lid), ctypes.string_at(ptr, sz)))
                    return True

                k32.EnumResourceLanguagesW(hm, rt, rn, ENUMRESLANGPROC(on_lang), 0)
                return True

            k32.EnumResourceNamesW(hmod, rt_ptr, ENUMRESNAMEPROC(on_name), 0)
            del rt_ref
    finally:
        k32.FreeLibrary(hmod)
    return items


def read_binres(exe_path: str) -> List[Tuple[ResId, int, bytes]]:
    """Read all custom 'BINRES' resources (embedded 64-bit EXEs / drivers) from exe_path."""
    try:
        return [(rname, lid, data) for _, rname, lid, data in read_resources(exe_path, ("BINRES",))]
    except OSError:
        return []


def write_resources(exe_path: str, updates: List[ResourceRecord]) -> None:
    """Commit a batch of (rtype, rname, lang_id, raw_bytes) updates to exe_path."""
    hupd = k32.BeginUpdateResourceW(exe_path, False)
    if not hupd:
        raise OSError(f"BeginUpdateResourceW failed for {exe_path} (err={ctypes.GetLastError()})")

    ok_commit = False
    try:
        for rtype, rname, lid, new_data in updates:
            rt_ptr, rt_ref = _to_res_ptr(rtype)
            rn_ptr, rn_ref = _to_res_ptr(rname)
            buf = ctypes.create_string_buffer(new_data, len(new_data))
            ok = k32.UpdateResourceW(hupd, rt_ptr, rn_ptr, lid, buf, len(new_data))
            del rt_ref, rn_ref
            if not ok:
                raise OSError(f"UpdateResourceW failed for {rtype}/{rname}/0x{lid:x} (err={ctypes.GetLastError()})")
        ok_commit = True
    finally:
        if not k32.EndUpdateResourceW(hupd, not ok_commit) and ok_commit:
            raise OSError(f"EndUpdateResourceW failed for {exe_path} (err={ctypes.GetLastError()})")
