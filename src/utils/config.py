"""CachyVI configuration management — profiles, paths, settings persistence."""

import json
import os
import shutil
from pathlib import Path
from datetime import datetime
from typing import Any

APP_NAME = "CachyVI"
APP_VERSION = "1.0.2"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "cachyvi"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "cachyvi"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "cachyvi"

TEXTURE_CACHE_DIR = CACHE_DIR / "textures"
SHADER_CACHE_DIR = CACHE_DIR / "shaders"
BENCHMARK_DIR = DATA_DIR / "benchmarks"
SAVES_DIR = DATA_DIR / "saves"
SAVES_BACKUP_DIR = DATA_DIR / "saves_backup"
MODS_DIR = DATA_DIR / "mods"
LOGS_DIR = DATA_DIR / "logs"
PROFILES_DIR = CONFIG_DIR / "profiles"

DEFAULT_TEXTURE_CACHE_LIMIT_GB = 200
DEFAULT_SHADER_CACHE_LIMIT_GB = 10

SUPPORTED_NVIDIA_ARCHS = {
    "pascal": {"min_cc": "6.0", "name": "GTX 10xx", "rt": False, "dlss": False},
    "turing": {"min_cc": "7.5", "name": "RTX 20xx", "rt": True, "dlss": True},
    "ampere": {"min_cc": "8.6", "name": "RTX 30xx", "rt": True, "dlss": True},
    "ada": {"min_cc": "8.9", "name": "RTX 40xx", "rt": True, "dlss": True},
    "blackwell": {"min_cc": "10.0", "name": "RTX 50xx", "rt": True, "dlss": True},
}

VULKAN_REQUIRED_EXTENSIONS = [
    "VK_KHR_swapchain",
    "VK_KHR_dynamic_rendering",
    "VK_KHR_synchronization2",
    "VK_KHR_buffer_device_address",
    "VK_EXT_descriptor_indexing",
    "VK_KHR_ray_tracing_pipeline",
    "VK_KHR_acceleration_structure",
    "VK_KHR_ray_query",
    "VK_NV_ray_tracing",
    "VK_NV_mesh_shader",
]

DLSS_QUALITY_MODES = {
    "ultra_performance": {"label": "Ultra Performance", "scale": 0.33},
    "performance": {"label": "Performance", "scale": 0.50},
    "balanced": {"label": "Balanced", "scale": 0.58},
    "quality": {"label": "Quality", "scale": 0.67},
    "ultra_quality": {"label": "Ultra Quality", "scale": 0.77},
    "dlaa": {"label": "DLAA (Native)", "scale": 1.0},
}


def _ensure_dirs():
    """Create all application directories."""
    for d in [CONFIG_DIR, DATA_DIR, CACHE_DIR, TEXTURE_CACHE_DIR, SHADER_CACHE_DIR,
              BENCHMARK_DIR, SAVES_DIR, SAVES_BACKUP_DIR, MODS_DIR, LOGS_DIR, PROFILES_DIR]:
        d.mkdir(parents=True, exist_ok=True)


_ensure_dirs()


class Config:
    """Main configuration store — JSON-backed, profile-aware."""

    _defaults = {
        "game_path": "",
        "game_executable": "game_scarlett_master.exe",
        "active_profile": "default",
        "last_played": None,
        "play_count": 0,
        "total_play_time_seconds": 0,
        "auto_detect_settings": True,
        "launch_args": [],
        "vulkan": {
            "validation_layers": False,
            "preferred_icd": "nvidia",
            "vsync": True,
            "triple_buffer": True,
            "hdr": False,
            "max_fps": 0,
        },
        "dlss": {
            "enabled": True,
            "quality_mode": "quality",
            "ray_reconstruction": True,
            "frame_generation": False,
            "multi_frame_generation": False,
            "sharpness": 0.5,
        },
        "ray_tracing": {
            "enabled": True,
            "shadows": True,
            "reflections": True,
            "global_illumination": True,
            "quality": "high",
        },
        "performance": {
            "shader_cache_enabled": True,
            "shader_cache_limit_gb": DEFAULT_SHADER_CACHE_LIMIT_GB,
            "texture_cache_enabled": True,
            "texture_cache_limit_gb": DEFAULT_TEXTURE_CACHE_LIMIT_GB,
            "precompile_shaders": True,
            "async_compute": True,
            "resizable_bar": True,
        },
        "display": {
            "resolution": "native",
            "fullscreen": True,
            "borderless": False,
            "ultrawide": False,
            "wayland": True,
            "compositor": "auto",
        },
        "audio": {
            "backend": "pipewire",
            "spatial": True,
        },
        "mods": {
            "enabled": True,
            "auto_update": False,
        },
        "ui": {
            "theme": "cachyvi_dark",
            "show_fps_overlay": True,
            "minimize_to_tray": True,
        },
    }

    def __init__(self):
        self._path = CONFIG_DIR / "config.json"
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self):
        if self._path.exists():
            with open(self._path, "r") as f:
                self._data = json.load(f)
        self._data = self._merge_defaults(self._defaults, self._data)

    def _merge_defaults(self, defaults: dict, current: dict) -> dict:
        merged = dict(defaults)
        for key, value in current.items():
            if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = self._merge_defaults(merged[key], value)
            else:
                merged[key] = value
        return merged

    def save(self):
        with open(self._path, "w") as f:
            json.dump(self._data, f, indent=2, default=str)

    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        node = self._data
        for k in keys:
            if isinstance(node, dict) and k in node:
                node = node[k]
            else:
                return default
        return node

    def set(self, key: str, value: Any):
        keys = key.split(".")
        node = self._data
        for k in keys[:-1]:
            if k not in node or not isinstance(node[k], dict):
                node[k] = {}
            node = node[k]
        node[keys[-1]] = value
        self.save()

    @property
    def data(self) -> dict:
        return self._data

    def export_profile(self, name: str):
        profile_path = PROFILES_DIR / f"{name}.json"
        profile_data = {
            "name": name,
            "created": datetime.now().isoformat(),
            "vulkan": self._data.get("vulkan", {}),
            "dlss": self._data.get("dlss", {}),
            "ray_tracing": self._data.get("ray_tracing", {}),
            "performance": self._data.get("performance", {}),
            "display": self._data.get("display", {}),
        }
        with open(profile_path, "w") as f:
            json.dump(profile_data, f, indent=2)

    def import_profile(self, name: str):
        profile_path = PROFILES_DIR / f"{name}.json"
        if not profile_path.exists():
            raise FileNotFoundError(f"Profile '{name}' not found")
        with open(profile_path, "r") as f:
            profile_data = json.load(f)
        for section in ["vulkan", "dlss", "ray_tracing", "performance", "display"]:
            if section in profile_data:
                self._data[section] = profile_data[section]
        self._data["active_profile"] = name
        self.save()

    def list_profiles(self) -> list[str]:
        return [p.stem for p in PROFILES_DIR.glob("*.json")]
