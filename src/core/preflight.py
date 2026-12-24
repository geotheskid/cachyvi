"""Look at a game executable before launch and say plainly if it can't run.

Proton runs Windows programs. Everything here is read straight from the file's
PE header, so a wrong file is caught before a prefix is ever created.
"""

from __future__ import annotations

import mmap
import struct
from dataclasses import dataclass, field
from pathlib import Path

# Libraries that only exist in the Xbox console OS.
CONSOLE_DLLS = {"d3d12_x.dll", "d3d12_xs.dll", "d3d11_x.dll", "xg_x.dll", "xg_xs.dll"}
CONSOLE_MARKERS = (b"Gaming.Xbox.Scarlett", b"Gaming.Xbox.XboxOne")


@dataclass
class ExeInfo:
    ok: bool
    title: str = ""
    detail: str = ""
    kind: str = "windows"      # windows | console | invalid
    bits: int = 64
    imports: list[str] = field(default_factory=list)


def _bad(title: str, detail: str, kind: str = "invalid") -> ExeInfo:
    return ExeInfo(False, title, detail, kind)


def _read_imports(m, sections, rva: int) -> list[str]:
    def offset(addr: int) -> int | None:
        for va, vsize, raw, rsize in sections:
            if va <= addr < va + max(vsize, rsize):
                return raw + addr - va
        return None

    names: list[str] = []
    pos = offset(rva) if rva else None
    while pos is not None and pos + 20 <= len(m) and len(names) < 512:
        name_rva = struct.unpack_from("<I", m, pos + 12)[0]
        start = offset(name_rva) if name_rva else None
        if start is None:
            break
        end = m.find(b"\0", start, start + 256)
        if end < 0:
            break
        names.append(m[start:end].decode("ascii", "replace").lower())
        pos += 20
    return names


def inspect(exe: Path) -> ExeInfo:
    if not exe.is_file():
        return _bad("The game file is missing",
                    f"{exe} isn't there any more. Choose the game's .exe again.")
    try:
        with open(exe, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            if m[:2] != b"MZ":
                return _bad("That isn't a Windows program", f"{exe.name} has no Windows header.")
            pe = struct.unpack_from("<I", m, 0x3C)[0]
            if m[pe:pe + 4] != b"PE\0\0":
                return _bad("That isn't a Windows program", f"{exe.name} has no Windows header.")

            count, opt_size = struct.unpack_from("<H", m, pe + 6)[0], struct.unpack_from("<H", m, pe + 20)[0]
            opt = pe + 24
            is64 = struct.unpack_from("<H", m, opt)[0] == 0x20B
            import_rva = struct.unpack_from("<I", m, opt + (112 if is64 else 96) + 8)[0]
            sections = []
            for i in range(count):
                vsize, va, rsize, raw = struct.unpack_from("<4I", m, opt + opt_size + i * 40 + 8)
                sections.append((va, vsize, raw, rsize))
            imports = _read_imports(m, sections, import_rva)
            console = bool(CONSOLE_DLLS & set(imports)) or any(m.find(x) >= 0 for x in CONSOLE_MARKERS)
    except (OSError, ValueError, struct.error, IndexError) as e:
        return _bad("The game file can't be read", f"{exe.name}: {e}")

    if console:
        info = _bad("This is an Xbox build, not a PC game",
                    "It was compiled for the Xbox console system. Proton only runs Windows PC games, "
                    "so no setting or Proton version will start it. "
                    "If you own the game on console, stream it with Remote Play instead.", "console")
        return info
    return ExeInfo(True, bits=64 if is64 else 32, imports=imports)
