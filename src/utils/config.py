"""Paths and persistent settings."""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from .. import APP_NAME, APP_VERSION  # noqa: F401  (re-exported)


def _xdg(var: str, fallback: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / fallback


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "cachyvi"
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "cachyvi"
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache") / "cachyvi"

SHADER_CACHE_DIR = CACHE_DIR / "shaders"
PREFIXES_DIR = DATA_DIR / "prefixes"
SAVES_BACKUP_DIR = DATA_DIR / "saves_backup"
MODS_DIR = DATA_DIR / "mods"
LOGS_DIR = DATA_DIR / "logs"
PERF_DIR = DATA_DIR / "performance"
PROFILES_DIR = CONFIG_DIR / "profiles"

# Sections a profile captures. The game itself is never part of a profile.
PROFILE_SECTIONS = ("graphics", "nvidia", "system")

DEFAULTS: dict[str, Any] = {
    "game_path": "",
    "game_executable": "",
    "game_name": "",
    "game_id": "",             # names the prefix and backups; survives a rename
    "launch_args": "",
    "saves_path": "",
    "runner": "auto",
    "active_profile": "",
    "graphics": {
        "overlay": False,
        "fps_limit": 0,
        "hdr": False,
        "wayland": False,
        "ray_tracing": True,
    },
    "nvidia": {
        "dlss": True,
        "dlss_latest": True,
        "smooth_motion": False,
        "dlss_indicator": False,
        "shader_cache_gb": 12,
    },
    "system": {
        "gamemode": True,
        "record_performance": True,
        "backup_saves": True,
        "debug_log": False,
    },
    "mods": {"enabled": True},
}


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, SHADER_CACHE_DIR, PREFIXES_DIR, SAVES_BACKUP_DIR,
              MODS_DIR, LOGS_DIR, PERF_DIR, PROFILES_DIR):
        d.mkdir(parents=True, exist_ok=True)


def asset_path(*parts: str) -> Path:
    """Path to a bundled asset, from source or from the PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parents[2]
    return root.joinpath("assets", *parts)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "game"


def write_json(path: Path, data: Any) -> None:
    """Write through a temp file so a crash can't leave half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: Path, fallback: Any) -> Any:
    """Read JSON. A damaged file is set aside as .broken, not overwritten."""
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return fallback
    except (OSError, ValueError):
        try:
            path.replace(path.with_suffix(path.suffix + ".broken"))
        except OSError:
            pass
        return fallback
    return data if isinstance(data, type(fallback)) else fallback


def _merge(defaults: dict, current: dict) -> dict:
    merged = copy.deepcopy(defaults)
    for key, value in current.items():
        if isinstance(merged.get(key), dict):
            if isinstance(value, dict):
                merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class Config:
    """JSON-backed settings with dotted-key access."""

    def __init__(self, path: Path | None = None):
        ensure_dirs()
        self._path = path or CONFIG_DIR / "config.json"
        self._data = _merge(DEFAULTS, read_json(self._path, {}))
        # 1.0.x stored launch arguments as a list.
        if isinstance(self._data["launch_args"], list):
            self._data["launch_args"] = " ".join(map(str, self._data["launch_args"]))

    def save(self) -> None:
        write_json(self._path, self._data)

    def get(self, key: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, key: str, value: Any) -> None:
        *parents, last = key.split(".")
        node = self._data
        for part in parents:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[last] = value
        self.save()

    # -- the selected game ---------------------------------------------------

    @property
    def executable(self) -> Path | None:
        folder, exe = self.get("game_path"), self.get("game_executable")
        return Path(folder) / exe if folder and exe else None

    def set_executable(self, exe: Path, name: str = "") -> None:
        game_id = slugify(guess_name(exe))
        if game_id != self.game_id:         # these belong to the previous game
            self._data["saves_path"] = self._data["launch_args"] = ""
        self._data["game_id"] = game_id
        self._data["game_path"] = str(exe.parent)
        self._data["game_executable"] = exe.name
        self._data["game_name"] = name or guess_name(exe)
        self.save()

    @property
    def game_name(self) -> str:
        exe = self.executable
        return self.get("game_name") or (guess_name(exe) if exe else "")

    @property
    def game_id(self) -> str:
        exe = self.executable
        return self.get("game_id") or (slugify(guess_name(exe)) if exe else "")

    @property
    def prefix(self) -> Path:
        return PREFIXES_DIR / (self.game_id or "none")

    # -- profiles ------------------------------------------------------------

    def list_profiles(self) -> list[str]:
        return sorted(p.stem for p in PROFILES_DIR.glob("*.json")
                      if any(s in read_json(p, {}) for s in ("graphics", "nvidia", "system")))

    def save_profile(self, name: str) -> str:
        slug = slugify(name)
        write_json(PROFILES_DIR / f"{slug}.json", {s: self._data[s] for s in PROFILE_SECTIONS})
        self.set("active_profile", slug)
        return slug

    def load_profile(self, name: str) -> None:
        saved = read_json(PROFILES_DIR / f"{name}.json", {})
        for section in PROFILE_SECTIONS:
            if isinstance(saved.get(section), dict):
                self._data[section] = _merge(DEFAULTS[section], saved[section])
        self.set("active_profile", name)

    def delete_profile(self, name: str) -> None:
        (PROFILES_DIR / f"{name}.json").unlink(missing_ok=True)
        if self.get("active_profile") == name:
            self.set("active_profile", "")


def guess_name(exe: Path) -> str:
    """A readable title from the install folder, or the exe if that's generic."""
    generic = {"bin", "binaries", "win64", "x64", "game", "games", "retail", "downloads", ""}
    for part in (exe.parent.name, exe.parent.parent.name):
        if part.lower() not in generic:
            return re.sub(r"[._]+", " ", part).strip()
    return exe.stem
