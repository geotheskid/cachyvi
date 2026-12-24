"""Every test runs against a throwaway home folder, never the real one."""

import os
import struct
import sys
import tempfile
from pathlib import Path

_home = Path(tempfile.mkdtemp(prefix="cachyvi-test-"))
os.environ.update(HOME=str(_home), XDG_CONFIG_HOME=str(_home / "c"), XDG_DATA_HOME=str(_home / "d"),
                  XDG_CACHE_HOME=str(_home / "k"), QT_QPA_PLATFORM="offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from src.utils.config import Config  # noqa: E402


def make_exe(path: Path, imports=("kernel32.dll",), extra: bytes = b"") -> Path:
    """A minimal but valid x86-64 PE file with an import table."""
    table, names = b"", b""
    base = 0x1000 + 20 * (len(imports) + 1)
    for dll in imports:
        table += struct.pack("<5I", 0, 0, 0, base + len(names), 0)
        names += dll.encode() + b"\0"
    data = table + b"\0" * 20 + names + extra
    opt = struct.pack("<H", 0x20B) + b"\0" * 110 + struct.pack("<4I", 0, 0, 0x1000, len(table)) + b"\0" * 112
    head = b"MZ" + b"\0" * 58 + struct.pack("<I", 64)
    coff = b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, len(opt), 0x22)
    section = b".idata\0\0" + struct.pack("<4I", len(data), 0x1000, len(data), 0x400) + b"\0" * 16
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((head + coff + opt + section).ljust(0x400, b"\0") + data)
    return path


@pytest.fixture
def config(tmp_path):
    cfg = Config(tmp_path / "config.json")
    cfg.set_executable(make_exe(tmp_path / f"Game_{tmp_path.name}" / "game.exe"), name=f"Game {tmp_path.name}")
    return cfg


@pytest.fixture
def proton(tmp_path, monkeypatch):
    """Installs a fake Proton whose behaviour is the given shell script."""
    def install(body: str) -> Path:
        folder = tmp_path / "tools" / "Proton-CachyOS Latest"
        folder.mkdir(parents=True)
        script = folder / "proton"
        script.write_text("#!/bin/sh\n" + body)
        script.chmod(0o755)
        monkeypatch.setenv("STEAM_EXTRA_COMPAT_TOOLS_PATHS", str(tmp_path / "tools"))
        monkeypatch.setattr("src.core.engine.umu_path", lambda: None)
        return folder
    return install
