"""CachyVI game launch engine — full launch stack for GTA VI on NVIDIA/Linux.

Incorporates launch patterns from VIctory t1r, Protonida, SixLauncher, VODKA,
and the linux-native/nativ64 project. Targets NVIDIA GPUs with proper D3D12
translation (VKD3D-Proton), DXVK, dxvk-nvapi for DLSS/Streamline, and
GE-Proton as the preferred runner.
"""

import os
import subprocess
import shutil
import re
import signal
import json
import logging
import time
import threading
import select
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional, Callable

from ..utils.config import (
    Config, APP_VERSION, DATA_DIR, LOGS_DIR, SHADER_CACHE_DIR, TEXTURE_CACHE_DIR
)
from ..hardware.nvidia import detect_gpu, NvidiaGPUInfo

logger = logging.getLogger("cachyvi.launcher")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GAME_EXECUTABLES = [
    "game_scarlett_master.exe",
    "gta6.exe", "GTA6.exe", "GTAVI.exe", "PlayGTAVI.exe",
]

GAME_MARKER_FILES = ["update.rpf", "common.rpf", "x64a.rpf"]

# DLL overrides critical for D3D12 → Vulkan translation.
# d3d12/d3d12core/d3d11/dxgi/d3dcompiler_47 = native (use Proton/DXVK/VKD3D libs)
# mscoree/mshtml = disabled (not needed, avoids Wine-Mono popups)
WINE_DLL_OVERRIDES = (
    "d3d12,d3d12core,d3d11,dxgi,d3dcompiler_47=n;"
    "mscoree,mshtml="
)

REQUIRED_BINARIES = {
    "vulkaninfo": "vulkan-tools",
    "wine": "wine or proton-ge (see https://github.com/GloriousEggroll/proton-ge-custom)",
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class LaunchResult:
    """Result of a game launch attempt."""
    success: bool
    pid: Optional[int] = None
    error: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    start_time: Optional[datetime] = None
    env_vars: dict = field(default_factory=dict)
    log_file: Optional[str] = None


@dataclass
class GameSession:
    """Active game session tracker."""
    pid: int
    start_time: datetime
    process: Optional[subprocess.Popen] = None
    fps_samples: list = field(default_factory=list)
    frame_times: list = field(default_factory=list)

    @property
    def elapsed_seconds(self) -> float:
        return (datetime.now() - self.start_time).total_seconds()

    def is_running(self) -> bool:
        if self.process:
            return self.process.poll() is None
        try:
            os.kill(self.pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False


@dataclass
class RunnerInfo:
    """Describes the Wine/Proton runner that was selected."""
    path: str
    runner_type: str          # "proton" | "wine"
    variant: str = "unknown"  # "ge-proton", "proton-experimental", "wine", etc.
    version: str = ""


# ---------------------------------------------------------------------------
# Game path detection & validation
# ---------------------------------------------------------------------------

def find_game_path(hint: str = "") -> Optional[Path]:
    """Auto-detect GTA VI installation path."""
    search_paths: list[Path] = []

    if hint and Path(hint).exists():
        search_paths.append(Path(hint))

    home = Path.home()
    common_locations = [
        home / "Games" / "GTA VI",
        home / "Games" / "GTAVI",
        home / "Games" / "Grand Theft Auto VI",
        home / ".local" / "share" / "Steam" / "steamapps" / "common" / "Grand Theft Auto VI",
        home / ".steam" / "steam" / "steamapps" / "common" / "Grand Theft Auto VI",
        Path("/mnt/games/GTA VI"),
        Path("/mnt/games/GTAVI"),
        Path("/opt/games/GTA VI"),
    ]

    # Also scan ~/Downloads for extracted game folders
    downloads = home / "Downloads"
    if downloads.exists():
        try:
            for child in downloads.iterdir():
                if child.is_dir() and ("gta" in child.name.lower() or "grand theft" in child.name.lower()):
                    search_paths.append(child)
        except PermissionError:
            pass

    # Search extra Steam library folders from libraryfolders.vdf
    for steam_root in [home / ".steam" / "steam", home / ".local" / "share" / "Steam"]:
        vdf = steam_root / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            try:
                text = vdf.read_text()
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    lib = Path(m.group(1)) / "steamapps" / "common" / "Grand Theft Auto VI"
                    common_locations.append(lib)
            except OSError:
                pass

    # Scan /mnt for game drives
    mnt = Path("/mnt")
    if mnt.exists():
        try:
            for drive in mnt.iterdir():
                if drive.is_dir():
                    search_paths.append(drive / "Games" / "GTA VI")
                    search_paths.append(drive / "Games" / "GTAVI")
                    search_paths.append(drive / "SteamLibrary" / "steamapps" / "common" / "Grand Theft Auto VI")
        except PermissionError:
            pass

    search_paths.extend(common_locations)

    for path in search_paths:
        if path.exists() and path.is_dir():
            for marker in GAME_MARKER_FILES:
                if (path / marker).exists():
                    return path
            for exe in GAME_EXECUTABLES:
                if (path / exe).exists():
                    return path
    return None


def validate_game_path(path: Path) -> tuple[bool, str]:
    """Validate that a path contains a legal GTA VI installation."""
    if not path.exists():
        return False, f"Path does not exist: {path}"
    if not path.is_dir():
        return False, f"Path is not a directory: {path}"

    found_exe = any((path / e).exists() for e in GAME_EXECUTABLES)
    found_data = any((path / m).exists() for m in GAME_MARKER_FILES)

    if not found_exe and not found_data:
        return False, "No GTA VI game files found in this directory"
    if not found_exe:
        return False, "Game data files found but no executable — verify your installation"
    return True, "Valid GTA VI installation detected"


# ---------------------------------------------------------------------------
# Runner discovery (GE-Proton preferred, then Proton, then Wine)
# ---------------------------------------------------------------------------

def _find_runner() -> Optional[RunnerInfo]:
    """Locate GE-Proton, Proton Experimental, or system Wine.

    Priority:
        1. GE-Proton (highest version) — has NVIDIA patches, media foundation,
           dxvk-nvapi, VKD3D-Proton, and extra game fixes baked in.
        2. Proton-CachyOS — built for CachyOS, includes critical patches.
        3. Proton TKG — community Proton with extra features.
        4. Proton Experimental — Valve's official builds.
        5. Any other Proton in Steam compatibility tools.
        6. System wine / wine64 / wine-staging.
    """
    home = Path.home()

    # Gather all Proton search directories.
    proton_roots: list[Path] = []
    for base in [
        home / ".steam" / "root" / "compatibilitytools.d",
        home / ".steam" / "steam" / "compatibilitytools.d",
        home / ".local" / "share" / "Steam" / "compatibilitytools.d",
        Path("/usr/share/steam/compatibilitytools.d"),
    ]:
        if base.exists():
            proton_roots.append(base)

    # Flatpak Steam
    flatpak_steam = home / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam" / "compatibilitytools.d"
    if flatpak_steam.exists():
        proton_roots.append(flatpak_steam)

    # STEAM_EXTRA_COMPAT_TOOLS_PATHS (colon-separated)
    extra = os.environ.get("STEAM_EXTRA_COMPAT_TOOLS_PATHS", "")
    for p in extra.split(":"):
        p = p.strip()
        if p and Path(p).exists():
            proton_roots.append(Path(p))

    # Also check inside Steam library folders from libraryfolders.vdf
    for steam_root in [home / ".steam" / "steam", home / ".local" / "share" / "Steam"]:
        vdf = steam_root / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            try:
                text = vdf.read_text()
                for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                    lib = Path(m.group(1)) / "steamapps" / "common"
                    if lib.exists():
                        exp = lib / "Proton - Experimental"
                        if (exp / "proton").exists():
                            proton_roots.append(lib)
                        for child in lib.iterdir():
                            if child.name.startswith("Proton") and (child / "proton").exists():
                                proton_roots.append(lib)
                                break
            except OSError:
                pass

    # Score and sort candidates.
    ge_candidates: list[tuple[str, Path]] = []
    other_proton: list[tuple[str, Path]] = []

    seen: set[str] = set()
    for root in proton_roots:
        try:
            entries = sorted(root.iterdir(), reverse=True) if root.is_dir() else []
        except PermissionError:
            continue
        for candidate in entries:
            proton_exe = candidate / "proton"
            if not proton_exe.exists():
                continue
            rp = str(proton_exe.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            name_lower = candidate.name.lower()
            if "ge-proton" in name_lower or "glorious" in name_lower:
                ge_candidates.append((candidate.name, proton_exe))
            else:
                other_proton.append((candidate.name, proton_exe))

    # Pick best GE-Proton, fall back to any Proton.
    if ge_candidates:
        ge_candidates.sort(key=lambda x: x[0], reverse=True)
        name, exe = ge_candidates[0]
        return RunnerInfo(path=str(exe), runner_type="proton", variant="ge-proton", version=name)

    if other_proton:
        cachyos = [c for c in other_proton if "cachyos" in c[0].lower()]
        tkg = [c for c in other_proton if "tkg" in c[0].lower()]
        exp = [c for c in other_proton if "experimental" in c[0].lower()]
        if cachyos:
            pick = cachyos[0]
        elif tkg:
            pick = tkg[0]
        elif exp:
            pick = exp[0]
        else:
            pick = other_proton[0]
        name, exe = pick
        return RunnerInfo(path=str(exe), runner_type="proton", variant="proton", version=name)

    # Fallback: system Wine.
    for wine_name in ["wine", "wine64", "wine-staging"]:
        try:
            result = subprocess.run(
                ["which", wine_name],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                wine_path = result.stdout.strip()
                ver = ""
                try:
                    vr = subprocess.run(
                        [wine_path, "--version"],
                        capture_output=True, text=True, timeout=5,
                    )
                    ver = vr.stdout.strip() if vr.returncode == 0 else ""
                except Exception:
                    pass
                return RunnerInfo(path=wine_path, runner_type="wine", variant=wine_name, version=ver)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue

    return None


# ---------------------------------------------------------------------------
# Prefix setup — copy DXVK / VKD3D-Proton / dxvk-nvapi DLLs into prefix
# ---------------------------------------------------------------------------

def _setup_prefix(runner: RunnerInfo, prefix_path: Path) -> list[str]:
    """Initialize Wine/Proton prefix and copy required graphics DLLs.

    Returns a list of warning strings (empty on success).
    """
    warnings: list[str] = []
    prefix_path.mkdir(parents=True, exist_ok=True)

    if runner.runner_type != "proton":
        return warnings

    proton_dir = Path(runner.path).parent
    sys32_src = None

    for subdir in ["dist", "files"]:
        candidate = proton_dir / subdir / "lib64" / "wine" / "x86_64-windows"
        if candidate.exists():
            sys32_src = candidate
            break
        candidate2 = proton_dir / subdir / "lib" / "wine" / "x86_64-windows"
        if candidate2.exists():
            sys32_src = candidate2
            break

    if sys32_src is None:
        warnings.append("Could not locate Proton DLL directory — DLL overrides may not work correctly")
        return warnings

    pfx_sys32 = prefix_path / "pfx" / "drive_c" / "windows" / "system32"
    pfx_sys32.mkdir(parents=True, exist_ok=True)

    # NOTE: Do NOT create upscaler_files here — Proton-CachyOS protonfixes
    # expects it as a FILE it can read version info from. Creating it as a
    # directory causes [Errno 21] Is a directory and kills FSR4 setup.
    # Let protonfixes create and manage upscaler_files on its own.

    critical_dlls = [
        "dxgi.dll",
        "d3d12.dll",
        "d3d12core.dll",
        "d3d11.dll",
        "d3dcompiler_47.dll",
        "nvapi64.dll",
        "nvapi.dll",
    ]

    for dll in critical_dlls:
        src = sys32_src / dll
        if src.exists():
            dst = pfx_sys32 / dll
            try:
                shutil.copy2(src, dst)
            except OSError as e:
                warnings.append(f"Failed to copy {dll}: {e}")

    return warnings


# ---------------------------------------------------------------------------
# Environment builder
# ---------------------------------------------------------------------------

def _build_nvidia_env(config: Config, gpu: NvidiaGPUInfo, runner: RunnerInfo) -> dict[str, str]:
    """Build a comprehensive environment for GTA VI on NVIDIA."""
    env = dict(os.environ)

    # ---- Core Wine DLL Overrides ----
    env["WINEDLLOVERRIDES"] = WINE_DLL_OVERRIDES

    # ---- Vulkan ICD ----
    env["VK_ICD_FILENAMES"] = "/usr/share/vulkan/icd.d/nvidia_icd.json"
    env["VK_LAYER_PATH"] = "/usr/share/vulkan/explicit_layer.d"

    # ---- NVIDIA Shader Disk Cache ----
    env["__GL_SHADER_DISK_CACHE"] = "1"
    env["__GL_SHADER_DISK_CACHE_PATH"] = str(SHADER_CACHE_DIR)
    env["__GL_SHADER_DISK_CACHE_SIZE"] = str(
        config.get("performance.shader_cache_limit_gb", 4) * 1024 * 1024 * 1024
    )
    env["__GL_SHADER_DISK_CACHE_SKIP_CLEANUP"] = "1"

    # ---- NVIDIA Threaded Optimizations ----
    env["__GL_THREADED_OPTIMIZATIONS"] = "1"
    env["__GL_YIELD"] = "NOTHING"
    env["__GL_MaxFramesAllowed"] = "1"

    # ---- VKD3D-Proton (D3D12 → Vulkan) ----
    vkd3d_flags = ["dxr11"]
    if gpu.resizable_bar and config.get("performance.resizable_bar", True):
        vkd3d_flags.append("force_host_cached")
    env["VKD3D_CONFIG"] = ",".join(vkd3d_flags)
    env["VKD3D_SHADER_CACHE_PATH"] = str(SHADER_CACHE_DIR)

    # ---- DXVK ----
    env["DXVK_ASYNC"] = "1"
    env["DXVK_STATE_CACHE"] = "1"
    env["DXVK_STATE_CACHE_PATH"] = str(SHADER_CACHE_DIR)
    env["DXVK_LOG_LEVEL"] = "warn"

    # ---- DLSS / NVAPI / NGX ----
    env["PROTON_ENABLE_NVAPI"] = "1"
    env["DXVK_ENABLE_NVAPI"] = "1"
    env["PROTON_HIDE_NVIDIA_GPU"] = "0"
    env["PROTON_ENABLE_NGX_UPDATER"] = "1"

    if gpu.dlss_supported and config.get("dlss.enabled", True):
        cc = float(gpu.compute_capability) if gpu.compute_capability != "Unknown" else 0
        if config.get("dlss.frame_generation", False) and cc >= 8.9:
            env["PROTON_ENABLE_NVAPI"] = "1"

    # ---- HDR ----
    if config.get("vulkan.hdr", False):
        env["DXVK_HDR"] = "1"
        env["ENABLE_HDR_WSI"] = "1"

    # ---- V-Sync / FPS ----
    if not config.get("vulkan.vsync", True):
        env["vblank_mode"] = "0"
        env["__GL_SYNC_TO_VBLANK"] = "0"

    max_fps = config.get("vulkan.max_fps", 0)
    if max_fps > 0:
        env["MANGOHUD_CONFIG"] = f"fps_limit={max_fps}"

    # ---- Wine / Proton flags ----
    env["WINE_FULLSCREEN_FSR"] = "0"
    env["STAGING_SHARED_MEMORY"] = "1"
    env["WINE_LARGE_ADDRESS_AWARE"] = "1"

    # ---- Proton-specific ----
    if runner.runner_type == "proton":
        env["PROTON_USE_WINED3D"] = "0"
        env["PROTON_NO_D3D11"] = "0"
        env["PROTON_NO_D3D12"] = "0"
        env["PROTON_FORCE_LARGE_ADDRESS_AWARE"] = "1"
        env["PROTON_NO_ESYNC"] = "0"
        env["PROTON_NO_FSYNC"] = "0"

    # ---- Ray Tracing ----
    if gpu.rt_supported and config.get("ray_tracing.enabled", True):
        # Ensure dxr11 is in VKD3D_CONFIG (may already be there)
        current = env.get("VKD3D_CONFIG", "")
        if "dxr11" not in current:
            env["VKD3D_CONFIG"] = current + ",dxr11" if current else "dxr11"

    # ---- Wine debug output — ALWAYS capture for diagnostics ----
    # This is critical: without WINEDEBUG, Wine prints nothing on failure.
    # PROTON_LOG=1 tells Proton to write its own log alongside ours.
    env["PROTON_LOG"] = "1"
    env["WINEDEBUG"] = "+timestamp,warn+all"

    # ---- CachyVI metadata ----
    env["CACHYVI_GPU"] = gpu.name
    env["CACHYVI_ARCH"] = gpu.architecture
    env["CACHYVI_VRAM"] = str(gpu.vram_total_mb)
    env["CACHYVI_VERSION"] = APP_VERSION
    env["CACHYVI_RUNNER"] = f"{runner.variant} ({runner.version})"

    return env


# ---------------------------------------------------------------------------
# Dependency validation
# ---------------------------------------------------------------------------

def check_dependencies() -> list[str]:
    """Check that required system dependencies are present."""
    errors: list[str] = []

    try:
        subprocess.run(["nvidia-smi"], capture_output=True, timeout=5)
    except FileNotFoundError:
        errors.append(
            "nvidia-smi not found — the NVIDIA proprietary driver is required. "
            "Install it via your package manager (e.g. 'sudo pacman -S nvidia')."
        )
    except subprocess.TimeoutExpired:
        errors.append("nvidia-smi timed out — GPU driver may be in a bad state.")

    try:
        subprocess.run(["vulkaninfo", "--summary"], capture_output=True, timeout=10)
    except FileNotFoundError:
        errors.append(
            "vulkaninfo not found — install vulkan-tools "
            "(e.g. 'sudo pacman -S vulkan-tools')."
        )
    except subprocess.TimeoutExpired:
        pass

    runner = _find_runner()
    if runner is None:
        errors.append(
            "No Wine or Proton installation found.\n"
            "Recommended: install GE-Proton from "
            "https://github.com/GloriousEggroll/proton-ge-custom/releases\n"
            "Extract it to ~/.steam/root/compatibilitytools.d/ and restart Steam."
        )

    for lib_path in [
        Path("/usr/lib32/libvulkan.so.1"),
        Path("/usr/lib/i386-linux-gnu/libvulkan.so.1"),
    ]:
        if lib_path.exists():
            break

    return errors


# ---------------------------------------------------------------------------
# Stderr reader thread — captures Wine/Proton output in real time
# ---------------------------------------------------------------------------

def _stderr_reader(pipe, log_file_handle, collected_lines: list):
    """Background thread that reads stderr line by line and writes to both
    the log file and an in-memory buffer for the error dialog."""
    try:
        for raw_line in iter(pipe.readline, b''):
            try:
                line = raw_line.decode("utf-8", errors="replace")
            except Exception:
                line = repr(raw_line)
            collected_lines.append(line)
            try:
                log_file_handle.write(line)
                log_file_handle.flush()
            except Exception:
                pass
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main launch function
# ---------------------------------------------------------------------------

def launch_game(config: Config, on_status: Optional[Callable[[str], None]] = None) -> LaunchResult:
    """Launch GTA VI with the full NVIDIA-optimized stack.

    Steps:
        1. Validate game path and find the executable.
        2. Detect NVIDIA GPU and probe capabilities.
        3. Find GE-Proton / Proton / Wine.
        4. Set up Wine prefix with critical DLLs.
        5. Build the full environment variable set.
        6. Launch the game via Proton or Wine.
        7. Health-check with full stderr capture.
    """
    warnings: list[str] = []

    def status(msg: str):
        logger.info(msg)
        if on_status:
            on_status(msg)

    # --- Step 1: Game path ---
    game_path_str = config.get("game_path", "")
    if not game_path_str:
        return LaunchResult(
            success=False,
            error=(
                "Game path not set. Go to Settings and set the path to your "
                "GTA VI installation folder (the one containing game_scarlett_master.exe)."
            ),
        )

    game_path = Path(game_path_str)
    if not game_path.exists():
        return LaunchResult(
            success=False,
            error=f"Game path does not exist: {game_path}\nCheck Settings and update the path.",
        )

    valid, msg = validate_game_path(game_path)
    if not valid:
        return LaunchResult(success=False, error=msg)

    status("Validated game installation")

    # --- Step 2: Find game executable ---
    game_exe = None
    configured_exe = config.get("game_executable", "")
    if configured_exe and (game_path / configured_exe).exists():
        game_exe = game_path / configured_exe

    if game_exe is None:
        for exe_name in GAME_EXECUTABLES:
            candidate = game_path / exe_name
            if candidate.exists():
                game_exe = candidate
                break

    if game_exe is None:
        exe_list = ", ".join(GAME_EXECUTABLES)
        return LaunchResult(
            success=False,
            error=(
                f"No game executable found in {game_path}\n"
                f"Expected one of: {exe_list}\n"
                "Make sure this is the correct game directory."
            ),
        )

    status(f"Found executable: {game_exe.name}")

    # --- Step 3: GPU detection ---
    status("Detecting NVIDIA GPU...")
    gpu = detect_gpu()
    if gpu.errors:
        error_text = "\n".join(gpu.errors)
        return LaunchResult(
            success=False,
            error=f"GPU detection failed:\n{error_text}\nIs the NVIDIA driver installed?",
        )

    status(f"GPU: {gpu.name} | {gpu.architecture} | {gpu.vram_total_mb} MiB VRAM | Driver {gpu.driver_version}")

    if not gpu.rt_supported:
        warnings.append(
            f"Your {gpu.name} ({gpu.architecture}) does not support hardware ray tracing. "
            "RT effects will be disabled."
        )
    if not gpu.dlss_supported:
        warnings.append(
            f"Your {gpu.name} ({gpu.architecture}) does not support DLSS. "
            "DLSS will be disabled; consider using FSR instead."
        )

    # --- Step 4: Find runner ---
    status("Locating Wine/Proton...")
    runner = _find_runner()
    if runner is None:
        return LaunchResult(
            success=False,
            error=(
                "No Wine or Proton installation found.\n\n"
                "CachyVI requires GE-Proton (recommended) or Wine.\n\n"
                "Install GE-Proton:\n"
                "  1. Download from https://github.com/GloriousEggroll/proton-ge-custom/releases\n"
                "  2. Extract to ~/.steam/root/compatibilitytools.d/\n"
                "  3. Restart Steam\n\n"
                "Or install Wine:\n"
                "  sudo pacman -S wine  (Arch/CachyOS)\n"
                "  sudo apt install wine64  (Ubuntu/Debian)"
            ),
        )

    status(f"Runner: {runner.variant} ({runner.version}) @ {runner.path}")

    # --- Step 5: Set up prefix ---
    if runner.runner_type == "proton":
        prefix_path = DATA_DIR / "proton_prefix"
        status("Setting up Proton prefix and copying graphics DLLs...")
    else:
        prefix_path = DATA_DIR / "wine_prefix"
        status("Setting up Wine prefix...")

    prefix_warnings = _setup_prefix(runner, prefix_path)
    warnings.extend(prefix_warnings)

    # --- Step 6: Build environment ---
    status("Building NVIDIA-optimized environment...")
    env = _build_nvidia_env(config, gpu, runner)

    # Set prefix paths in environment.
    if runner.runner_type == "proton":
        env["STEAM_COMPAT_DATA_PATH"] = str(prefix_path)
        steam_paths = [
            Path.home() / ".steam" / "steam",
            Path.home() / ".steam" / "root",
            Path.home() / ".local" / "share" / "Steam",
            Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam",
        ]
        steam_root = next((p for p in steam_paths if p.exists()), steam_paths[0])
        env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_root)
        env["SteamGameId"] = "0"
        env["SteamAppId"] = "0"
        pfx_dir = prefix_path / "pfx"
        pfx_dir.mkdir(parents=True, exist_ok=True)
    else:
        env["WINEPREFIX"] = str(prefix_path)

    # --- Step 7: Build launch command ---
    if runner.runner_type == "proton":
        cmd = [runner.path, "waitforexitandrun", str(game_exe)]
    else:
        cmd = [runner.path, str(game_exe)]

    extra_args = config.get("launch_args", [])
    if isinstance(extra_args, list) and extra_args:
        cmd.extend(extra_args)

    # --- Step 8: Launch with FULL stderr capture ---
    log_file = LOGS_DIR / f"cachyvi_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    logger.info("Launch command: %s", " ".join(cmd))
    logger.info("Working directory: %s", game_path)
    logger.info("Runner: %s (%s)", runner.variant, runner.version)
    logger.info("Prefix: %s", prefix_path)

    env_summary = {
        "WINEDLLOVERRIDES": env.get("WINEDLLOVERRIDES", ""),
        "VK_ICD_FILENAMES": env.get("VK_ICD_FILENAMES", ""),
        "__GL_SHADER_DISK_CACHE_SIZE": env.get("__GL_SHADER_DISK_CACHE_SIZE", ""),
        "VKD3D_CONFIG": env.get("VKD3D_CONFIG", ""),
        "DXVK_ASYNC": env.get("DXVK_ASYNC", ""),
        "PROTON_ENABLE_NVAPI": env.get("PROTON_ENABLE_NVAPI", ""),
        "STEAM_COMPAT_DATA_PATH": env.get("STEAM_COMPAT_DATA_PATH", ""),
        "PROTON_LOG": env.get("PROTON_LOG", ""),
        "WINEDEBUG": env.get("WINEDEBUG", ""),
    }

    status("Launching GTA VI...")
    try:
        lf = open(log_file, "w")
        lf.write(f"=== CachyVI Launch Log ===\n")
        lf.write(f"Time: {datetime.now().isoformat()}\n")
        lf.write(f"GPU: {gpu.name} ({gpu.architecture})\n")
        lf.write(f"Driver: {gpu.driver_version}\n")
        lf.write(f"Runner: {runner.variant} ({runner.version})\n")
        lf.write(f"Command: {' '.join(cmd)}\n")
        lf.write(f"Prefix: {prefix_path}\n")
        lf.write(f"Key env vars:\n")
        for k, v in env_summary.items():
            lf.write(f"  {k}={v}\n")
        lf.write(f"{'=' * 40}\n\n")
        lf.flush()

        # Launch with SEPARATE stderr pipe so we can capture Wine's output
        # independently of stdout. Previous versions used stderr=STDOUT which
        # meant Wine's error output was interleaved with protonfixes and we
        # couldn't see what Wine actually complained about on exit code 53.
        process = subprocess.Popen(
            cmd,
            cwd=str(game_path),
            env=env,
            stdout=lf,
            stderr=subprocess.PIPE,
            preexec_fn=os.setsid,
        )

        # Start a background thread to read stderr in real time.
        # This prevents the pipe buffer from filling up and blocking Wine.
        stderr_lines: list[str] = []
        stderr_thread = threading.Thread(
            target=_stderr_reader,
            args=(process.stderr, lf, stderr_lines),
            daemon=True,
        )
        stderr_thread.start()

        # --- Health check ---
        pfx_user_reg = prefix_path / "pfx" / "user.reg"
        is_first_run = not pfx_user_reg.exists()
        if is_first_run:
            health_timeout = 180  # 3 minutes for first-time prefix bootstrap
            status(f"Process spawned (PID {process.pid}) — first run, bootstrapping prefix (this takes 1-3 minutes)...")
        else:
            health_timeout = 30  # 30 seconds for subsequent launches
            status(f"Process spawned (PID {process.pid}) — verifying it stays alive...")

        # Poll every 0.5s for up to health_timeout seconds.
        health_ticks = int(health_timeout / 0.5)
        for tick in range(health_ticks):
            time.sleep(0.5)
            ret = process.poll()
            if ret is not None:
                # Process died. Wait for stderr thread to finish collecting.
                stderr_thread.join(timeout=3)

                # Build the full error report with Wine's actual stderr.
                wine_stderr = "".join(stderr_lines[-200:])  # Last 200 lines

                # Also read our log file for the protonfixes output.
                log_content = ""
                try:
                    lf.close()
                except Exception:
                    pass
                try:
                    log_content = log_file.read_text()[-3000:]
                except Exception:
                    pass

                status(f"Process died with exit code {ret} after {(tick + 1) * 0.5:.1f}s")

                # Build a diagnostic error message.
                diag_lines = []
                diag_lines.append(f"Wine/Proton exited immediately (code {ret}).\n")
                diag_lines.append(f"Runner: {runner.variant} ({runner.version})")
                diag_lines.append(f"Command: {' '.join(cmd)}")
                diag_lines.append(f"Prefix: {prefix_path}\n")

                if wine_stderr.strip():
                    diag_lines.append("--- Wine/Proton stderr (last 200 lines) ---")
                    diag_lines.append(wine_stderr)
                    diag_lines.append("--- end stderr ---\n")
                else:
                    diag_lines.append("(No Wine/Proton stderr output captured)\n")

                diag_lines.append("--- CachyVI log tail ---")
                diag_lines.append(log_content)
                diag_lines.append("--- end log ---\n")

                # Also check for Proton's own log file.
                proton_log = prefix_path / "steam-0.log"
                proton_log_content = ""
                if proton_log.exists():
                    try:
                        proton_log_content = proton_log.read_text()[-2000:]
                        diag_lines.append("--- Proton log (steam-0.log) tail ---")
                        diag_lines.append(proton_log_content)
                        diag_lines.append("--- end proton log ---\n")
                    except Exception:
                        pass

                diag_lines.append("Common fixes:")
                diag_lines.append("• Install GE-Proton: download from")
                diag_lines.append("  https://github.com/GloriousEggroll/proton-ge-custom/releases")
                diag_lines.append("  extract to ~/.steam/root/compatibilitytools.d/")
                diag_lines.append("• Make sure the game path is correct and contains")
                diag_lines.append("  game_scarlett_master.exe")
                diag_lines.append("• Check that your NVIDIA driver is up to date")
                diag_lines.append("• Run 'vulkaninfo' to verify Vulkan works")

                return LaunchResult(
                    success=False,
                    error="\n".join(diag_lines),
                    log_file=str(log_file),
                )

        # If we get here, the process survived the health check.
        start_time = datetime.now()
        config.set("last_played", start_time.isoformat())
        config.set("play_count", config.get("play_count", 0) + 1)
        config.save()

        status(f"Game launched and running — PID {process.pid}")

        if warnings:
            for w in warnings:
                status(f"Warning: {w}")

        try:
            lf.close()
        except Exception:
            pass

        return LaunchResult(
            success=True,
            pid=process.pid,
            warnings=warnings,
            start_time=start_time,
            log_file=str(log_file),
            env_vars={
                "runner": runner.path,
                "runner_type": runner.runner_type,
                "runner_variant": runner.variant,
                "runner_version": runner.version,
                "log": str(log_file),
                "prefix": str(prefix_path),
            },
        )

    except PermissionError:
        try:
            lf.close()
        except Exception:
            pass
        return LaunchResult(
            success=False,
            error=(
                f"Permission denied running {game_exe}\n"
                f"Try: chmod +x {game_exe}"
            ),
            log_file=str(log_file),
        )
    except OSError as e:
        try:
            lf.close()
        except Exception:
            pass
        return LaunchResult(
            success=False,
            error=(
                f"Launch failed: {e}\n\n"
                f"Command was: {' '.join(cmd)}\n"
                f"Check the log at: {log_file}"
            ),
            log_file=str(log_file),
        )
