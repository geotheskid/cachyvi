"""Save file manager — backup, restore, browse saves with metadata."""

import os
import json
import shutil
import hashlib
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import Optional

from ..utils.config import SAVES_DIR, SAVES_BACKUP_DIR, DATA_DIR


@dataclass
class SaveInfo:
    """Metadata for a single save file."""
    filename: str
    filepath: str
    size_bytes: int
    modified: str
    checksum: str
    backup_count: int = 0
    notes: str = ""


class SaveManager:
    """Manages game save files with backup and restore."""

    def __init__(self, game_path: Optional[Path] = None):
        self._game_path = game_path
        self._game_saves_dir = self._find_saves_dir()
        self._manifest_path = SAVES_DIR / "saves_manifest.json"
        self._manifest: dict = {}
        self._load_manifest()

    def _find_saves_dir(self) -> Optional[Path]:
        """Find the game's save directory."""
        candidates = [
            DATA_DIR / "wine_prefix" / "drive_c" / "Users" / os.environ.get("USER", "user") /
            "Documents" / "Rockstar Games" / "GTA VI" / "Profiles",
            DATA_DIR / "proton_prefix" / "pfx" / "drive_c" / "users" / "steamuser" /
            "Documents" / "Rockstar Games" / "GTA VI" / "Profiles",
            Path.home() / "Documents" / "Rockstar Games" / "GTA VI" / "Profiles",
        ]
        for c in candidates:
            if c.exists():
                return c
        return SAVES_DIR

    def _load_manifest(self):
        if self._manifest_path.exists():
            with open(self._manifest_path, "r") as f:
                self._manifest = json.load(f)

    def _save_manifest(self):
        SAVES_DIR.mkdir(parents=True, exist_ok=True)
        with open(self._manifest_path, "w") as f:
            json.dump(self._manifest, f, indent=2)

    @staticmethod
    def _file_checksum(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()[:16]

    def list_saves(self) -> list[SaveInfo]:
        """List all saves in the game's save directory."""
        saves = []
        search_dir = self._game_saves_dir or SAVES_DIR
        if not search_dir.exists():
            return saves

        for f in sorted(search_dir.rglob("*")):
            if f.is_file() and f.suffix.lower() in (".sav", ".dat", ".bin", ""):
                saves.append(SaveInfo(
                    filename=f.name,
                    filepath=str(f),
                    size_bytes=f.stat().st_size,
                    modified=datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
                    checksum=self._file_checksum(f),
                    backup_count=len(list((SAVES_BACKUP_DIR / f.stem).glob("*")))
                        if (SAVES_BACKUP_DIR / f.stem).exists() else 0,
                ))
        return saves

    def backup_save(self, save_path: Path) -> Path:
        """Create a timestamped backup of a save file."""
        backup_subdir = SAVES_BACKUP_DIR / save_path.stem
        backup_subdir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{save_path.stem}_{timestamp}{save_path.suffix}"
        backup_path = backup_subdir / backup_name

        shutil.copy2(save_path, backup_path)
        return backup_path

    def restore_save(self, backup_path: Path, save_name: str) -> Path:
        """Restore a save from backup to the game's save directory."""
        dest_dir = self._game_saves_dir or SAVES_DIR
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / save_name
        shutil.copy2(backup_path, dest)
        return dest

    def list_backups(self, save_stem: str) -> list[dict]:
        """List all backups for a specific save."""
        backup_dir = SAVES_BACKUP_DIR / save_stem
        if not backup_dir.exists():
            return []

        backups = []
        for f in sorted(backup_dir.iterdir(), reverse=True):
            if f.is_file():
                backups.append({
                    "filename": f.name,
                    "path": str(f),
                    "size_bytes": f.stat().st_size,
                    "created": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
                })
        return backups

    def backup_all(self) -> int:
        """Backup all current saves."""
        count = 0
        for save in self.list_saves():
            self.backup_save(Path(save.filepath))
            count += 1
        return count

