"""Mods: stored apart from the game, copied in for a session, removed after.

Files a mod replaces are moved into `.cachyvi_backup` inside the game folder
and a journal is written before anything changes, so an interrupted session
can always be undone.
"""

from __future__ import annotations

import shutil
import zipfile
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path

from ..utils.config import MODS_DIR, read_json, slugify, write_json

BACKUP = ".cachyvi_backup"
META = "mod.json"


@dataclass
class ModInfo:
    id: str
    name: str
    version: str = ""
    author: str = ""
    description: str = ""
    enabled: bool = True
    path: str = ""
    installed_at: str = ""
    load_order: int = 100


class ModError(Exception):
    """A problem with a mod that should be shown to the user as is."""


class ModManager:
    def __init__(self, root: Path = MODS_DIR):
        self._root = root
        self._manifest = root / "manifest.json"
        known = {f.name for f in fields(ModInfo)}
        self._mods = {k: ModInfo(**{a: b for a, b in v.items() if a in known})
                      for k, v in read_json(self._manifest, {}).items()}

    def _save(self) -> None:
        write_json(self._manifest, {k: asdict(v) for k, v in self._mods.items()})

    def list_mods(self) -> list[ModInfo]:
        return sorted(self._mods.values(), key=lambda m: (m.load_order, m.name.lower()))

    def install(self, source: Path) -> ModInfo:
        """Add a mod from a folder or a .zip."""
        mod_id = slugify(source.name if source.is_dir() else source.stem)
        staging = self._root / f".new-{mod_id}"
        shutil.rmtree(staging, ignore_errors=True)
        try:
            if source.is_dir():
                shutil.copytree(source, staging, ignore_dangling_symlinks=True)
            elif zipfile.is_zipfile(source):
                self._unzip(source, staging)
            else:
                raise ModError(f"{source.name} isn't a folder or a .zip. Extract it first, then add the folder.")
            files = [p for p in staging.rglob("*") if p.is_file() and p.name != META]
            if not files:
                raise ModError(f"{source.name} is empty.")
            meta = read_json(staging / META, {})
            dest = self._root / mod_id
            shutil.rmtree(dest, ignore_errors=True)
            staging.rename(dest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

        old = self._mods.get(mod_id)
        order = old.load_order if old else max((m.load_order for m in self._mods.values()), default=0) + 1
        mod = ModInfo(id=mod_id, name=str(meta.get("name") or source.stem), version=str(meta.get("version", "")),
                      author=str(meta.get("author", "")), description=str(meta.get("description", "")),
                      path=str(dest), installed_at=datetime.now().isoformat(timespec="seconds"), load_order=order)
        self._mods[mod_id] = mod
        self._save()
        return mod

    @staticmethod
    def _unzip(archive: Path, dest: Path) -> None:
        dest.mkdir(parents=True)
        root = dest.resolve()
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                if not (dest / member.filename).resolve().is_relative_to(root):
                    raise ModError(f"{archive.name} tries to write outside its own folder, so it wasn't added.")
            z.extractall(dest)

    def remove(self, mod_id: str) -> None:
        mod = self._mods.pop(mod_id, None)
        if mod:
            shutil.rmtree(self._root / mod_id, ignore_errors=True)
            self._save()

    def set_enabled(self, mod_id: str, enabled: bool) -> None:
        self._mods[mod_id].enabled = enabled
        self._save()

    def move(self, mod_id: str, step: int) -> None:
        order = self.list_mods()
        i = next(n for n, m in enumerate(order) if m.id == mod_id)
        j = min(max(i + step, 0), len(order) - 1)
        order.insert(j, order.pop(i))
        for n, m in enumerate(order, 1):
            m.load_order = n
        self._save()

    # -- applying mods -------------------------------------------------------

    def deploy(self, game: Path) -> int:
        """Copy enabled mods into the game folder. Later mods win. Returns the file count."""
        plan: dict[str, Path] = {}
        for mod in self.list_mods():
            if not mod.enabled:
                continue
            base = Path(mod.path)
            for f in base.rglob("*"):
                if f.is_file() and not f.is_symlink() and f.name != META:
                    plan[f.relative_to(base).as_posix()] = f
        if not plan:
            return 0

        backup = game / BACKUP
        replaced = [r for r in plan if (game / r).exists()]
        write_json(backup / "journal.json",
                   {"added": [r for r in plan if r not in set(replaced)], "replaced": replaced})
        for rel in replaced:
            kept = backup / "files" / rel
            kept.parent.mkdir(parents=True, exist_ok=True)
            (game / rel).rename(kept)
        for rel, src in plan.items():
            target = game / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        return len(plan)

    def restore(self, game: Path) -> None:
        """Undo deploy(). Does nothing when there is nothing to undo."""
        backup = game / BACKUP
        journal_file = backup / "journal.json"
        if not journal_file.exists():
            return
        journal = read_json(journal_file, {})
        if "replaced" not in journal:
            # Never delete the backup without knowing what it holds.
            raise OSError(f"The mod backup in {backup} is damaged. Verify the game's files, then delete that folder.")
        for rel in journal["added"]:
            target = game / rel
            target.unlink(missing_ok=True)
            for parent in target.parents:
                if parent == game:
                    break
                try:
                    parent.rmdir()      # only succeeds on folders the mod left empty
                except OSError:
                    break
        for rel in journal["replaced"]:
            kept = backup / "files" / rel
            if kept.exists():           # absent if the launch died before moving it
                kept.replace(game / rel)
        shutil.rmtree(backup)
