"""Find installed Proton builds."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Runner:
    name: str
    path: Path      # the folder that holds the `proton` script

    @property
    def script(self) -> Path:
        return self.path / "proton"


def steam_roots() -> list[Path]:
    home = Path.home()
    found: list[Path] = []
    for p in (home / ".local/share/Steam", home / ".steam/steam", home / ".steam/root",
              home / ".var/app/com.valvesoftware.Steam/data/Steam"):
        if p.is_dir() and p.resolve() not in found:
            found.append(p.resolve())
    return found


def steam_libraries() -> list[Path]:
    libs: list[Path] = []
    for root in steam_roots():
        paths = [root]
        try:
            text = (root / "steamapps/libraryfolders.vdf").read_text(errors="replace")
            paths += [Path(p) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
        libs += [p for p in paths if p.is_dir() and p not in libs]
    return libs


def _rank(name: str) -> tuple:
    low = name.lower()
    order = ("cachyos", "ge-proton", "tkg", "experimental", "hotfix")
    tier = next((i for i, key in enumerate(order) if key in low), len(order))
    # Compare versions as numbers, so GE-Proton10-9 sorts below GE-Proton10-25.
    # "Latest" has no number and beats any numbered build of its family.
    numbers = tuple(-int(n) for n in re.findall(r"\d+", low))
    return tier, 0 if "latest" in low else 1, numbers, low


def find_runners() -> list[Runner]:
    """Every usable Proton build, best first."""
    folders = [root / "compatibilitytools.d" for root in steam_roots()]
    folders += [Path("/usr/share/steam/compatibilitytools.d")]
    folders += [Path(p) for p in os.environ.get("STEAM_EXTRA_COMPAT_TOOLS_PATHS", "").split(":") if p]
    folders += [lib / "steamapps/common" for lib in steam_libraries()]

    found: dict[Path, Runner] = {}
    for folder in folders:
        try:
            children = list(folder.iterdir())
        except OSError:
            continue
        for child in children:
            if (child / "proton").is_file():
                found.setdefault(child.resolve(), Runner(child.name, child))
    return sorted(found.values(), key=lambda r: _rank(r.name))


def pick_runner(choice: str = "auto") -> Runner | None:
    runners = find_runners()
    return next((r for r in runners if r.name == choice), runners[0] if runners else None)


def umu_path() -> str | None:
    """umu-run starts Proton inside the Steam runtime, the way Steam does."""
    return shutil.which("umu-run")
