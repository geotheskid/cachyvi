"""GPU details and live readings from nvidia-smi, plus system readiness checks."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil

STATIC = ("name", "driver_version", "memory.total", "power.limit", "clocks.max.graphics",
          "pcie.link.gen.max", "pcie.link.width.max", "compute_cap")
LIVE = ("utilization.gpu", "memory.used", "temperature.gpu", "power.draw", "clocks.current.graphics", "fan.speed")


@dataclass
class GPU:
    name: str
    driver: str
    vram_mb: int
    power_limit: int
    max_clock: int
    pcie: str
    architecture: str
    rtx: bool
    rebar: bool | None = None
    vulkan: str = ""


@dataclass
class Reading:
    load: int
    vram_mb: int
    temperature: int
    power: int
    clock: int
    fan: int


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""
    required: bool = True


def _run(cmd: list[str], timeout: int = 8) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _query(fields: tuple[str, ...]) -> list[str] | None:
    out = _run(["nvidia-smi", f"--query-gpu={','.join(fields)}", "--format=csv,noheader,nounits"])
    parts = [p.strip() for p in out.splitlines()[0].split(",")] if out.strip() else []
    return parts if len(parts) == len(fields) else None


def _int(value: str) -> int:
    try:
        return round(float(value))
    except ValueError:              # "[N/A]" on cards without that sensor
        return 0


def architecture(cc: str) -> str:
    try:
        n = float(cc)
    except ValueError:
        return "Unknown"
    for floor, name in ((10.0, "Blackwell"), (8.9, "Ada Lovelace"), (8.0, "Ampere"), (7.5, "Turing"),
                        (7.0, "Volta"), (6.0, "Pascal"), (5.0, "Maxwell")):
        if n >= floor:
            return name
    return "Unknown"


def _rebar(vram_mb: int) -> bool | None:
    """Resizable BAR is on when the CPU can see (nearly) all of the VRAM."""
    m = re.search(r"BAR1 Memory Usage\s*\n\s*Total\s*:\s*(\d+)", _run(["nvidia-smi", "-q", "-d", "MEMORY"]))
    return int(m.group(1)) >= vram_mb * 0.9 if m and vram_mb else None


def detect() -> GPU | None:
    row = _query(STATIC)
    if row is None:
        return None
    vram = _int(row[2])
    arch = architecture(row[7])
    vk = re.search(r"apiVersion\s*=\s*(?:\S+\s*\()?(\d+\.\d+\.\d+)", _run(["vulkaninfo", "--summary"], 15))
    return GPU(name=row[0].replace("NVIDIA ", ""), driver=row[1], vram_mb=vram, power_limit=_int(row[3]),
               max_clock=_int(row[4]), pcie=f"Gen {row[5]} x{row[6]}", architecture=arch,
               rtx=arch in ("Turing", "Ampere", "Ada Lovelace", "Blackwell") and "GTX" not in row[0],
               rebar=_rebar(vram), vulkan=vk.group(1) if vk else "")


def read() -> Reading | None:
    row = _query(LIVE)
    return Reading(*map(_int, row)) if row else None


def system_info() -> list[tuple[str, str]]:
    cpu = platform.processor() or "Unknown"
    try:
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text()).group(1)
    except (OSError, AttributeError):
        pass
    distro = "Linux"
    try:
        distro = platform.freedesktop_os_release().get("PRETTY_NAME", distro)
    except OSError:
        pass
    return [("Processor", cpu), ("Threads", str(psutil.cpu_count())),
            ("Memory", f"{psutil.virtual_memory().total / 1024 ** 3:.0f} GB"),
            ("System", distro), ("Kernel", platform.release())]


def checks(gpu: GPU | None) -> list[Check]:
    from ..core.runners import find_runners, umu_path

    runners = find_runners()
    tool = lambda name, cmd, why, pkg: Check(  # noqa: E731
        name, bool(shutil.which(cmd)), why, f"sudo pacman -S {pkg}", required=False)
    return [
        Check("NVIDIA driver", gpu is not None, f"Version {gpu.driver}" if gpu else "Not responding",
              "sudo pacman -S nvidia-utils lib32-nvidia-utils"),
        Check("Vulkan", bool(gpu and gpu.vulkan), f"Version {gpu.vulkan}" if gpu and gpu.vulkan else "Not detected",
              "sudo pacman -S vulkan-tools lib32-nvidia-utils"),
        Check("Proton", bool(runners), runners[0].name if runners else "Not installed",
              "sudo pacman -S proton-cachyos"),
        Check("umu-launcher", umu_path() is not None, "Runs Proton the same way Steam does",
              "sudo pacman -S umu-launcher", required=False),
        tool("MangoHud", "mangohud", "Needed for the overlay, frame limit and fps history", "mangohud lib32-mangohud"),
        tool("GameMode", "gamemoderun", "Puts the CPU in performance mode while you play", "gamemode lib32-gamemode"),
    ]
