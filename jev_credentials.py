"""Per-user provider credentials for Orbit, stored in Windows Credential Manager."""

import ctypes as c
from ctypes import wintypes as w

TARGET = "Orbit.Desktop/TypeSafeJev"
GENERIC = 1
LOCAL_MACHINE = 2  # Persistent for the signed-in user on this computer only.
api = c.WinDLL("advapi32", use_last_error=True)


class Credential(c.Structure):
    _fields_ = [
        ("Flags", w.DWORD),
        ("Type", w.DWORD),
        ("TargetName", w.LPWSTR),
        ("Comment", w.LPWSTR),
        ("LastWritten", w.FILETIME),
        ("CredentialBlobSize", w.DWORD),
        ("CredentialBlob", c.POINTER(w.BYTE)),
        ("Persist", w.DWORD),
        ("AttributeCount", w.DWORD),
        ("Attributes", c.c_void_p),
        ("TargetAlias", w.LPWSTR),
        ("UserName", w.LPWSTR),
    ]


def load(target=None):
    entry = c.POINTER(Credential)()
    if not api.CredReadW(target or TARGET, GENERIC, 0, c.byref(entry)):
        if c.get_last_error() == 1168:
            return ""
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(entry.contents.CredentialBlob, entry.contents.CredentialBlobSize).decode(
            "utf-16-le"
        )
    finally:
        api.CredFree(entry)


def save(key, target=None):
    blob = key.encode("utf-16-le")
    buf = (w.BYTE * len(blob)).from_buffer_copy(blob)
    entry = Credential(
        Type=GENERIC,
        TargetName=target or TARGET,
        UserName="Orbit",
        CredentialBlobSize=len(blob),
        CredentialBlob=buf,
        Persist=LOCAL_MACHINE,
    )
    if not api.CredWriteW(c.byref(entry), 0):
        raise c.WinError(c.get_last_error())


def forget(target=None):
    if not api.CredDeleteW(target or TARGET, GENERIC, 0) and c.get_last_error() != 1168:
        raise c.WinError(c.get_last_error())
