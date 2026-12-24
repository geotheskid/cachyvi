"""Wine/Proton detection, prefix management, and NVIDIA-specific configuration."""

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class ProtonInstall:
    name: str
    path: Path
    version: str = ""
    is_proton: bool = True
    has_nvapi: bool = False
    has_vkd3d: bool = False
    has_dxvk: bool = False


@dataclass
class WinePrefix:
    path: Path
    arch: str = "win64"
    windows_version: str = ""
    has_dxvk: bool = False
    has_vkd3d: bool = False


def find_proton_installs() -> list[ProtonInstall]:
    """Find all Proton installations in common locations."""
    installs = []
    home = Path.home()

    search_dirs = [
        home / ".steam" / "steam" / "steamapps" / "common",
        home / ".local" / "share" / "Steam" / "steamapps" / "common",
        home / ".steam" / "root" / "steamapps" / "common",
        Path("/usr/share/steam/steamapps/common"),
    ]

    for steam_common in search_dirs:
        if not steam_common.exists():
            continue

        for entry in sorted(steam_common.iterdir()):
            if not entry.is_dir():
                continue
            name_lower = entry.name.lower()

            if "proton" in name_lower:
                proton_bin = entry / "proton"
                dist_bin = entry / "dist" / "bin" / "wine64"
                files_bin = entry / "files" / "bin" / "wine64"

                if proton_bin.exists() or dist_bin.exists() or files_bin.exists():
                    install = ProtonInstall(name=entry.name, path=entry, is_proton=True)

                    # Version from proton script or version file
                    version_file = entry / "version"
                    if version_file.exists():
                        install.version = version_file.read_text().strip().split("\n")[0]
                    else:
                        install.version = entry.name.replace("Proton ", "").replace("Proton-", "")

                    # NVAPI support (Proton 7.0+)
                    for subdir in ["dist", "files"]:
                        nvapi_path = entry / subdir / "lib64" / "wine" / "nvapi64.dll"
                        if nvapi_path.exists():
                            install.has_nvapi = True
                            break

                    # VKD3D-Proton
                    for subdir in ["dist", "files"]:
                        vkd3d_path = entry / subdir / "lib64" / "wine" / "d3d12.dll"
                        if vkd3d_path.exists():
                            install.has_vkd3d = True
                            break

                    # DXVK
                    for subdir in ["dist", "files"]:
                        dxvk_path = entry / subdir / "lib64" / "wine" / "dxgi.dll"
                        if dxvk_path.exists():
                            install.has_dxvk = True
                            break

                    installs.append(install)

    return installs


def find_wine_installs() -> list[ProtonInstall]:
    """Find system Wine installations."""
    installs = []
    wine_paths = [
        Path("/usr/bin/wine"),
        Path("/usr/bin/wine64"),
        Path("/opt/wine-staging/bin/wine64"),
        Path("/opt/wine-ge/bin/wine64"),
    ]

    for wine_bin in wine_paths:
        if wine_bin.exists():
            try:
                result = subprocess.run(
                    [str(wine_bin), "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                version = result.stdout.strip() if result.returncode == 0 else ""
            except (subprocess.TimeoutExpired, FileNotFoundError):
                version = ""

            installs.append(ProtonInstall(
                name=f"Wine ({wine_bin.parent.parent.name})",
                path=wine_bin.parent.parent,
                version=version,
                is_proton=False,
            ))

    return installs


def find_all_runners() -> list[ProtonInstall]:
    """Find all available Wine/Proton runners, sorted best-first."""
    runners = find_proton_installs() + find_wine_installs()

    def score(r: ProtonInstall) -> int:
        s = 0
        if r.is_proton:
            s += 100
        if r.has_nvapi:
            s += 50
        if r.has_vkd3d:
            s += 30
        if r.has_dxvk:
            s += 20
        # Prefer newer versions
        try:
            ver_num = float("".join(c for c in r.version.split("-")[0] if c.isdigit() or c == "."))
            s += int(ver_num * 10)
        except (ValueError, IndexError):
            pass
        return s

    runners.sort(key=score, reverse=True)
    return runners


def get_best_runner() -> Optional[ProtonInstall]:
    """Get the best available runner for GTA VI on NVIDIA."""
    runners = find_all_runners()
    if not runners:
        return None

    # Prefer Proton with NVAPI
    for r in runners:
        if r.is_proton and r.has_nvapi:
            return r

    # Fall back to any Proton
    for r in runners:
        if r.is_proton:
            return r

    # Last resort: Wine
    return runners[0] if runners else None


def create_prefix(prefix_path: Path, runner: ProtonInstall) -> WinePrefix:
    """Create a Wine prefix configured for GTA VI on NVIDIA."""
    prefix_path.mkdir(parents=True, exist_ok=True)

    env = {
        "WINEPREFIX": str(prefix_path),
        "WINEARCH": "win64",
        "WINEDLLOVERRIDES": "dxgi,d3d11,d3d12=n",
    }

    if runner.is_proton:
        wine_bin = None
        for subdir in ["dist", "files"]:
            candidate = runner.path / subdir / "bin" / "wine64"
            if candidate.exists():
                wine_bin = candidate
                break

        if wine_bin:
            try:
                subprocess.run(
                    [str(wine_bin), "wineboot", "--init"],
                    env={**os.environ, **env},
                    capture_output=True,
                    timeout=60,
                )
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

    return WinePrefix(
        path=prefix_path,
        arch="win64",
        has_dxvk=runner.has_dxvk,
        has_vkd3d=runner.has_vkd3d,
    )


def build_launch_command(
    runner: ProtonInstall,
    executable: Path,
    prefix: WinePrefix,
    args: list[str] = None,
) -> list[str]:
    """Build the full command line to launch GTA VI through the runner."""
    if runner.is_proton:
        proton_bin = runner.path / "proton"
        if proton_bin.exists():
            cmd = [str(proton_bin), "run", str(executable)]
        else:
            wine_bin = None
            for subdir in ["dist", "files"]:
                candidate = runner.path / subdir / "bin" / "wine64"
                if candidate.exists():
                    wine_bin = candidate
                    break
            cmd = [str(wine_bin or "wine64"), str(executable)]
    else:
        wine_bin = runner.path / "bin" / "wine64"
        if not wine_bin.exists():
            wine_bin = runner.path / "bin" / "wine"
        cmd = [str(wine_bin), str(executable)]

    if args:
        cmd.extend(args)

    return cmd


def build_prefix_env(runner: ProtonInstall, prefix: WinePrefix) -> dict[str, str]:
    """Build environment variables for the Wine/Proton prefix."""
    env = {
        "WINEPREFIX": str(prefix.path),
        "WINEARCH": prefix.arch,
        "WINE_LARGE_ADDRESS_AWARE": "1",
        "STAGING_SHARED_MEMORY": "1",
        "WINE_FULLSCREEN_FSR": "1",
    }

    if runner.is_proton:
        env["STEAM_COMPAT_DATA_PATH"] = str(prefix.path.parent)
        env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(runner.path.parent.parent.parent)

        if runner.has_nvapi:
            env["PROTON_ENABLE_NVAPI"] = "1"
            env["PROTON_ENABLE_NGX_UPDATER"] = "1"
            env["DXVK_ENABLE_NVAPI"] = "1"

        if runner.has_vkd3d:
            env["PROTON_ENABLE_VKD3D"] = "1"

    # DXVK overrides
    env["WINEDLLOVERRIDES"] = "dxgi,d3d11,d3d10core,d3d9=n;d3d12=n"

    return env
