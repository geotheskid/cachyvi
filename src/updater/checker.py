"""Auto-updater — checks GitHub releases, downloads and applies AppImage updates."""

import os
import sys
import stat
import shutil
import hashlib
import tempfile
import subprocess
import json
import urllib.request
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable
from packaging.version import Version

from .. import APP_VERSION

GITHUB_OWNER = "geotheskid"
GITHUB_REPO = "cachyvi"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
APPIMAGE_ASSET_NAME = "CachyVI-x86_64.AppImage"


@dataclass
class ReleaseInfo:
    tag: str
    version: str
    name: str
    body: str
    published_at: str
    appimage_url: str = ""
    appimage_size: int = 0
    sha256_url: str = ""
    prerelease: bool = False


def _fetch_json(url: str) -> dict | list:
    """Fetch JSON from GitHub API."""
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": f"CachyVI/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def check_for_update(include_prerelease: bool = False) -> Optional[ReleaseInfo]:
    """Check GitHub for a newer release. Returns ReleaseInfo if update available."""
    try:
        if include_prerelease:
            releases = _fetch_json(GITHUB_API)
            if not releases:
                return None
            release = releases[0]
        else:
            release = _fetch_json(f"{GITHUB_API}/latest")
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, KeyError):
        return None

    tag = release.get("tag_name", "")
    remote_version = tag.lstrip("v")

    try:
        if Version(remote_version) <= Version(APP_VERSION):
            return None
    except Exception:
        return None

    info = ReleaseInfo(
        tag=tag,
        version=remote_version,
        name=release.get("name", tag),
        body=release.get("body", ""),
        published_at=release.get("published_at", ""),
        prerelease=release.get("prerelease", False),
    )

    for asset in release.get("assets", []):
        asset_name = asset.get("name", "")
        if asset_name == APPIMAGE_ASSET_NAME:
            info.appimage_url = asset.get("browser_download_url", "")
            info.appimage_size = asset.get("size", 0)
        elif asset_name == f"{APPIMAGE_ASSET_NAME}.sha256":
            info.sha256_url = asset.get("browser_download_url", "")

    return info


def download_update(
    release: ReleaseInfo,
    dest_dir: Path = None,
    on_progress: Callable[[int, int], None] = None,
) -> Optional[Path]:
    """Download the AppImage from a release. Returns path to downloaded file."""
    if not release.appimage_url:
        return None

    if dest_dir is None:
        dest_dir = Path(tempfile.mkdtemp(prefix="cachyvi_update_"))
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest_file = dest_dir / APPIMAGE_ASSET_NAME

    try:
        req = urllib.request.Request(
            release.appimage_url,
            headers={"User-Agent": f"CachyVI/{APP_VERSION}"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            block_size = 65536

            with open(dest_file, "wb") as f:
                while True:
                    chunk = resp.read(block_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if on_progress and total > 0:
                        on_progress(downloaded, total)
    except (urllib.error.URLError, OSError):
        if dest_file.exists():
            dest_file.unlink()
        return None

    # Verify SHA-256 if available
    if release.sha256_url:
        try:
            req = urllib.request.Request(
                release.sha256_url,
                headers={"User-Agent": f"CachyVI/{APP_VERSION}"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                expected_hash = resp.read().decode().strip().split()[0].lower()

            actual_hash = hashlib.sha256(dest_file.read_bytes()).hexdigest().lower()
            if actual_hash != expected_hash:
                dest_file.unlink()
                return None
        except (urllib.error.URLError, OSError):
            pass  # No checksum verification — proceed anyway

    # Make executable
    dest_file.chmod(dest_file.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    return dest_file


def apply_appimage_update(new_appimage: Path, restart: bool = True) -> bool:
    """Replace the running AppImage with the new one and optionally restart."""
    current_appimage = os.environ.get("APPIMAGE")
    if not current_appimage:
        # Not running as AppImage — move to a standard location
        install_dir = Path.home() / ".local" / "bin"
        install_dir.mkdir(parents=True, exist_ok=True)
        target = install_dir / APPIMAGE_ASSET_NAME
        shutil.move(str(new_appimage), str(target))
        target.chmod(target.stat().st_mode | stat.S_IEXEC)

        if restart:
            os.execv(str(target), [str(target)] + sys.argv[1:])
        return True

    current_path = Path(current_appimage)
    backup_path = current_path.with_suffix(".bak")

    try:
        # Backup current
        if current_path.exists():
            shutil.copy2(str(current_path), str(backup_path))

        # Replace
        shutil.move(str(new_appimage), str(current_path))
        current_path.chmod(current_path.stat().st_mode | stat.S_IEXEC)

        # Remove backup on success
        if backup_path.exists():
            backup_path.unlink()

        if restart:
            os.execv(str(current_path), [str(current_path)] + sys.argv[1:])

        return True
    except OSError:
        # Restore backup
        if backup_path.exists() and not current_path.exists():
            shutil.move(str(backup_path), str(current_path))
        return False


def get_changelog(release: ReleaseInfo) -> str:
    """Format the release changelog for display."""
    lines = [
        f"CachyVI {release.version}",
        f"Released: {release.published_at[:10] if release.published_at else 'unknown'}",
        "",
    ]
    if release.body:
        lines.append(release.body)
    if release.appimage_size:
        size_mb = release.appimage_size / 1048576
        lines.append(f"\nDownload size: {size_mb:.1f} MB")
    return "\n".join(lines)
