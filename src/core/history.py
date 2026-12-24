"""Play history, with frame rates measured by MangoHud."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from ..utils.config import DATA_DIR, read_json, write_json

HISTORY_FILE = DATA_DIR / "history.json"
MAX_POINTS = 240


def parse_mangohud(folder: Path) -> dict | None:
    """Average, 1% low and an fps curve from MangoHud's CSV, or None."""
    logs = [p for p in folder.glob("*.csv") if not p.name.endswith("_summary.csv")]
    if not logs:
        return None
    fps: list[float] = []
    try:
        with open(max(logs, key=lambda p: p.stat().st_size), newline="", errors="replace") as f:
            column = None
            for row in csv.reader(f):
                if column is None:
                    if "fps" in row and "frametime" in row:
                        column = row.index("fps")
                    continue
                try:
                    value = float(row[column])
                except (ValueError, IndexError):
                    continue
                if value > 0:
                    fps.append(value)
    except OSError:
        return None
    if len(fps) < 20:
        return None
    # Averaging frame times, not fps, so fast frames don't hide slow ones.
    worst = sorted(fps)[:max(1, len(fps) // 100)]
    step = max(1, len(fps) // MAX_POINTS)
    curve = [round(sum(c) / len(c), 1) for c in (fps[i:i + step] for i in range(0, len(fps), step))]
    return {"avg": round(len(fps) / sum(1 / v for v in fps), 1),
            "low": round(len(worst) / sum(1 / v for v in worst), 1),
            "curve": curve}


def load() -> list[dict]:
    """Newest first."""
    return read_json(HISTORY_FILE, [])


def record(game_id: str, game: str, runner: str, seconds: int, crashed: bool, perf_dir: Path | None) -> dict:
    entry = {"id": game_id, "game": game, "runner": runner, "seconds": seconds, "crashed": crashed,
             "ended": datetime.now().isoformat(timespec="seconds"),
             "perf": parse_mangohud(perf_dir) if perf_dir else None}
    write_json(HISTORY_FILE, [entry, *load()][:500])
    return entry


def clear() -> None:
    write_json(HISTORY_FILE, [])


def total_seconds() -> int:
    return sum(e.get("seconds", 0) for e in load())


def pretty_time(seconds: int) -> str:
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min" if minutes else f"{seconds} s"
