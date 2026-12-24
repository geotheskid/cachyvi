# CachyVI

A Proton game launcher for Linux PCs with NVIDIA graphics cards.

![CachyVI's home screen](docs/home.png)

Pick the `.exe` of a Windows game you own and press Play. CachyVI finds the best Proton on your system, sets up DLSS, HDR and the shader cache, and tells you in plain words if something goes wrong.

## What it does

- **Play:** starts games in the Steam runtime through [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher), or with Proton directly if umu isn't installed.
- **NVIDIA settings:** DLSS, newest DLSS model, Smooth Motion, ray tracing, HDR and shader cache size. Save them as profiles.
- **Mods:** copied in when you press Play, removed when the game closes. Your original files are always put back.
- **Performance:** real frame rates from your own sessions, recorded by MangoHud.
- **Saves:** automatic backups before you play, with one-click restore.
- **System:** live GPU readings and a check of everything you need, with install commands.
- **Remote Play:** shortcuts for streaming from your own Xbox or PlayStation.

## What it doesn't do

CachyVI runs Windows PC games. It can't run console builds, and it doesn't include or download any game. GTA VI has no PC version yet. If you own it on console, use Remote Play.

## Install

Download `CachyVI-x86_64.AppImage` from the [latest release](https://github.com/geotheskid/cachyvi/releases/latest), make it executable and open it. It updates itself.

On CachyOS, this installs everything it can use:

```sh
sudo pacman -S proton-cachyos umu-launcher mangohud gamemode vulkan-tools
```

### From source

```sh
git clone https://github.com/geotheskid/cachyvi.git
cd cachyvi
sudo pacman -S pyside6 python-psutil python-packaging
./scripts/install.sh
```

## Develop

```sh
pip install -r requirements.txt pytest
python -m pytest tests
```

To release, change `APP_VERSION` in `src/__init__.py` and push a matching tag, such as `v1.2.0`. GitHub tests it, builds the AppImage and publishes it.

## License

GPLv3. The Saira Condensed and Figtree fonts use the SIL Open Font License. CachyVI isn't connected to NVIDIA, Valve, Rockstar Games or CachyOS.
