"""CachyVI game launch engine — detects game files, configures environment, launches."""

import os
import subprocess
import signal
import time
import json
import logging
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import Optional, Callable

from ..utils.config import (
    Config, DATA_DIR, LOGS_DIR, SHADER_CACHE_DIR, TEXTURE_CACHE_DIR
)
from ..hardware.nvidia import detect_gpu, NvidiaGPUInfo

logger = logging.getLogger("cachyvi.launcher")

GAME_EXECUTABLES = ["game_scarlett_master.exe", "gta6.exe", "GTA6.exe", "GTAVI.exe", "PlayGTAVI.exe"]
GAME_MARKER_FILES = ["update.rpf", "common.rpf", "x64a.rpf"]


@dataclass
class LaunchResult:
    """Result of a game launch attempt."""
    success: bool
    pid: Optional[int] = None
    error: Optional[str] = None
    start_time: Optional[datetime] = None
    env_vars: dict = None

    def __post_init__(self):
        if self.env_vars is None:
            self.env_vars = {}


@dataclass
class GameSession:
    """Active game session tracker."""
    pid: int
    start_time: datetime
    process: Optional[subprocess.Popen] = None
    fps_samples: list = None
    frame_times: list = None

    def __post_init__(self):
        if self.fps_samples is None:
            self.fps_samples = []
        if self.frame_times is None:
            self.frame_times = []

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


def find_game_path(hint: str = "") -> Optional[Path]:
    """Auto-detect GTA VI installation path."""
    search_paths = []

    if hint and Path(hint).exists():
        search_paths.append(Path(hint))

    common_locations = [
        Path.home() / "Games" / "GTA VI",
        Path.home() / "Games" / "GTAVI",
        Path.home() / "Games" / "Grand Theft Auto VI",
        Path.home() / ".local" / "share" / "Steam" / "steamapps" / "common" / "Grand Theft Auto VI",
        Path.home() / ".steam" / "steam" / "steamapps" / "common" / "Grand Theft Auto VI",
        Path("/mnt/games/GTA VI"),
        Path("/mnt/games/GTAVI"),
        Path("/opt/games/GTA VI"),
    ]

    for drive in Path("/mnt").iterdir() if Path("/mnt").exists() else []:
        if drive.is_dir():
            search_paths.append(drive / "Games" / "GTA VI")
            search_paths.append(drive / "Games" / "GTAVI")
            search_paths.append(drive / "SteamLibrary" / "steamapps" / "common" / "Grand Theft Auto VI")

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

    found_exe = False
    for exe in GAME_EXECUTABLES:
        if (path / exe).exists():
            found_exe = True
            break

    found_data = False
    for marker in GAME_MARKER_FILES:
        if (path / marker).exists():
            found_data = True
            break

    if not found_exe and not found_data:
        return False, "No GTA VI game files found in this directory"
    if not found_exe:
        return False, "Game data files found but no executable — check your installation"

    return True, "Valid GTA VI installation detected"


def _build_nvidia_env(config: Config, gpu: NvidiaGPUInfo) -> dict[str, str]:
    """Build environment variables optimized for NVIDIA Vulkan rendering."""
    env = dict(os.environ)

    env["VK_ICD_FILENAMES"] = "/usr/share/vulkan/icd.d/nvidia_icd.json"
    env["VK_LAYER_PATH"] = "/usr/share/vulkan/explicit_layer.d"
    env["__GL_SHADER_DISK_CACHE"] = "1"
    env["__GL_SHADER_DISK_CACHE_PATH"] = str(SHADER_CACHE_DIR)
    env["__GL_SHADER_DISK_CACHE_SIZE"] = str(config.get("performance.shader_cache_limit_gb", 10) * 1024 * 1024 * 1024)
    env["__GL_SHADER_DISK_CACHE_SKIP_CLEANUP"] = "1"

    env["__GL_THREADED_OPTIMIZATIONS"] = "1"
    env["__GL_YIELD"] = "NOTHING"
    env["__GL_MaxFramesAllowed"] = "1"

    if config.get("performance.async_compute", True):
        env["VKD3D_CONFIG"] = "dxr11,force_host_cached"
        env["RADV_PERFTEST"] = ""

    env["DXVK_ASYNC"] = "1"
    env["DXVK_STATE_CACHE"] = "1"
    env["DXVK_STATE_CACHE_PATH"] = str(SHADER_CACHE_DIR)

    if config.get("vulkan.hdr", False):
        env["DXVK_HDR"] = "1"
        env["ENABLE_HDR_WSI"] = "1"

    if config.get("performance.resizable_bar", True) and gpu.resizable_bar:
        env["VKD3D_CONFIG"] = env.get("VKD3D_CONFIG", "") + ",force_host_cached"

    if not config.get("vulkan.vsync", True):
        env["vblank_mode"] = "0"
        env["__GL_SYNC_TO_VBLANK"] = "0"

    max_fps = config.get("vulkan.max_fps", 0)
    if max_fps > 0:
        env["MANGOHUD_CONFIG"] = f"fps_limit={max_fps}"

    env["PROTON_ENABLE_NVAPI"] = "1"
    env["DXVK_ENABLE_NVAPI"] = "1"

    if gpu.dlss_supported and config.get("dlss.enabled", True):
        env["PROTON_HIDE_NVIDIA_GPU"] = "0"
        env["PROTON_ENABLE_NGX_UPDATER"] = "1"

    env["WINE_FULLSCREEN_FSR"] = "0"

    env["CACHYVI_GPU"] = gpu.name
    env["CACHYVI_ARCH"] = gpu.architecture
    env["CACHYVI_VRAM"] = str(gpu.vram_total_mb)
    env["CACHYVI_VERSION"] = "1.0.0"

    return env


def _find_wine_or_proton() -> tuple[Optional[str], str]:
    """Locate Wine or Proton for running the Windows executable."""
    proton_paths = [
        Path.home() / ".steam" / "root" / "compatibilitytools.d",
        Path.home() / ".steam" / "steam" / "compatibilitytools.d",
        Path("/usr/share/steam/compatibilitytools.d"),
    ]

    for base in proton_paths:
        if base.exists():
            candidates = sorted(base.iterdir(), reverse=True)
            for candidate in candidates:
                proton_exe = candidate / "proton"
                if proton_exe.exists():
                    return str(proton_exe), "proton"

    for wine_name in ["wine", "wine64", "wine-staging"]:
        try:
            result = subprocess.run(
                ["which", wine_name],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                return result.stdout.strip(), "wine"
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue

    return None, "none"


def launch_game(config: Config, on_status: Optional[Callable[[str], None]] = None) -> LaunchResult:
    """Launch GTA VI with NVIDIA-optimized environment."""
    def status(msg: str):
        logger.info(msg)
        if on_status:
            on_status(msg)

    game_path = Path(config.get("game_path", ""))
    if not game_path or not game_path.exists():
        return LaunchResult(success=False, error="Game path not set or does not exist")

    valid, msg = validate_game_path(game_path)
    if not valid:
        return LaunchResult(success=False, error=msg)

    status("Detecting NVIDIA GPU...")
    gpu = detect_gpu()
    if gpu.errors:
        return LaunchResult(success=False, error=f"GPU detection failed: {'; '.join(gpu.errors)}")

    status(f"Found {gpu.name} ({gpu.architecture}, {gpu.vram_total_mb} MiB VRAM)")

    game_exe = None
    for exe_name in GAME_EXECUTABLES:
        candidate = game_path / exe_name
        if candidate.exists():
            game_exe = candidate
            break

    if game_exe is None:
        return LaunchResult(success=False, error="No game executable found in game directory")

    status("Locating Wine/Proton...")
    runner, runner_type = _find_wine_or_proton()
    if runner is None:
        return LaunchResult(
            success=False,
            error="No Wine or Proton installation found. Install wine or proton-ge."
        )
    status(f"Using {runner_type}: {runner}")

    status("Building NVIDIA-optimized environment...")
    env = _build_nvidia_env(config, gpu)

    if runner_type == "proton":
        cmd = [runner, "run", str(game_exe)]
        env["STEAM_COMPAT_DATA_PATH"] = str(DATA_DIR / "proton_prefix")
        env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(Path.home() / ".steam" / "steam")
        (DATA_DIR / "proton_prefix").mkdir(parents=True, exist_ok=True)
    else:
        cmd = [runner, str(game_exe)]
        env["WINEPREFIX"] = str(DATA_DIR / "wine_prefix")
        (DATA_DIR / "wine_prefix").mkdir(parents=True, exist_ok=True)

    extra_args = config.get("launch_args", [])
    if extra_args:
        cmd.extend(extra_args)

    log_file = LOGS_DIR / f"cachyvi_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

    status("Launching GTA VI...")
    try:
        with open(log_file, "w") as lf:
            process = subprocess.Popen(
                cmd,
                cwd=str(game_path),
                env=env,
                stdout=lf,
                stderr=subprocess.STDOUT,
                preexec_fn=os.setsid,
            )

        start_time = datetime.now()
        config.set("last_played", start_time.isoformat())
        config.set("play_count", config.get("play_count", 0) + 1)

        status(f"Game launched (PID {process.pid})")
        return LaunchResult(
            success=True,
            pid=process.pid,
            start_time=start_time,
            env_vars={"runner": runner, "runner_type": runner_type, "log": str(log_file)},
        )

    except PermissionError:
        return LaunchResult(success=False, error=f"Permission denied running {game_exe}")
    except OSError as e:
        return LaunchResult(success=False, error=f"Launch failed: {e}")
