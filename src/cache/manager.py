"""Texture and shader cache management with size limits and eviction."""

import os
import shutil
import hashlib
import json
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional

from ..utils.config import TEXTURE_CACHE_DIR, SHADER_CACHE_DIR


@dataclass
class CacheEntry:
    path: str
    size_bytes: int
    hash_sha256: str
    created: float
    last_accessed: float
    access_count: int = 0
    source: str = ""


class CacheManager:
    """Manages texture and shader cache directories with LRU eviction."""

    def __init__(self, cache_dir: Path, limit_gb: float = 200.0):
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._limit_bytes = int(limit_gb * 1073741824)
        self._manifest_path = cache_dir / ".cache_manifest.json"
        self._entries: dict[str, CacheEntry] = {}
        self._load_manifest()

    def _load_manifest(self):
        if self._manifest_path.exists():
            try:
                data = json.loads(self._manifest_path.read_text())
                for key, entry_data in data.items():
                    self._entries[key] = CacheEntry(**entry_data)
            except (json.JSONDecodeError, TypeError):
                self._entries = {}
                self._rebuild_manifest()

    def _save_manifest(self):
        data = {k: asdict(v) for k, v in self._entries.items()}
        self._manifest_path.write_text(json.dumps(data, indent=2))

    def _rebuild_manifest(self):
        """Rebuild manifest from files on disk."""
        self._entries.clear()
        for f in self._cache_dir.rglob("*"):
            if f.is_file() and f.name != ".cache_manifest.json":
                rel = str(f.relative_to(self._cache_dir))
                stat = f.stat()
                file_hash = hashlib.sha256(f.read_bytes()).hexdigest()
                self._entries[rel] = CacheEntry(
                    path=rel,
                    size_bytes=stat.st_size,
                    hash_sha256=file_hash,
                    created=stat.st_ctime,
                    last_accessed=stat.st_atime,
                    access_count=0,
                )
        self._save_manifest()

    def total_size_bytes(self) -> int:
        return sum(e.size_bytes for e in self._entries.values())

    def total_size_human(self) -> str:
        total = self.total_size_bytes()
        if total < 1024:
            return f"{total} B"
        elif total < 1048576:
            return f"{total / 1024:.1f} KB"
        elif total < 1073741824:
            return f"{total / 1048576:.1f} MB"
        return f"{total / 1073741824:.2f} GB"

    def entry_count(self) -> int:
        return len(self._entries)

    def add_file(self, source_path: Path, relative_dest: str, source_label: str = "") -> Optional[CacheEntry]:
        """Add a file to the cache, evicting old entries if over limit."""
        if not source_path.exists():
            return None

        file_size = source_path.stat().st_size

        while self.total_size_bytes() + file_size > self._limit_bytes and self._entries:
            self._evict_lru()

        dest = self._cache_dir / relative_dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, dest)

        file_hash = hashlib.sha256(dest.read_bytes()).hexdigest()
        now = time.time()
        entry = CacheEntry(
            path=relative_dest,
            size_bytes=file_size,
            hash_sha256=file_hash,
            created=now,
            last_accessed=now,
            access_count=1,
            source=source_label,
        )
        self._entries[relative_dest] = entry
        self._save_manifest()
        return entry

    def get(self, relative_path: str) -> Optional[Path]:
        """Get a cached file, updating access stats."""
        entry = self._entries.get(relative_path)
        if entry is None:
            return None

        full_path = self._cache_dir / relative_path
        if not full_path.exists():
            del self._entries[relative_path]
            self._save_manifest()
            return None

        entry.last_accessed = time.time()
        entry.access_count += 1
        self._save_manifest()
        return full_path

    def remove(self, relative_path: str) -> bool:
        entry = self._entries.pop(relative_path, None)
        if entry is None:
            return False

        full_path = self._cache_dir / relative_path
        if full_path.exists():
            full_path.unlink()
        self._save_manifest()
        return True

    def _evict_lru(self):
        """Evict the least recently used entry."""
        if not self._entries:
            return

        lru_key = min(self._entries, key=lambda k: self._entries[k].last_accessed)
        self.remove(lru_key)

    def clear(self):
        """Remove all cached files."""
        for f in self._cache_dir.rglob("*"):
            if f.is_file() and f.name != ".cache_manifest.json":
                f.unlink()
        for d in sorted(self._cache_dir.rglob("*"), reverse=True):
            if d.is_dir() and d != self._cache_dir:
                try:
                    d.rmdir()
                except OSError:
                    pass
        self._entries.clear()
        self._save_manifest()

    def verify_integrity(self) -> list[str]:
        """Verify cache integrity — returns list of corrupted entry paths."""
        corrupted = []
        for key, entry in list(self._entries.items()):
            full_path = self._cache_dir / key
            if not full_path.exists():
                corrupted.append(key)
                del self._entries[key]
                continue

            actual_hash = hashlib.sha256(full_path.read_bytes()).hexdigest()
            if actual_hash != entry.hash_sha256:
                corrupted.append(key)

        if corrupted:
            self._save_manifest()
        return corrupted

    def list_entries(self, sort_by: str = "last_accessed") -> list[CacheEntry]:
        entries = list(self._entries.values())
        if sort_by == "last_accessed":
            entries.sort(key=lambda e: e.last_accessed, reverse=True)
        elif sort_by == "size":
            entries.sort(key=lambda e: e.size_bytes, reverse=True)
        elif sort_by == "created":
            entries.sort(key=lambda e: e.created, reverse=True)
        elif sort_by == "access_count":
            entries.sort(key=lambda e: e.access_count, reverse=True)
        return entries


def create_texture_cache(limit_gb: float = 200.0) -> CacheManager:
    return CacheManager(TEXTURE_CACHE_DIR, limit_gb)


def create_shader_cache(limit_gb: float = 10.0) -> CacheManager:
    return CacheManager(SHADER_CACHE_DIR, limit_gb)
