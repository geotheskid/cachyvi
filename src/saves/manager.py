"""Save snapshots: the whole save folder as one zip, restorable in one step."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..utils.config import SAVES_BACKUP_DIR, Config

KEEP_AUTOMATIC = 10


@dataclass
class Snapshot:
    path: Path
    label: str
    created: datetime
    automatic: bool
    files: int
    size: int


class SaveManager:
    def __init__(self, config: Config):
        self._config = config
        self._dir = SAVES_BACKUP_DIR / (config.game_id or "none")

    @property
    def folder(self) -> Path | None:
        """The save folder: the one the user picked, or the obvious one in the prefix."""
        chosen = self._config.get("saves_path")
        if chosen:
            return Path(chosen) if Path(chosen).is_dir() else None
        if not self._config.game_id:
            return None
        user = self._config.prefix / "drive_c/users/steamuser"
        for base in (user / "Documents/My Games", user / "Documents/Rockstar Games", user / "Saved Games"):
            try:
                if any(p.is_file() for p in base.rglob("*")):
                    return base
            except OSError:
                pass
        return None

    def files(self) -> list[Path]:
        folder = self.folder
        return sorted(p for p in folder.rglob("*") if p.is_file()) if folder else []

    def snapshot(self, label: str, automatic: bool = False) -> Path | None:
        folder, files = self.folder, self.files()
        if not files:
            return None
        if automatic:
            last = next(iter(self.snapshots()), None)
            if last and max(f.stat().st_mtime for f in files) <= last.created.timestamp():
                return None             # nothing changed since the last one
        self._dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        dest = self._dir / f"{now:%Y%m%d_%H%M%S_%f}.zip"
        part = dest.with_suffix(".part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.comment = json.dumps({"label": label, "created": now.isoformat(), "automatic": automatic}).encode()
            for f in files:
                z.write(f, f.relative_to(folder).as_posix())
        part.rename(dest)
        if automatic:
            for old in [s for s in self.snapshots() if s.automatic][KEEP_AUTOMATIC:]:
                old.path.unlink(missing_ok=True)
        return dest

    def snapshots(self) -> list[Snapshot]:
        found = []
        for p in self._dir.glob("*.zip"):
            try:
                with zipfile.ZipFile(p) as z:
                    meta = json.loads(z.comment)
                    found.append(Snapshot(p, meta["label"], datetime.fromisoformat(meta["created"]),
                                          meta["automatic"], len(z.namelist()), p.stat().st_size))
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                continue
        return sorted(found, key=lambda s: s.created, reverse=True)

    def restore(self, snap: Snapshot) -> None:
        """Replace the current saves. They are snapshotted first, so this can be undone."""
        folder = self.folder
        if folder is None:
            raise OSError("Choose the save folder first.")
        self.snapshot("Before restore")
        with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".cachyvi-") as tmp:
            fresh, old = Path(tmp) / "new", Path(tmp) / "old"
            fresh.mkdir()
            with zipfile.ZipFile(snap.path) as z:
                z.extractall(fresh)
            folder.rename(old)
            try:
                shutil.move(str(fresh), str(folder))
            except OSError:
                old.rename(folder)
                raise

    @staticmethod
    def delete(snap: Snapshot) -> None:
        snap.path.unlink(missing_ok=True)
