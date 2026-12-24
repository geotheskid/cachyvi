"""The window, the side rail and the updater."""

from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QProgressBar, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, APP_VERSION
from ..updater import checker
from ..utils.config import Config, asset_path
from . import theme
from .home import HomePage
from .pages import ModsPage, PerformancePage, SavesPage, SettingsPage, SystemPage
from .widgets import button, confirm, label, run_async

UPDATE_EVERY_MS = 6 * 60 * 60 * 1000


class UpdatePanel(QFrame):
    """Sits in the rail and only appears when there is something to install."""

    progress = Signal(int)

    def __init__(self, can_restart):
        super().__init__(objectName="notice")
        self._can_restart = can_restart
        self._release = self._target = None
        self._installed = False
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 11, 12, 12)
        v.setSpacing(7)
        self._text = label("", "rowTitle", wrap=True)
        self._detail = label("", "small", wrap=True)
        self._bar = QProgressBar(textVisible=False)
        self._bar.setFixedHeight(4)
        self._bar.hide()
        self._go = button("Update", self._on_click)
        for w in (self._text, self._detail, self._bar, self._go):
            v.addWidget(w)
        self.progress.connect(self._bar.setValue)
        self.hide()

    def check(self) -> None:
        if not self._installed and self._go.isEnabled():
            run_async(checker.check_for_update, self._on_checked)

    def _on_checked(self, release) -> None:
        if release:
            self._release = release
            self._text.setText(f"Version {release.version} is out")
            self._detail.hide()
            self.show()

    def _on_click(self) -> None:
        if self._installed:
            if self._can_restart():
                checker.restart(self._target)
            return
        self._go.setEnabled(False)
        self._go.setText("Updating")
        self._detail.hide()
        repo = checker.git_checkout()
        self._bar.setRange(0, 0 if repo else 100)
        self._bar.show()

        def work():
            if repo:
                checker.update_checkout(repo)
                return None
            new = checker.download_update(self._release, on_progress=lambda a, b: self.progress.emit(a * 100 // b))
            return checker.apply_appimage_update(new)
        run_async(work, self._on_installed, self._on_failed)

    def _on_installed(self, target) -> None:
        self._installed, self._target = True, target
        self._bar.hide()
        self._text.setText(f"Version {self._release.version} is ready")
        self._go.setText("Restart")
        self._go.setEnabled(True)

    def _on_failed(self, error: str) -> None:
        self._bar.hide()
        self._detail.setText(error)
        self._detail.show()
        self._go.setText("Try again")
        self._go.setEnabled(True)


class MainWindow(QMainWindow):
    def __init__(self, config: Config | None = None, check_updates: bool = True):
        super().__init__()
        self._config = config or Config()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(940, 640)
        self.resize(1180, 780)

        self.home = HomePage(self._config)
        self.settings = SettingsPage(self._config)
        self.mods = ModsPage(self._config)
        self.performance = PerformancePage(self._config)
        self.saves = SavesPage(self._config)
        self.system = SystemPage(self._config)
        self.stack = QStackedWidget()

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_rail())
        root.addWidget(self.stack, 1)

        self.home.session_ended.connect(self._refresh)
        self.home.game_changed.connect(self._refresh)
        self.stack.currentChanged.connect(self._on_page)
        if check_updates:
            self.update_panel.check()
            timer = QTimer(self, interval=UPDATE_EVERY_MS)
            timer.timeout.connect(self.update_panel.check)
            timer.start()

    def _build_rail(self) -> QFrame:
        rail = QFrame(objectName="rail")
        rail.setFixedWidth(212)
        v = QVBoxLayout(rail)
        v.setContentsMargins(14, 20, 14, 16)
        v.setSpacing(3)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        mark = QSvgWidget(str(asset_path("icons", "cachyvi.svg")))
        mark.setFixedSize(38, 38)
        brand.addWidget(mark)
        brand.addWidget(label(APP_NAME, "wordmark"))
        brand.addStretch(1)
        v.addLayout(brand)
        v.addSpacing(20)

        group = QButtonGroup(self)
        for i, (text, glyph, page) in enumerate((
                ("Home", "home", self.home), ("Settings", "settings", self.settings), ("Mods", "mods", self.mods),
                ("Performance", "history", self.performance), ("Saves", "saves", self.saves),
                ("System", "system", self.system))):
            self.stack.addWidget(page)
            b = QPushButton(text, objectName="nav", checkable=True)
            b.setIcon(theme.icon(glyph, theme.MUTED, theme.CORAL))
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Ctrl+{i + 1}")
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, b.click)
            group.addButton(b)
            v.addWidget(b)
            if i == 0:
                b.setChecked(True)
        v.addStretch(1)
        self.update_panel = UpdatePanel(self._can_quit)
        v.addWidget(self.update_panel)
        v.addSpacing(6)
        v.addWidget(label(f"Version {APP_VERSION}", "small"))
        return rail

    def _on_page(self, _index: int) -> None:
        page = self.stack.currentWidget()
        if page in (self.home, self.performance, self.saves):
            page.refresh()

    def _refresh(self) -> None:
        self.performance.refresh()
        self.saves.refresh()
        self.settings.rebuild()

    def _can_quit(self) -> bool:
        """Ask before closing a running game, then wait for its clean-up."""
        if self.home.busy:
            if not confirm(self, "Close the game too?", "Progress you haven't saved in the game will be lost.",
                           "Close game"):
                return False
            self.home.shutdown()
        return True

    def closeEvent(self, e) -> None:
        e.accept() if self._can_quit() else e.ignore()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName("cachyvi")
    app.setStyle("Fusion")
    theme.load_fonts()
    app.setStyleSheet(theme.STYLE)
    app.setWindowIcon(QIcon(QPixmap(str(asset_path("icons", "cachyvi.png")))))
    window = MainWindow(check_updates="--check" not in sys.argv)
    window.show()
    if "--check" in sys.argv:       # used by the release build to prove the AppImage opens
        QTimer.singleShot(1500, app.quit)
    sys.exit(app.exec())
