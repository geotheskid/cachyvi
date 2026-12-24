# CachyVI

**The definitive GTA VI launcher for Linux — built for NVIDIA GPUs.**

CachyVI is an open-source Linux launcher and compatibility layer that runs your legal copy of GTA VI natively on NVIDIA hardware. Forked from the concepts behind PengVIn (AMD-only) and linux-native (nativ64), CachyVI is purpose-built for NVIDIA GPUs with full Vulkan, DLSS, and ray tracing support.

## Features

- **NVIDIA-First Vulkan Renderer** — Direct NVIDIA Vulkan ICD targeting, shader cache management, and driver-specific optimizations
- **DLSS 4 Integration** — Super Resolution, Ray Reconstruction, Frame Generation (DLSS-G), and Multi Frame Generation
- **Full Ray Tracing** — Hardware RT with NVIDIA-specific BVH acceleration and denoiser paths
- **Launcher GUI** — Modern dark-themed launcher with tabs for Play, Settings, Mods, Benchmarks, Hardware, Saves, and Texture Cache
- **Mod Support** — Load, toggle, and manage mods with per-mod settings and profiles
- **Benchmark Suite** — Run benchmarks with history tracking, comparison charts, and exportable reports
- **Hardware Inspector** — Full GPU/CPU info, Vulkan capabilities, memory, Resizable BAR detection
- **Texture Cache** — Configurable decompressed texture cache (up to 200GB) for faster load times
- **Save Manager** — Backup, restore, and browse save files with metadata
- **Profile System** — Multiple graphics/settings profiles with quick switching
- **Game Path Detection** — Auto-detect or manually set your GTA VI install location
- **CachyOS Optimized** — Tuned for CachyOS kernel and scheduler, works on any modern Linux distro

## Requirements

- x86-64 CPU with AVX2
- NVIDIA GPU (GTX 1000 series or newer, RTX recommended)
- NVIDIA proprietary driver 550+ (560+ for full RT)
- glibc 2.39+
- Vulkan 1.3+ capable system
- Python 3.11+ with PySide6
- Legal copy of GTA VI game files

## Quick Start

```bash
# Clone
git clone https://github.com/geotheskid/cachyvi.git
cd cachyvi

# Install dependencies
pip install -r requirements.txt

# Run
python -m cachyvi
```

## License

GPLv3 — See LICENSE for details.

## Credits

- Inspired by [PengVIn](https://git.gtahub.st/Panzanella/PengVIn) and [linux-native (nativ64)](https://git.gtahub.st/Panzanella/linux-native)
- NVIDIA Vulkan extensions and DLSS SDK
- The Linux gaming community
