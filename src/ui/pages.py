"""Settings, Mods, Performance, Saves and System."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLineEdit, QVBoxLayout,
                               QWidget)

from ..core import history
from ..core.runners import find_runners
from ..hardware import nvidia
from ..mods.manager import ModManager
from ..saves.manager import SaveManager, Snapshot
from ..utils.config import DATA_DIR, LOGS_DIR, PERF_DIR, SHADER_CACHE_DIR, Config
from . import theme
from .widgets import Chart, Combo, Page, Rows, Spin, Switch, button, clear_layout, confirm, label, notify, run_async


def pretty_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def pretty_date(d: datetime) -> str:
    days = (datetime.now().date() - d.date()).days
    day = {0: "Today", 1: "Yesterday"}.get(days, f"{d:%b} {d.day}, {d.year}")
    return f"{day} at {d:%H:%M}"


def count_files(n: int) -> str:
    return "1 file" if n == 1 else f"{n} files"


def open_folder(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# ---------------------------------------------------------------------------

class SettingsPage(Page):
    def __init__(self, config: Config):
        super().__init__("Settings", "Changes save as you make them and apply the next time you press Play.")
        self._config = config
        self._holder = QVBoxLayout()
        self._holder.setSpacing(12)
        self.body.addLayout(self._holder)
        self.body.addStretch(1)
        self.rebuild()

    def rebuild(self) -> None:
        clear_layout(self._holder)
        c = self._config

        self._heading("Profile")
        rows = self._rows()
        combo = Combo()
        combo.addItem("Not saved", "")
        for name in c.list_profiles():
            combo.addItem(name.replace("-", " ").capitalize(), name)
        combo.setCurrentIndex(max(0, combo.findData(c.get("active_profile"))))
        combo.activated.connect(lambda _: self._load_profile(combo.currentData()))
        controls = [combo, button("Save as", self._save_profile)]
        if c.get("active_profile"):
            controls.append(button("", self._delete_profile, "iconOnly", "trash", "Delete this profile"))
        rows.add("Graphics profile", "Everything below except the game options.", *controls)

        self._heading("Game")
        rows = self._rows()
        name = self._text("game_name", "The game's title")
        rows.add("Name", "Shown on Home.", name, stretch=True)
        args = self._text("launch_args", "None")
        rows.add("Launch options", "Added to the end of the game's command.", args, stretch=True)
        runner = Combo()
        runner.addItem("Best available", "auto")
        for r in find_runners():
            runner.addItem(r.name, r.name)
        runner.setCurrentIndex(max(0, runner.findData(c.get("runner"))))
        runner.activated.connect(lambda _: c.set("runner", runner.currentData()))
        rows.add("Proton version", "Try another one if a game won't start.", runner)

        hud = bool(shutil.which("mangohud"))
        needs = "" if hud else " Needs MangoHud, which isn't installed."
        self._heading("Picture")
        rows = self._rows()
        limit = Spin()
        limit.setRange(0, 480)
        limit.setSpecialValueText("No limit")
        limit.setSuffix(" fps")
        limit.setValue(int(c.get("graphics.fps_limit") or 0))
        limit.valueChanged.connect(lambda v: self._set("graphics.fps_limit", v))
        limit.setEnabled(hud)
        rows.add("Frame limit", "A few fps under your monitor's refresh rate feels smoothest with VRR." + needs, limit)
        self._switch(rows, "graphics.overlay", "Performance overlay",
                     "Shows fps, frame times and temperatures in game." + needs, hud)
        self._switch(rows, "graphics.ray_tracing", "Ray tracing", "Off hides ray tracing from the game completely.")
        self._switch(rows, "graphics.hdr", "HDR", "Needs an HDR monitor and a Wayland desktop with HDR on.")
        self._switch(rows, "graphics.wayland", "Native Wayland window",
                     "Lower latency on Wayland. Turn it off if the mouse misbehaves.")

        self._heading("NVIDIA")
        rows = self._rows()
        self._switch(rows, "nvidia.dlss", "DLSS", "Lets games find DLSS and Reflex. Choose the quality in the game.")
        self._switch(rows, "nvidia.dlss_latest", "Use the newest DLSS model",
                     "Replaces the older model a game shipped with.")
        self._switch(rows, "nvidia.smooth_motion", "Smooth Motion",
                     "Generates frames in games without DLSS Frame Generation. RTX 40 and 50 only.")
        self._switch(rows, "nvidia.dlss_indicator", "Show DLSS details in game", "A small label that proves DLSS is on.")
        cache = Spin()
        cache.setRange(1, 100)
        cache.setSuffix(" GB")
        cache.setValue(int(c.get("nvidia.shader_cache_gb", 12)))
        cache.valueChanged.connect(lambda v: self._set("nvidia.shader_cache_gb", v))
        rows.add("Shader cache size", "More room means less stutter when you come back to a game.", cache)

        self._heading("While you play")
        rows = self._rows()
        self._switch(rows, "system.gamemode", "GameMode", "Keeps the CPU at full speed."
                     + ("" if shutil.which("gamemoderun") else " Not installed."), bool(shutil.which("gamemoderun")))
        self._switch(rows, "system.record_performance", "Record frame rates",
                     "Fills the Performance page." + needs, hud)
        self._switch(rows, "system.backup_saves", "Back up saves before playing",
                     "Only when they changed. Keeps the last 10.")
        self._switch(rows, "system.debug_log", "Detailed log",
                     "For tracking down a crash. Slows games down, so leave it off otherwise.")

    def _heading(self, text: str) -> None:
        self._holder.addSpacing(12)
        self._holder.addWidget(label(text, "section"))

    def _rows(self) -> Rows:
        rows = Rows()
        self._holder.addWidget(rows)
        return rows

    def _set(self, key: str, value) -> None:
        self._config.set(key, value)

    def _switch(self, rows: Rows, key: str, title: str, detail: str, enabled: bool = True) -> None:
        s = Switch(bool(self._config.get(key)), title)
        s.setEnabled(enabled)
        s.toggled.connect(lambda on: self._set(key, on))
        rows.add(title, detail, s)

    def _text(self, key: str, hint: str) -> QLineEdit:
        edit = QLineEdit(str(self._config.get(key) or ""))
        edit.setPlaceholderText(hint)
        edit.editingFinished.connect(lambda: self._set(key, edit.text().strip()))
        return edit

    def _load_profile(self, name: str) -> None:
        if name:
            self._config.load_profile(name)
        else:
            self._config.set("active_profile", "")
        QTimer.singleShot(0, self.rebuild)

    def _save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name")
        if ok and name.strip():
            self._config.save_profile(name)
            self.rebuild()

    def _delete_profile(self) -> None:
        self._config.delete_profile(self._config.get("active_profile"))
        QTimer.singleShot(0, self.rebuild)


# ---------------------------------------------------------------------------

class ModsPage(Page):
    def __init__(self, config: Config):
        super().__init__("Mods", "Mods are copied into the game when you press Play and taken out when it closes, "
                                 "so your install stays clean. When two mods change the same file, the lower one wins.")
        self._config, self._mods = config, ModManager()
        bar = QHBoxLayout()
        bar.addWidget(button("Add .zip", self._add_zip))
        bar.addWidget(button("Add folder", self._add_folder))
        bar.addStretch(1)
        bar.addWidget(label("Use mods", "muted"))
        master = Switch(bool(config.get("mods.enabled")), "Use mods")
        master.toggled.connect(lambda on: config.set("mods.enabled", on))
        bar.addWidget(master)
        self.body.addLayout(bar)
        self._rows = Rows()
        self.body.addWidget(self._rows)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        self._rows.clear()
        mods = self._mods.list_mods()
        if not mods:
            self._rows.add("No mods yet", "Add a mod whose folders match the game's own folders.")
        for i, m in enumerate(mods):
            up = button("", lambda m=m: self._move(m.id, -1), "iconOnly", "up", f"Move {m.name} up")
            down = button("", lambda m=m: self._move(m.id, 1), "iconOnly", "down", f"Move {m.name} down")
            up.setEnabled(i > 0)
            down.setEnabled(i < len(mods) - 1)
            on = Switch(m.enabled, m.name)
            on.toggled.connect(lambda v, m=m: self._mods.set_enabled(m.id, v))
            by = ", ".join(filter(None, (f"Version {m.version}" if m.version else "",
                                         f"by {m.author}" if m.author else "")))
            self._rows.add(m.name, "\n".join(filter(None, (m.description, by))), up, down,
                           button("", lambda m=m: self._remove(m), "iconOnly", "trash", f"Remove {m.name}"), on)

    def _add_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a mod", str(Path.home() / "Downloads"), "Zip files (*.zip)")
        self._install(path)

    def _add_folder(self) -> None:
        self._install(QFileDialog.getExistingDirectory(self, "Choose a mod folder", str(Path.home() / "Downloads")))

    def _install(self, path: str) -> None:
        if path:
            run_async(lambda: self._mods.install(Path(path)), lambda _: self.refresh(),
                      lambda e: notify(self, "That mod wasn't added", e))

    def _move(self, mod_id: str, step: int) -> None:
        self._mods.move(mod_id, step)
        QTimer.singleShot(0, self.refresh)

    def _remove(self, m) -> None:
        if confirm(self, f"Remove {m.name}?", "This deletes CachyVI's copy of the mod.", "Remove"):
            self._mods.remove(m.id)
            self.refresh()


# ---------------------------------------------------------------------------

class PerformancePage(Page):
    def __init__(self, config: Config):
        super().__init__("Performance", "Real frame rates from your own sessions, recorded by MangoHud.")
        self._config, self._picked = config, 0
        box = QFrame(objectName="panel")
        v = QVBoxLayout(box)
        v.setContentsMargins(18, 16, 18, 14)
        self._caption = label("", "rowTitle")
        self._numbers = label("", "muted")
        self._chart = Chart(height=210)
        v.addWidget(self._caption)
        v.addWidget(self._numbers)
        v.addSpacing(6)
        v.addWidget(self._chart)
        self.body.addWidget(box)
        self.section("Sessions")
        self._rows = Rows()
        self.body.addWidget(self._rows)
        self._clear = button("Clear history", self._on_clear, "quiet")
        row = QHBoxLayout()
        row.addWidget(self._clear)
        row.addStretch(1)
        self.body.addLayout(row)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        entries = history.load()[:50]
        self._rows.clear()
        self._clear.setVisible(bool(entries))
        if not entries:
            self._rows.add("Nothing played yet", "Your sessions appear here once you've played.")
        best = next((e for e in entries if e.get("perf")), None)
        self._show(best)
        for e in entries:
            when = pretty_date(datetime.fromisoformat(e["ended"]))
            detail = f"{when}, {history.pretty_time(e['seconds'])}, {e['runner']}"
            if e.get("crashed"):
                detail += ", closed unexpectedly"
            controls = []
            if e.get("perf"):
                controls = [label(f"{e['perf']['avg']:.0f} fps", "rowTitle"),
                            button("Show", lambda e=e: self._show(e), "quiet")]
            self._rows.add(e["game"], detail, *controls)

    def _show(self, entry: dict | None) -> None:
        if entry is None:
            self._caption.setText("No recording yet")
            self._numbers.setText("Play with Record frame rates turned on in Settings. That needs MangoHud.")
            self._chart.set_values([])
            self._chart.hide()
            return
        perf = entry["perf"]
        self._caption.setText(f"{entry['game']}, {pretty_date(datetime.fromisoformat(entry['ended']))}")
        self._numbers.setText(f"{perf['avg']:.0f} fps average, {perf['low']:.0f} fps 1% low")
        self._chart.set_values(perf["curve"])
        self._chart.show()

    def _on_clear(self) -> None:
        if confirm(self, "Clear history?", "This deletes your play time and recordings. It can't be undone.", "Clear"):
            history.clear()
            shutil.rmtree(PERF_DIR, ignore_errors=True)
            self.refresh()


# ---------------------------------------------------------------------------

class SavesPage(Page):
    def __init__(self, config: Config):
        super().__init__("Saves", "A backup is a copy of the whole save folder. Restoring backs up your current "
                                  "saves first, so you can always go back.")
        self._config = config
        self._where = Rows()
        self.body.addWidget(self._where)
        self.section("Backups")
        self._rows = Rows()
        self.body.addWidget(self._rows)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        saves = SaveManager(self._config)
        folder, files = saves.folder, saves.files()
        self._where.clear()
        backup = button("Back up now", self._backup)
        backup.setEnabled(bool(files))
        choose = button("Choose folder", self._choose, "quiet")
        if folder:
            size = sum(f.stat().st_size for f in files)
            self._where.add(str(folder).replace(str(Path.home()), "~"),
                            f"{count_files(len(files))}, {pretty_size(size)}", choose, backup)
        else:
            self._where.add("Save folder not found yet",
                            "It usually appears after you save in the game. You can also choose it yourself.", choose)
        self._rows.clear()
        snaps = saves.snapshots()
        if not snaps:
            self._rows.add("No backups yet", "CachyVI makes one before each session when your saves have changed.")
        for s in snaps:
            self._rows.add(s.label, f"{pretty_date(s.created)}, {count_files(s.files)}, {pretty_size(s.size)}",
                           button("Restore", lambda s=s: self._restore(s)),
                           button("", lambda s=s: self._delete(s), "iconOnly", "trash", "Delete this backup"))

    def _choose(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose the save folder", str(self._config.prefix / "drive_c"))
        if path:
            self._config.set("saves_path", path)
            self.refresh()

    def _run(self, fn, title: str) -> None:
        run_async(fn, lambda _: self.refresh(), lambda e: (self.refresh(), notify(self, title, e)))

    def _backup(self) -> None:
        self._run(lambda: SaveManager(self._config).snapshot("Manual backup"), "The backup failed")

    def _restore(self, snap: Snapshot) -> None:
        if confirm(self, "Restore this backup?",
                   f"Your saves go back to {pretty_date(snap.created)}. The current ones are backed up first.",
                   "Restore"):
            self._run(lambda: SaveManager(self._config).restore(snap), "The restore failed")

    def _delete(self, snap: Snapshot) -> None:
        if confirm(self, "Delete this backup?", "It can't be recovered.", "Delete"):
            SaveManager.delete(snap)
            self.refresh()


# ---------------------------------------------------------------------------

class SystemPage(Page):
    gpu_found = Signal(object)

    def __init__(self, config: Config):
        super().__init__("System")
        self._config, self._gpu = config, None
        self._load: list[float] = []

        box = QFrame(objectName="panel")
        v = QVBoxLayout(box)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(2)
        self._gpu_name = label("Looking for your GPU", "section")
        self._gpu_detail = label("", "small", wrap=True)
        v.addWidget(self._gpu_name)
        v.addWidget(self._gpu_detail)
        self._live = QWidget()
        live = QVBoxLayout(self._live)
        live.setContentsMargins(0, 12, 0, 0)
        grid = QGridLayout()
        self._figures = {}
        for i, name in enumerate(("Load", "Memory", "Temperature", "Power", "Clock", "Fan")):
            self._figures[name] = label("–", "figure")
            grid.addWidget(self._figures[name], 0, i)
            grid.addWidget(label(name, "small"), 1, i)
        live.addLayout(grid)
        live.addSpacing(8)
        self._chart = Chart(height=120, unit="%")
        live.addWidget(self._chart)
        v.addWidget(self._live)
        self._live.hide()
        self.body.addWidget(box)

        self.section("Ready to play")
        self._checks = Rows()
        self._checks.add("Checking", "")
        self.body.addWidget(self._checks)

        self.section("Storage")
        self._storage = Rows()
        self.body.addWidget(self._storage)

        self.section("Computer")
        info = Rows()
        for k, val in nvidia.system_info():
            info.add(k, "", label(val, "muted"))
        self.body.addWidget(info)
        self.body.addStretch(1)

        self._timer = QTimer(self, interval=1500)
        self._timer.timeout.connect(self._poll)
        self._polling = False
        self.detect()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._measure()
        if self._gpu:
            self._timer.start()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self._timer.stop()          # no nvidia-smi calls while nobody is looking

    def detect(self) -> None:
        def work():
            gpu = nvidia.detect()
            return gpu, nvidia.checks(gpu)
        run_async(work, self._on_detected)

    def _on_detected(self, result) -> None:
        self._gpu, checks = result
        gpu = self._gpu
        if gpu:
            self._gpu_name.setText(gpu.name)
            bar = {True: "Resizable BAR on", False: "Resizable BAR off", None: ""}[gpu.rebar]
            self._gpu_detail.setText(", ".join(filter(None, (
                gpu.architecture, f"{gpu.vram_mb / 1024:.0f} GB", f"PCIe {gpu.pcie}", f"driver {gpu.driver}", bar))))
            self._live.show()
            if self.isVisible():
                self._timer.start()
                self._poll()
        else:
            self._gpu_name.setText("No NVIDIA GPU found")
            self._gpu_detail.setText("CachyVI is built for NVIDIA cards. If you have one, install its driver below.")
        self._checks.clear()
        for c in checks:
            controls = [label("Ready" if c.ok else "Missing" if c.required else "Optional", "rowTitle")]
            controls[0].setStyleSheet(
                f"color: {theme.MINT if c.ok else theme.ROSE if c.required else theme.AMBER};")
            if not c.ok:
                copy = button("Copy install command", lambda c=c: QGuiApplication.clipboard().setText(c.fix), "quiet",
                              tip=c.fix)
                controls.insert(0, copy)
            self._checks.add(c.name, c.detail, *controls)
        again = button("Check again", self.detect, "quiet")
        self._checks.add("", "", again)
        self.gpu_found.emit(gpu)

    def _poll(self) -> None:
        if self._polling:
            return
        self._polling = True
        run_async(nvidia.read, self._on_reading, lambda _: setattr(self, "_polling", False))

    def _on_reading(self, r) -> None:
        self._polling = False
        if r is None:
            return
        for name, text in (("Load", f"{r.load}%"), ("Memory", f"{r.vram_mb / 1024:.1f} GB"),
                           ("Temperature", f"{r.temperature} °C"), ("Power", f"{r.power} W"),
                           ("Clock", f"{r.clock} MHz"), ("Fan", f"{r.fan}%")):
            self._figures[name].setText(text)
        self._load = [*self._load, r.load][-60:]
        self._chart.set_values(self._load, top=100)

    # -- storage -------------------------------------------------------------

    def _places(self) -> list[tuple[str, str, Path, str]]:
        return [
            ("Shader cache", "Rebuilt while you play. Clearing it causes stutter for a while.", SHADER_CACHE_DIR, "Clear"),
            ("Proton folder for this game", "Resetting it fixes a broken setup. It can contain your saves.",
             self._config.prefix, "Reset"),
            ("Logs", "The last 20 launches.", LOGS_DIR, "Clear"),
            ("Old Proton folder", "Left over from CachyVI 1.0. It isn't used any more.",
             DATA_DIR / "proton_prefix", "Delete"),
        ]

    def _measure(self) -> None:
        def size(folder: Path) -> int:
            total = 0
            for root, _, names in folder.walk():        # doesn't follow links
                for n in names:
                    try:
                        total += (root / n).lstat().st_size
                    except OSError:
                        pass
            return total
        run_async(lambda: [(p, size(p[2])) for p in self._places() if p[2].exists()], self._on_measured)

    def _on_measured(self, places) -> None:
        self._storage.clear()
        places = [p for p in places if p[1] > 0]
        if not places:
            self._storage.add("Nothing stored yet", "Caches, logs and Proton folders show up here.")
        for (title, detail, path, verb), size in places:
            act = button(verb, lambda t=title, p=path, v=verb: self._wipe(t, p, v))
            self._storage.add(title, detail, label(pretty_size(size), "muted"),
                              button("", lambda p=path: open_folder(p), "iconOnly", "folder", f"Open {title.lower()}"), act)

    def _wipe(self, title: str, path: Path, verb: str) -> None:
        extra = ""
        if path == self._config.prefix:
            extra = " Your saves are backed up first if CachyVI knows where they are."
        if not confirm(self, f"{verb} {title[0].lower() + title[1:]}?", f"This deletes {path}.{extra}", verb):
            return

        def work():
            if path == self._config.prefix:
                SaveManager(self._config).snapshot("Before reset")
            shutil.rmtree(path)
            if path in (SHADER_CACHE_DIR, LOGS_DIR):
                path.mkdir(parents=True)
        run_async(work, lambda _: self._measure(),
                  lambda e: (self._measure(), notify(self, "Some files couldn't be deleted", e)))
