"""Home: pick a game, play it, and see what happened."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget)

from ..core import history, preflight
from ..core.engine import Outcome, Session, clean_environ
from ..core.runners import steam_libraries
from ..utils.config import Config
from .hero import Hero
from .theme import display_font
from .widgets import PlayButton, button, label

XBOX_REMOTE = "https://play.xbox.com/remoteplay"
CHIAKI_ID = "io.github.streetpea.Chiaki4deck"


class SessionThread(QThread):
    status = Signal(str)
    line = Signal(str)
    playing = Signal()
    ended = Signal(object)

    def __init__(self, config: Config, parent: QObject):
        super().__init__(parent)
        self.session = Session(config, self.status.emit, self.line.emit, self.playing.emit)

    def run(self) -> None:
        try:
            outcome = self.session.run()
        except Exception as e:  # noqa: BLE001  never leave the button stuck on "Starting"
            outcome = Outcome(False, "CachyVI hit an error", f"{type(e).__name__}: {e}")
        self.ended.emit(outcome)


class HomePage(QWidget):
    session_ended = Signal()
    game_changed = Signal()

    def __init__(self, config: Config):
        super().__init__()
        self._config = config
        self._thread: SessionThread | None = None
        self._outcome: Outcome | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hero = Hero()
        h = QVBoxLayout(hero)
        h.setContentsMargins(36, 28, 36, 28)
        h.addStretch(1)
        self._name = label("", wrap=True)
        self._name.setFont(display_font(54))
        self._name.setStyleSheet("font-family: 'Saira Condensed'; font-weight: 700; font-size: 54px;")
        self._name.setMaximumWidth(640)
        self._status = label("", wrap=True)
        self._status.setStyleSheet("font-size: 15px;")
        h.addWidget(self._name)
        h.addWidget(self._status)
        h.addSpacing(16)
        actions = QHBoxLayout()
        actions.setSpacing(12)
        self._play = PlayButton()
        self._play.clicked.connect(self._on_play)
        self._change = button("Change game", self.choose_game, icon="folder")
        actions.addWidget(self._play)
        actions.addWidget(self._change)
        actions.addStretch(1)
        h.addLayout(actions)
        root.addWidget(hero, 1)

        self._busy = QProgressBar(textVisible=False, minimum=0, maximum=0)
        self._busy.setFixedHeight(3)
        root.addWidget(self._busy)

        below = QVBoxLayout()
        below.setContentsMargins(36, 20, 36, 24)
        below.setSpacing(14)
        root.addLayout(below)

        self._failure = self._build_failure()
        below.addWidget(self._failure)
        self._stats_box = QWidget()
        self._stats = QHBoxLayout(self._stats_box)
        self._stats.setContentsMargins(0, 0, 0, 0)
        self._figures = {}
        for i, title in enumerate(("Time played", "Last session", "Average fps", "1% low fps")):
            col = QVBoxLayout()
            col.setSpacing(0)
            self._figures[title] = label("", "figure")
            col.addWidget(self._figures[title])
            col.addWidget(label(title, "small"))
            self._stats.addLayout(col, 1)
        below.addWidget(self._stats_box)

        self._stream = QFrame(objectName="panel")
        s = QHBoxLayout(self._stream)
        s.setContentsMargins(18, 12, 12, 12)
        s.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(label("Own it on console?", "rowTitle"))
        words.addWidget(label("Stream it here from your own Xbox or PlayStation.", "small", wrap=True))
        s.addLayout(words, 1)
        s.addWidget(button("Xbox Remote Play", self._open_xbox))
        s.addWidget(button("PS Remote Play", self._open_playstation))
        below.addWidget(self._stream)

        self._log = QPlainTextEdit(readOnly=True, maximumBlockCount=2000)
        self._log.setFixedHeight(130)
        self._log.hide()
        below.addWidget(self._log)
        self._log_toggle = button("Show log", self._toggle_log, "quiet")
        self._log_toggle.setStyleSheet("padding-left: 0;")
        self._log_toggle.hide()             # nothing to show until something has been launched
        below.addWidget(self._log_toggle, 0, Qt.AlignLeft)
        self.refresh()

    def _build_failure(self) -> QFrame:
        box = QFrame(objectName="failure")
        v = QVBoxLayout(box)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(6)
        self._fail_title = label("", "section", wrap=True)
        self._fail_detail = label("", wrap=True)
        self._fail_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self._fail_title)
        v.addWidget(self._fail_detail)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._copy = button("Copy report", self._copy_report)
        self._open_log = button("Open log", self._show_log_file)
        row.addWidget(self._copy)
        row.addWidget(self._open_log)
        row.addStretch(1)
        row.addWidget(button("Dismiss", self._dismiss, "quiet"))
        v.addSpacing(4)
        v.addLayout(row)
        box.hide()
        return box

    # -- state ---------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._thread is not None

    def refresh(self) -> None:
        if self.busy:
            return
        self._busy.setRange(0, 1)
        self._busy.setValue(0)
        exe = self._config.executable
        self._change.setVisible(exe is not None)
        self._change.setEnabled(True)
        if exe is None:
            self._name.setText("Pick a game to play")
            self._status.setText("Choose the .exe of a Windows game you own. CachyVI sets up Proton and your GPU.")
            self._play.set_state("Choose game", "")
        else:
            self._name.setText(self._config.game_name)
            self._status.setText(exe.name)
            self._play.set_state("Play", "play")

        mine = [e for e in history.load() if e.get("id") == self._config.game_id]
        perf = next((e["perf"] for e in mine if e.get("perf")), None)
        self._stats_box.setVisible(bool(mine) and self._failure.isHidden())
        self._figures["Time played"].setText(history.pretty_time(sum(e["seconds"] for e in mine)) if mine else "–")
        self._figures["Last session"].setText(history.pretty_time(mine[0]["seconds"]) if mine else "–")
        self._figures["Average fps"].setText(f"{perf['avg']:.0f}" if perf else "–")
        self._figures["1% low fps"].setText(f"{perf['low']:.0f}" if perf else "–")

    def choose_game(self) -> None:
        exe = self._config.executable
        libs = steam_libraries()
        start = exe.parent if exe and exe.parent.is_dir() else \
            libs[0] / "steamapps/common" if libs else Path.home()
        chosen, _ = QFileDialog.getOpenFileName(self, "Choose the game's .exe", str(start),
                                                "Windows programs (*.exe *.EXE)")
        if chosen:
            self.set_game(Path(chosen))

    def set_game(self, exe: Path) -> None:
        info = preflight.inspect(exe)
        if not info.ok:
            self._show_failure(Outcome(False, info.title, info.detail, kind=info.kind))
            return
        self._failure.hide()
        self._config.set_executable(exe)
        self.refresh()
        self.game_changed.emit()

    # -- playing -------------------------------------------------------------

    def _on_play(self) -> None:
        if self.busy:
            self.stop()
        elif self._config.executable is None:
            self.choose_game()
        else:
            self._start()

    def _start(self) -> None:
        self._failure.hide()
        self._log.clear()
        self._log_toggle.show()
        self._copy.setText("Copy report")
        self._thread = SessionThread(self._config, self)
        self._thread.status.connect(self._status.setText)
        self._thread.line.connect(self._log.appendPlainText)
        self._thread.playing.connect(self._on_playing)
        self._thread.ended.connect(self._on_ended)
        self._change.setEnabled(False)
        self._busy.setRange(0, 0)
        self._play.set_state("Cancel", "stop")
        self._thread.start()

    def _on_playing(self) -> None:
        self._busy.setRange(0, 1)
        self._play.set_state("Stop game", "stop")

    def stop(self) -> None:
        if self._thread:
            self._status.setText("Closing the game")
            self._play.set_state("Closing", "stop", enabled=False)
            self._thread.session.stop()

    def shutdown(self) -> None:
        """Close the game and wait, so mods are always removed again."""
        if self._thread:
            self._thread.session.stop()
            self._thread.wait(30000)

    def _on_ended(self, outcome: Outcome) -> None:
        self._thread.wait()
        self._thread.deleteLater()
        self._thread = None
        self.refresh()
        if not outcome.ok:
            self._show_failure(outcome)
        else:
            played = f" after {history.pretty_time(outcome.seconds)}" if outcome.seconds else ""
            self._status.setText(outcome.title + played)
        self.session_ended.emit()

    def _show_failure(self, outcome: Outcome) -> None:
        self._outcome = outcome
        self._fail_title.setText(outcome.title)
        self._fail_detail.setText(outcome.detail)
        self._copy.setVisible(outcome.log_file is not None)
        self._open_log.setVisible(outcome.log_file is not None)
        self._stats_box.hide()
        self._failure.show()

    def _dismiss(self) -> None:
        self._failure.hide()
        self.refresh()

    def _copy_report(self) -> None:
        o = self._outcome
        head = o.log_file.read_text(errors="replace").split("-" * 60)[0] if o.log_file.exists() else ""
        # The home folder's name is often a real name, so leave it out of reports.
        report = "\n".join([o.title, o.detail, "", head, *o.tail[-120:]]).replace(str(Path.home()), "~")
        QGuiApplication.clipboard().setText(report)
        self._copy.setText("Copied")

    def _show_log_file(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._outcome.log_file)))

    def _toggle_log(self) -> None:
        self._log.setVisible(self._log.isHidden())
        self._stream.setVisible(self._log.isHidden())   # keeps small windows from overflowing
        self._log_toggle.setText("Show log" if self._log.isHidden() else "Hide log")

    # -- streaming -----------------------------------------------------------

    def _open_xbox(self) -> None:
        QDesktopServices.openUrl(QUrl(XBOX_REMOTE))

    def _open_playstation(self) -> None:
        """chiaki-ng if it's installed, otherwise its Flathub page."""
        for cmd in (["chiaki-ng"], ["chiaki"], ["flatpak", "run", CHIAKI_ID]):
            if not shutil.which(cmd[0]):
                continue
            if cmd[0] == "flatpak" and subprocess.run(["flatpak", "info", CHIAKI_ID], capture_output=True).returncode:
                continue
            subprocess.Popen(cmd, env=clean_environ(), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        QDesktopServices.openUrl(QUrl(f"https://flathub.org/apps/{CHIAKI_ID}"))
