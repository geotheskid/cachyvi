"""NVIDIA GPU detection, capability probing, and driver interface."""

import subprocess
import re
import json
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class NvidiaGPUInfo:
    """Complete NVIDIA GPU hardware report."""
    name: str = "Unknown"
    driver_version: str = "Unknown"
    vbios_version: str = "Unknown"
    pci_bus_id: str = ""
    architecture: str = "Unknown"
    compute_capability: str = "0.0"
    cuda_cores: int = 0
    rt_cores: int = 0
    tensor_cores: int = 0
    vram_total_mb: int = 0
    vram_used_mb: int = 0
    vram_free_mb: int = 0
    gpu_clock_mhz: int = 0
    mem_clock_mhz: int = 0
    max_gpu_clock_mhz: int = 0
    max_mem_clock_mhz: int = 0
    power_draw_w: float = 0.0
    power_limit_w: float = 0.0
    temperature_c: int = 0
    fan_speed_pct: int = 0
    pcie_gen: int = 0
    pcie_width: int = 0
    resizable_bar: bool = False
    vulkan_version: str = "Unknown"
    vulkan_extensions: list[str] = field(default_factory=list)
    dlss_supported: bool = False
    rt_supported: bool = False
    nvenc_supported: bool = False
    errors: list[str] = field(default_factory=list)


def _run_smi(query_fields: str) -> Optional[str]:
    """Run nvidia-smi with CSV query and return stdout."""
    try:
        result = subprocess.run(
            ["nvidia-smi",
             f"--query-gpu={query_fields}",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


def _parse_vulkan_info() -> tuple[str, list[str]]:
    """Parse vulkaninfo for API version and device extensions."""
    version = "Unknown"
    extensions = []
    try:
        result = subprocess.run(
            ["vulkaninfo", "--summary"],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                if "apiVersion" in line:
                    match = re.search(r"(\d+\.\d+\.\d+)", line)
                    if match:
                        version = match.group(1)

        result_full = subprocess.run(
            ["vulkaninfo"],
            capture_output=True, text=True, timeout=30
        )
        if result_full.returncode == 0:
            in_device_ext = False
            for line in result_full.stdout.splitlines():
                if "Device Extensions" in line:
                    in_device_ext = True
                    continue
                if in_device_ext:
                    if line.strip() == "" or ("Extensions" in line and "Device" not in line):
                        in_device_ext = False
                        continue
                    match = re.match(r"\s*(VK_\w+)", line)
                    if match:
                        extensions.append(match.group(1))
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return version, extensions


def _detect_resizable_bar() -> bool:
    """Check if Resizable BAR (ReBAR) is active."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "-q", "-d", "MEMORY"],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            return "BAR1" in result.stdout and any(
                int(x) > 256 for x in re.findall(r"BAR1.*?Total\s*:\s*(\d+)", result.stdout)
            )
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        pass
    return False


def _classify_architecture(name: str, cc: str) -> str:
    """Map compute capability to NVIDIA architecture name."""
    major, minor = cc.split(".")[:2] if "." in cc else ("0", "0")
    cc_num = float(f"{major}.{minor}")
    if cc_num >= 10.0:
        return "Blackwell"
    elif cc_num >= 8.9:
        return "Ada Lovelace"
    elif cc_num >= 8.0:
        return "Ampere"
    elif cc_num >= 7.5:
        return "Turing"
    elif cc_num >= 7.0:
        return "Volta"
    elif cc_num >= 6.0:
        return "Pascal"
    elif cc_num >= 5.0:
        return "Maxwell"
    return "Unknown"


def detect_gpu() -> NvidiaGPUInfo:
    """Full GPU hardware probe — returns a complete NvidiaGPUInfo."""
    info = NvidiaGPUInfo()

    core_fields = (
        "name,driver_version,vbios_version,pci.bus_id,"
        "memory.total,memory.used,memory.free,"
        "clocks.current.graphics,clocks.current.memory,"
        "clocks.max.graphics,clocks.max.memory,"
        "power.draw,power.limit,"
        "temperature.gpu,fan.speed,"
        "pcie.link.gen.current,pcie.link.width.current,"
        "compute_cap"
    )

    raw = _run_smi(core_fields)
    if raw is None:
        info.errors.append("nvidia-smi not found or failed — is the NVIDIA driver installed?")
        return info

    parts = [p.strip() for p in raw.split(",")]
    if len(parts) < 18:
        info.errors.append(f"nvidia-smi returned unexpected output: {raw}")
        return info

    info.name = parts[0]
    info.driver_version = parts[1]
    info.vbios_version = parts[2]
    info.pci_bus_id = parts[3]

    def safe_int(val: str) -> int:
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return 0

    def safe_float(val: str) -> float:
        try:
            return float(val)
        except (ValueError, TypeError):
            return 0.0

    info.vram_total_mb = safe_int(parts[4])
    info.vram_used_mb = safe_int(parts[5])
    info.vram_free_mb = safe_int(parts[6])
    info.gpu_clock_mhz = safe_int(parts[7])
    info.mem_clock_mhz = safe_int(parts[8])
    info.max_gpu_clock_mhz = safe_int(parts[9])
    info.max_mem_clock_mhz = safe_int(parts[10])
    info.power_draw_w = safe_float(parts[11])
    info.power_limit_w = safe_float(parts[12])
    info.temperature_c = safe_int(parts[13])
    info.fan_speed_pct = safe_int(parts[14])
    info.pcie_gen = safe_int(parts[15])
    info.pcie_width = safe_int(parts[16])
    info.compute_capability = parts[17].strip() if len(parts) > 17 else "0.0"

    info.architecture = _classify_architecture(info.name, info.compute_capability)

    cc_num = safe_float(info.compute_capability)
    info.rt_supported = cc_num >= 7.5
    info.dlss_supported = cc_num >= 7.5
    info.nvenc_supported = cc_num >= 6.0

    info.resizable_bar = _detect_resizable_bar()

    vk_ver, vk_ext = _parse_vulkan_info()
    info.vulkan_version = vk_ver
    info.vulkan_extensions = vk_ext

    return info


def generate_hardware_report(info: NvidiaGPUInfo) -> str:
    """Human-readable hardware report for the Hardware tab."""
    lines = [
        f"=== CachyVI Hardware Report ===",
        f"",
        f"GPU: {info.name}",
        f"Architecture: {info.architecture}",
        f"Compute Capability: {info.compute_capability}",
        f"Driver: {info.driver_version}",
        f"VBIOS: {info.vbios_version}",
        f"PCI Bus: {info.pci_bus_id}",
        f"",
        f"--- Memory ---",
        f"VRAM Total: {info.vram_total_mb} MiB",
        f"VRAM Used: {info.vram_used_mb} MiB",
        f"VRAM Free: {info.vram_free_mb} MiB",
        f"Resizable BAR: {'Active' if info.resizable_bar else 'Inactive'}",
        f"",
        f"--- Clocks ---",
        f"GPU: {info.gpu_clock_mhz} / {info.max_gpu_clock_mhz} MHz",
        f"Memory: {info.mem_clock_mhz} / {info.max_mem_clock_mhz} MHz",
        f"",
        f"--- Power & Thermals ---",
        f"Power: {info.power_draw_w:.1f} / {info.power_limit_w:.1f} W",
        f"Temperature: {info.temperature_c} C",
        f"Fan: {info.fan_speed_pct}%",
        f"",
        f"--- PCIe ---",
        f"Generation: {info.pcie_gen}",
        f"Width: x{info.pcie_width}",
        f"",
        f"--- Capabilities ---",
        f"Vulkan: {info.vulkan_version}",
        f"Ray Tracing: {'Yes' if info.rt_supported else 'No'}",
        f"DLSS: {'Yes' if info.dlss_supported else 'No'}",
        f"NVENC: {'Yes' if info.nvenc_supported else 'No'}",
        f"Vulkan Extensions: {len(info.vulkan_extensions)}",
    ]
    return "\n".join(lines)
