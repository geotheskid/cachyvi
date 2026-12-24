"""Mod loader and manager — toggle, configure, and organize mods."""

import json
import shutil
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
from datetime import datetime

from ..utils.config import MODS_DIR


@dataclass
class ModInfo:
    """Single mod metadata."""
    id: str
    name: str
    version: str = "1.0.0"
    author: str = "Unknown"
    description: str = ""
    enabled: bool = True
    path: str = ""
    config_file: str = ""
    installed_at: str = ""
    load_order: int = 100
    tags: list[str] = field(default_factory=list)
    settings: dict = field(default_factory=dict)


class ModManager:
    """Manages mod installation, toggling, ordering, and per-mod settings."""

    def __init__(self):
        self._manifest_path = MODS_DIR / "manifest.json"
        self._mods: dict[str, ModInfo] = {}
        self._load()

    def _load(self):
        if self._manifest_path.exists():
            with open(self._manifest_path, "r") as f:
                data = json.load(f)
            for mod_id, mod_data in data.items():
                self._mods[mod_id] = ModInfo(**mod_data)

    def _save(self):
        MODS_DIR.mkdir(parents=True, exist_ok=True)
        with open(self._manifest_path, "w") as f:
            json.dump({k: asdict(v) for k, v in self._mods.items()}, f, indent=2)

    def install_mod(self, source_path: Path, mod_id: Optional[str] = None) -> ModInfo:
        """Install a mod from a directory or archive."""
        if not source_path.exists():
            raise FileNotFoundError(f"Mod source not found: {source_path}")

        if mod_id is None:
            mod_id = source_path.stem.lower().replace(" ", "_")

        dest = MODS_DIR / mod_id
        if dest.exists():
            shutil.rmtree(dest)

        if source_path.is_dir():
            shutil.copytree(source_path, dest)
        else:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, dest / source_path.name)

        info_file = dest / "mod.json"
        if info_file.exists():
            with open(info_file, "r") as f:
                meta = json.load(f)
        else:
            meta = {}

        mod = ModInfo(
            id=mod_id,
            name=meta.get("name", mod_id.replace("_", " ").title()),
            version=meta.get("version", "1.0.0"),
            author=meta.get("author", "Unknown"),
            description=meta.get("description", ""),
            enabled=True,
            path=str(dest),
            installed_at=datetime.now().isoformat(),
            tags=meta.get("tags", []),
        )

        self._mods[mod_id] = mod
        self._save()
        return mod

    def uninstall_mod(self, mod_id: str):
        if mod_id in self._mods:
            mod_path = Path(self._mods[mod_id].path)
            if mod_path.exists():
                shutil.rmtree(mod_path)
            del self._mods[mod_id]
            self._save()

    def toggle_mod(self, mod_id: str, enabled: Optional[bool] = None):
        if mod_id in self._mods:
            if enabled is None:
                self._mods[mod_id].enabled = not self._mods[mod_id].enabled
            else:
                self._mods[mod_id].enabled = enabled
            self._save()

    def set_load_order(self, mod_id: str, order: int):
        if mod_id in self._mods:
            self._mods[mod_id].load_order = order
            self._save()

    def get_mod(self, mod_id: str) -> Optional[ModInfo]:
        return self._mods.get(mod_id)

    def list_mods(self, enabled_only: bool = False) -> list[ModInfo]:
        mods = list(self._mods.values())
        if enabled_only:
            mods = [m for m in mods if m.enabled]
        return sorted(mods, key=lambda m: m.load_order)

    def update_mod_settings(self, mod_id: str, settings: dict):
        if mod_id in self._mods:
            self._mods[mod_id].settings.update(settings)
            self._save()

    def get_active_mod_paths(self) -> list[Path]:
        """Get paths for all enabled mods in load order."""
        return [Path(m.path) for m in self.list_mods(enabled_only=True)]
