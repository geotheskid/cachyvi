"""Auto-updater — checks GitHub releases, downloads and applies AppImage updates."""

import os
import sys
import hashlib
import subprocess
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable
from packaging.version import Version

from .. import APP_VERSION

GITHUB_OWNER = "geotheskid"
GITHUB_REPO = "cachyvi"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
APPIMAGE_ASSET_NAME = "CachyVI-x86_64.AppImage"


class UpdateError(Exception):
    """An update problem worded for the user."""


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
    except (OSError, ValueError, KeyError):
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
) -> Path:
    """Download and verify the AppImage. Raises UpdateError with a readable reason."""
    if not release.appimage_url:
        raise UpdateError("This release has no AppImage yet. Try again in a few minutes.")
    if not release.sha256_url:
        raise UpdateError("This release has no checksum, so it can't be verified.")

    dest_dir = dest_dir or install_target().parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Same folder as the installed copy, so the final swap is one atomic rename.
    dest_file = dest_dir / f".{APPIMAGE_ASSET_NAME}.new"
    headers = {"User-Agent": f"CachyVI/{APP_VERSION}"}
    digest = hashlib.sha256()
    try:
        req = urllib.request.Request(release.sha256_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            expected = resp.read().decode().split()[0].lower()

        req = urllib.request.Request(release.appimage_url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp, open(dest_file, "wb") as f:
            total = int(resp.headers.get("Content-Length") or release.appimage_size or 0)
            done = 0
            while chunk := resp.read(1 << 18):
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if on_progress and total:
                    on_progress(done, total)
    except (OSError, IndexError) as e:
        dest_file.unlink(missing_ok=True)
        raise UpdateError(f"The download failed: {e}") from e

    if digest.hexdigest() != expected:
        dest_file.unlink(missing_ok=True)
        raise UpdateError("The download was damaged, so it wasn't installed. Try again.")
    dest_file.chmod(0o755)
    return dest_file


def install_target() -> Path:
    """The AppImage to replace: the running one, or ~/.local/bin for source installs."""
    running = os.environ.get("APPIMAGE")
    return Path(running) if running else Path.home() / ".local" / "bin" / APPIMAGE_ASSET_NAME


def git_checkout() -> Optional[Path]:
    """The repo folder when CachyVI runs from a git clone."""
    root = Path(__file__).resolve().parents[2]
    return root if not getattr(sys, "frozen", False) and (root / ".git").exists() else None


def update_checkout(root: Path) -> None:
    """Fast-forward a git clone. Never touches local edits."""
    try:
        r = subprocess.run(["git", "-C", str(root), "pull", "--ff-only"],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"Git couldn't update CachyVI: {e}") from e
    if r.returncode != 0:
        raise UpdateError("Git couldn't update CachyVI:\n" + (r.stderr or r.stdout).strip()[-600:])


def apply_appimage_update(new_appimage: Path) -> Path:
    """Swap in the new AppImage. A rename works even while the old one is running."""
    target = install_target()
    os.replace(new_appimage, target)
    return target


def restart(target: Optional[Path] = None) -> None:
    """Replace this process with the updated app."""
    if target:
        from ..core.engine import clean_environ
        # Without this the new PyInstaller app would reuse the old one's unpacked files.
        env = {**clean_environ(), "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        os.execve(str(target), [str(target), *sys.argv[1:]], env)
    os.execv(sys.executable, [sys.executable, *sys.argv])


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
