"""Start a game under Proton and look after it until it exits.

No Qt in here: `Session.run()` blocks and reports through callbacks, so the GUI
runs it on a worker thread and the tests run it directly.
"""

from __future__ import annotations

import collections
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import psutil

from ..mods.manager import ModManager
from ..saves.manager import SaveManager
from ..utils.config import APP_VERSION, LOGS_DIR, PERF_DIR, SHADER_CACHE_DIR, Config
from . import history, preflight
from .runners import Runner, pick_runner, steam_roots, umu_path

KEEP_LOGS = 20
MISSING_DLL = re.compile(r"Library (\S+?) \(which is needed by", re.I)


@dataclass
class Outcome:
    ok: bool
    title: str
    detail: str = ""
    kind: str = ""               # "console" lets the GUI offer Remote Play
    exit_code: int | None = None
    seconds: int = 0
    log_file: Path | None = None
    tail: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Environment and command
# ---------------------------------------------------------------------------

def clean_environ() -> dict[str, str]:
    """The user's environment without the AppImage's own libraries.

    Proton is a Python script. Handing it our bundled Python and Qt paths
    makes it load the wrong libraries and die before Wine starts.
    """
    env = dict(os.environ)
    bundled = [p for p in (env.pop("APPDIR", ""), getattr(sys, "_MEIPASS", "")) if p]
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    for key in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "PATH",
                "XDG_DATA_DIRS", "GSETTINGS_SCHEMA_DIR"):
        original = env.pop(f"{key}_ORIG", None)
        value = original if original is not None else env.get(key)
        if value is None:
            continue
        kept = [p for p in value.split(":") if p and not any(p.startswith(b) for b in bundled)]
        if kept:
            env[key] = ":".join(kept)
        else:
            env.pop(key, None)
    return env


def _has_other_gpu() -> bool:
    vendors = set()
    for f in Path("/sys/class/drm").glob("card[0-9]/device/vendor"):
        try:
            vendors.add(f.read_text().strip())
        except OSError:
            pass
    return "0x10de" in vendors and len(vendors) > 1


def build_env(config: Config, runner: Runner, use_umu: bool, perf_dir: Path | None = None) -> dict[str, str]:
    """Environment for the game.

    Proton already ships and installs DXVK, VKD3D-Proton and NVAPI, so nothing
    here overrides DLLs or driver paths. Only settings that do something are set.
    """
    env = clean_environ()
    prefix = str(config.prefix)

    if use_umu:
        env.update(WINEPREFIX=prefix, PROTONPATH=str(runner.path), GAMEID="0", STORE="none",
                   PROTON_VERB="waitforexitandrun")
    else:
        roots = steam_roots()
        env.update(STEAM_COMPAT_DATA_PATH=prefix, SteamAppId="0", SteamGameId="0",
                   STEAM_COMPAT_CLIENT_INSTALL_PATH=str(roots[0] if roots else Path.home() / ".local/share/Steam"),
                   STEAM_COMPAT_INSTALL_PATH=str(config.get("game_path")))

    # Driver shader cache. SKIP_CLEANUP stops the driver from trimming it.
    env["__GL_SHADER_DISK_CACHE"] = "1"
    env["__GL_SHADER_DISK_CACHE_PATH"] = str(SHADER_CACHE_DIR)
    env["__GL_SHADER_DISK_CACHE_SIZE"] = str(int(config.get("nvidia.shader_cache_gb", 12)) * 1024 ** 3)
    env["__GL_SHADER_DISK_CACHE_SKIP_CLEANUP"] = "1"

    if _has_other_gpu():
        env["__NV_PRIME_RENDER_OFFLOAD"] = "1"
        env["__VK_LAYER_NV_optimus"] = "NVIDIA_only"
        env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"

    if config.get("nvidia.dlss"):
        env["PROTON_ENABLE_NVAPI"] = "1"
        if config.get("nvidia.dlss_latest"):
            env["PROTON_ENABLE_NGX_UPDATER"] = "1"
            for part in ("SR", "RR", "FG"):
                env[f"DXVK_NVAPI_DRS_NGX_DLSS_{part}_OVERRIDE"] = "on"
                env[f"DXVK_NVAPI_DRS_NGX_DLSS_{part}_OVERRIDE_RENDER_PRESET_SELECTION"] = "render_preset_latest"
        if config.get("nvidia.dlss_indicator"):
            env["DXVK_NVAPI_SET_NGX_DEBUG_OPTIONS"] = "DLSSIndicator=1024,DLSSGIndicator=2"
    else:
        env["PROTON_DISABLE_NVAPI"] = "1"
    if config.get("nvidia.smooth_motion"):
        env["NVPRESENT_ENABLE_SMOOTH_MOTION"] = "1"

    if not config.get("graphics.ray_tracing"):
        env["VKD3D_CONFIG"] = ",".join(filter(None, [env.get("VKD3D_CONFIG"), "nodxr"]))
    if config.get("graphics.wayland") or config.get("graphics.hdr"):
        env["PROTON_ENABLE_WAYLAND"] = "1"
    if config.get("graphics.hdr"):
        env["PROTON_ENABLE_HDR"] = "1"
        env["DXVK_HDR"] = "1"

    if uses_mangohud(config):
        opts = []
        limit = int(config.get("graphics.fps_limit") or 0)
        if limit:
            opts.append(f"fps_limit={limit}")
        if not config.get("graphics.overlay"):
            opts.append("no_display")
        if perf_dir:
            opts += [f"output_folder={perf_dir}", "autostart_log=1", "log_interval=100"]
        env["MANGOHUD"] = "1"
        env["MANGOHUD_CONFIG"] = ",".join(opts) or "read_cfg"

    if config.get("system.debug_log"):
        env.update(PROTON_LOG="1", PROTON_LOG_DIR=str(LOGS_DIR), WINEDEBUG="+timestamp,+pid,+seh,+loaddll")
    else:
        # Wine errors only. They cost nothing and are what a failed start needs.
        env.setdefault("WINEDEBUG", "fixme-all")
    return env


def uses_mangohud(config: Config) -> bool:
    wanted = (config.get("graphics.overlay") or config.get("graphics.fps_limit")
              or config.get("system.record_performance"))
    return bool(wanted and shutil.which("mangohud"))


def build_command(config: Config, runner: Runner, umu: str | None) -> list[str]:
    cmd: list[str] = []
    if config.get("system.gamemode") and shutil.which("gamemoderun"):
        cmd.append("gamemoderun")
    exe = str(config.executable)
    cmd += [umu, exe] if umu else [str(runner.script), "waitforexitandrun", exe]
    return cmd + shlex.split(config.get("launch_args") or "")


# ---------------------------------------------------------------------------
# Explaining failures
# ---------------------------------------------------------------------------

def explain(code: int, lines: list[str]) -> tuple[str, str]:
    """Turn an exit code and Wine's output into something a person can act on."""
    text = "\n".join(lines)
    low = text.lower()
    missing = sorted({m.group(1) for m in MISSING_DLL.finditer(text)}, key=str.lower)

    if missing or "c0000135" in low or code == 53:
        which = ", ".join(missing[:6]) if missing else "a library it needs"
        return ("The game is missing a file it needs",
                f"Windows couldn't find {which}. Verify the game's files in the store you bought it from, "
                "and install any redistributables that came with it.")
    if "no space left" in low:
        return "Your disk is full", "Free some space, then try again."
    if "permission denied" in low:
        return ("CachyVI isn't allowed to read something",
                "Check that your user owns the game folder. The log names the exact file.")
    if "vk_error_device_lost" in low or "device lost" in low:
        return ("The graphics driver reset",
                "Turn off any overclock and the frame generation options, then try again.")
    if "vk_error_out_of_device_memory" in low:
        return "The GPU ran out of memory", "Close other apps that use the GPU, or lower the texture quality."
    if "vk_error_incompatible_driver" in low or "failed to create vulkan instance" in low:
        return ("Vulkan isn't working",
                "Update the NVIDIA driver, including its 32-bit package, and restart.")
    if code < 0:
        return "The game was closed by the system", f"It was stopped by signal {-code}."
    return ("The game closed before it started",
            f"Proton exited with code {code}. Try another Proton version in Settings. "
            "If it still fails, turn on Detailed log and send the report.")


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------

class Session:
    """One run of the game, from the pre-launch checks to clean-up."""

    def __init__(self, config: Config, on_status: Callable[[str], None] = lambda s: None,
                 on_line: Callable[[str], None] = lambda s: None,
                 on_started: Callable[[], None] = lambda: None):
        self.config = config
        self._status, self._line, self._started = on_status, on_line, on_started
        self._proc: subprocess.Popen | None = None
        self._env: dict[str, str] = {}
        self._runner: Runner | None = None
        self._stop = threading.Event()

    def run(self) -> Outcome:
        exe = self.config.executable
        if exe is None:
            return Outcome(False, "No game chosen", "Choose the game's .exe first.")

        self._status("Checking the game")
        info = preflight.inspect(exe)
        if not info.ok:
            return Outcome(False, info.title, info.detail, kind=info.kind)

        self._runner = pick_runner(self.config.get("runner"))
        if self._runner is None:
            return Outcome(False, "Proton isn't installed",
                           "On CachyOS, run: sudo pacman -S proton-cachyos umu-launcher")
        umu = umu_path()

        mods = ModManager()
        try:
            mods.restore(exe.parent)      # finish the clean-up if the last run was cut short
            if self.config.get("system.backup_saves"):
                self._status("Backing up saves")
                SaveManager(self.config).snapshot("Before playing", automatic=True)
            if self.config.get("mods.enabled"):
                self._status("Adding mods")
                mods.deploy(exe.parent)
        except OSError as e:
            self._restore_mods(mods, exe.parent)
            return Outcome(False, "Couldn't prepare the game", str(e))

        try:
            return self._play(exe, umu)
        except OSError as e:
            return Outcome(False, "Proton wouldn't start", str(e))
        finally:
            self._restore_mods(mods, exe.parent)

    def _restore_mods(self, mods: ModManager, folder: Path) -> None:
        try:
            mods.restore(folder)
        except OSError as e:
            self._line(f"Couldn't remove mod files: {e}. CachyVI will try again on the next launch.")

    def _play(self, exe: Path, umu: str | None) -> Outcome:
        prefix = self.config.prefix
        first_run = not (prefix / "system.reg").exists()
        prefix.mkdir(parents=True, exist_ok=True)
        # Same layout umu uses, so installing umu later keeps this prefix and its saves.
        if not (prefix / "pfx").exists():
            (prefix / "pfx").symlink_to(prefix, target_is_directory=True)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        perf_dir = PERF_DIR / stamp if self.config.get("system.record_performance") else None
        if perf_dir and uses_mangohud(self.config):
            perf_dir.mkdir(parents=True, exist_ok=True)
        else:
            perf_dir = None

        cmd = build_command(self.config, self._runner, umu)
        self._env = build_env(self.config, self._runner, bool(umu), perf_dir)
        log_file = LOGS_DIR / f"cachyvi_{stamp}.log"
        tail: collections.deque[str] = collections.deque(maxlen=400)

        if self._stop.is_set():
            return Outcome(True, "Launch cancelled")
        self._status("Setting up Proton for the first time. This can take a few minutes"
                     if first_run else f"Starting {self._runner.name}")

        with open(log_file, "w", encoding="utf-8", errors="replace") as log:
            log.write(f"CachyVI {APP_VERSION}\nTime: {datetime.now().isoformat(timespec='seconds')}\n"
                      f"Proton: {self._runner.path}\nRuntime: {'umu' if umu else 'none'}\n"
                      f"Prefix: {prefix}\nCommand: {shlex.join(cmd)}\n{'-' * 60}\n")
            log.flush()
            self._proc = subprocess.Popen(cmd, cwd=exe.parent, env=self._env, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          start_new_session=True)

            def pump() -> None:
                for raw in iter(self._proc.stdout.readline, b""):
                    line = raw.decode("utf-8", "replace").rstrip()
                    tail.append(line)
                    log.write(line + "\n")
                    log.flush()
                    self._line(line)

            reader = threading.Thread(target=pump, daemon=True)
            reader.start()

            started_at: float | None = None
            while self._proc.poll() is None:
                if started_at is None and self._game_visible(exe.name):
                    started_at = time.monotonic()
                    self._status("Playing")
                    self._started()
                time.sleep(0.5)
            if self._stop.is_set():
                self._kill_wine()
            # A leftover Wine helper can hold the pipe open, so don't wait on it for ever.
            reader.join(timeout=3)
            if reader.is_alive():
                self._kill_wine()
                reader.join(timeout=5)

        code = self._proc.returncode
        seconds = int(time.monotonic() - started_at) if started_at else 0
        lines = list(tail)
        self._trim_logs()

        failed = code != 0 and not self._stop.is_set()
        if started_at is not None:
            history.record(self.config.game_id, self.config.game_name, self._runner.name, seconds, failed, perf_dir)
        elif perf_dir:
            shutil.rmtree(perf_dir, ignore_errors=True)

        if failed and seconds < 60:
            title, detail = explain(code, lines)
            return Outcome(False, title, detail, exit_code=code, seconds=seconds, log_file=log_file, tail=lines)
        if started_at is None and not self._stop.is_set():
            return Outcome(False, "The game never opened",
                           "Proton finished without an error, but no game process appeared. "
                           "Check that you chose the game itself and not an installer or crash reporter.",
                           exit_code=code, log_file=log_file, tail=lines)
        title = "Game closed unexpectedly" if failed else "Session ended"
        return Outcome(True, title, exit_code=code, seconds=seconds, log_file=log_file, tail=lines)

    def _game_visible(self, exe_name: str) -> bool:
        """True once Wine has a process named after the exe (Linux keeps 15 characters)."""
        wanted = exe_name[:15].lower()
        started = self._proc.pid
        for p in psutil.process_iter(["name", "pid", "create_time"]):
            if p.info["pid"] != started and (p.info["name"] or "").lower() == wanted:
                return True
        return False

    def _kill_wine(self) -> None:
        for sub in ("files", "dist"):
            server = self._runner.path / sub / "bin/wineserver"
            if server.exists():
                try:
                    subprocess.run([server, "-k"], env={**self._env, "WINEPREFIX": str(self.config.prefix)},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                return

    def stop(self) -> None:
        """Close the game: ask first, then force. Safe to call from any thread."""
        self._stop.set()
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return

        def escalate() -> None:
            for sig, wait in ((signal.SIGTERM, 8), (signal.SIGKILL, 5)):
                try:
                    os.killpg(proc.pid, sig)
                    proc.wait(wait)
                    return
                except ProcessLookupError:
                    return
                except subprocess.TimeoutExpired:
                    continue

        threading.Thread(target=escalate, daemon=True).start()

    @staticmethod
    def _trim_logs() -> None:
        for old in sorted(LOGS_DIR.glob("cachyvi_*.log"))[:-KEEP_LOGS]:
            old.unlink(missing_ok=True)
