"""Benchmark runner with history tracking and comparison."""

import json
import time
import os
import subprocess
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional

from ..utils.config import BENCHMARK_DIR, Config
from ..hardware.nvidia import detect_gpu, NvidiaGPUInfo


@dataclass
class BenchmarkResult:
    """Single benchmark run result."""
    id: str = ""
    timestamp: str = ""
    gpu_name: str = ""
    driver_version: str = ""
    resolution: str = ""
    settings_profile: str = ""
    dlss_mode: str = ""
    ray_tracing: bool = False
    duration_seconds: float = 0.0
    avg_fps: float = 0.0
    min_fps: float = 0.0
    max_fps: float = 0.0
    p1_fps: float = 0.0
    p01_fps: float = 0.0
    avg_frametime_ms: float = 0.0
    max_frametime_ms: float = 0.0
    vram_peak_mb: int = 0
    gpu_temp_max_c: int = 0
    power_draw_avg_w: float = 0.0
    notes: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = f"bench_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat()


class BenchmarkHistory:
    """Persistent benchmark history with comparison."""

    def __init__(self):
        self._history_file = BENCHMARK_DIR / "history.json"
        self._results: list[BenchmarkResult] = []
        self._load()

    def _load(self):
        if self._history_file.exists():
            with open(self._history_file, "r") as f:
                data = json.load(f)
            self._results = [BenchmarkResult(**entry) for entry in data]

    def _save(self):
        BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)
        with open(self._history_file, "w") as f:
            json.dump([asdict(r) for r in self._results], f, indent=2)

    def add(self, result: BenchmarkResult):
        self._results.append(result)
        self._save()

    @property
    def results(self) -> list[BenchmarkResult]:
        return list(self._results)

    def get_latest(self, count: int = 10) -> list[BenchmarkResult]:
        return self._results[-count:]

    def compare(self, id_a: str, id_b: str) -> Optional[dict]:
        """Compare two benchmark runs."""
        a = next((r for r in self._results if r.id == id_a), None)
        b = next((r for r in self._results if r.id == id_b), None)
        if not a or not b:
            return None

        def pct_diff(va, vb):
            if vb == 0:
                return 0.0
            return ((va - vb) / vb) * 100

        return {
            "a": asdict(a),
            "b": asdict(b),
            "diff": {
                "avg_fps": pct_diff(a.avg_fps, b.avg_fps),
                "min_fps": pct_diff(a.min_fps, b.min_fps),
                "p1_fps": pct_diff(a.p1_fps, b.p1_fps),
                "avg_frametime_ms": pct_diff(a.avg_frametime_ms, b.avg_frametime_ms),
                "vram_peak_mb": a.vram_peak_mb - b.vram_peak_mb,
            },
        }

    def clear(self):
        self._results.clear()
        self._save()

    def delete(self, bench_id: str):
        self._results = [r for r in self._results if r.id != bench_id]
        self._save()

    def export_csv(self, path: Path):
        """Export history to CSV."""
        if not self._results:
            return
        fields = list(asdict(self._results[0]).keys())
        with open(path, "w") as f:
            f.write(",".join(fields) + "\n")
            for r in self._results:
                d = asdict(r)
                f.write(",".join(str(d[k]) for k in fields) + "\n")


def run_synthetic_benchmark(config: Config, duration: int = 30) -> BenchmarkResult:
    """Run a synthetic GPU stress benchmark using vulkan-tools or glmark2."""
    gpu = detect_gpu()
    result = BenchmarkResult(
        gpu_name=gpu.name,
        driver_version=gpu.driver_version,
        resolution=config.get("display.resolution", "native"),
        settings_profile=config.get("active_profile", "default"),
        dlss_mode=config.get("dlss.quality_mode", "off") if config.get("dlss.enabled") else "off",
        ray_tracing=config.get("ray_tracing.enabled", False),
        duration_seconds=duration,
        notes="Synthetic benchmark (vulkan stress test)",
    )

    try:
        start = time.monotonic()
        proc = subprocess.run(
            ["vkcube", "--c", str(duration * 60)],
            capture_output=True, text=True, timeout=duration + 10
        )
        elapsed = time.monotonic() - start
        result.duration_seconds = elapsed
    except (FileNotFoundError, subprocess.TimeoutExpired):
        result.notes += " — vkcube not available, recorded hardware snapshot only"

    result.vram_peak_mb = gpu.vram_used_mb
    result.gpu_temp_max_c = gpu.temperature_c
    result.power_draw_avg_w = gpu.power_draw_w

    return result
