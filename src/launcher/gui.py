"""CachyVI launcher GUI — PySide6 dark-themed launcher with all tabs."""

import sys
import os
import json
from pathlib import Path
from datetime import datetime
from typing import Optional

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QPushButton, QLineEdit, QComboBox, QCheckBox,
    QSlider, QSpinBox, QFileDialog, QTextEdit, QListWidget, QListWidgetItem,
    QProgressBar, QGroupBox, QGridLayout, QSplitter, QFrame, QScrollArea,
    QMessageBox, QDialog, QDialogButtonBox, QStackedWidget, QToolButton,
    QSizePolicy, QSystemTrayIcon, QMenu, QStatusBar, QHeaderView,
    QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
)
from PySide6.QtCore import (
    Qt, QTimer, QThread, Signal, QSize, QPropertyAnimation, QEasingCurve,
    QUrl,
)
from PySide6.QtGui import (
    QFont, QColor, QPalette, QIcon, QPixmap, QPainter, QLinearGradient,
    QBrush, QPen, QAction, QDesktopServices, QFontDatabase,
)

from ..utils.config import Config, APP_NAME, APP_VERSION
from ..hardware.nvidia import detect_gpu, generate_hardware_report, NvidiaGPUInfo
from ..launcher.engine import launch_game, find_game_path, validate_game_path, LaunchResult
from ..benchmark.runner import BenchmarkHistory, BenchmarkResult, run_synthetic_benchmark
from ..mods.manager import ModManager
from ..saves.manager import SaveManager
from ..updater.checker import check_for_update, download_update, apply_appimage_update, get_changelog, ReleaseInfo

DARK_BG = "#0a0a0f"
DARK_SURFACE = "#12121a"
DARK_CARD = "#1a1a28"
DARK_BORDER = "#2a2a3a"
ACCENT_PURPLE = "#8b5cf6"
ACCENT_BLUE = "#3b82f6"
ACCENT_GREEN = "#10b981"
ACCENT_RED = "#ef4444"
ACCENT_ORANGE = "#f59e0b"
TEXT_PRIMARY = "#e2e8f0"
TEXT_SECONDARY = "#94a3b8"
TEXT_MUTED = "#64748b"


GLOBAL_STYLE = f"""
QMainWindow {{
    background-color: {DARK_BG};
}}
QWidget {{
    color: {TEXT_PRIMARY};
    font-family: 'Inter', 'Segoe UI', 'Roboto', sans-serif;
    font-size: 13px;
}}
QTabWidget::pane {{
    border: 1px solid {DARK_BORDER};
    background-color: {DARK_SURFACE};
    border-radius: 8px;
}}
QTabBar::tab {{
    background-color: {DARK_CARD};
    color: {TEXT_SECONDARY};
    padding: 10px 20px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 1px;
}}
QTabBar::tab:selected {{
    background-color: {ACCENT_PURPLE};
    color: white;
}}
QTabBar::tab:hover:!selected {{
    background-color: #252538;
    color: {TEXT_PRIMARY};
}}
QPushButton {{
    background-color: {ACCENT_PURPLE};
    color: white;
    border: none;
    padding: 10px 24px;
    border-radius: 6px;
    font-weight: 700;
    font-size: 13px;
}}
QPushButton:hover {{
    background-color: #7c3aed;
}}
QPushButton:pressed {{
    background-color: #6d28d9;
}}
QPushButton:disabled {{
    background-color: {DARK_CARD};
    color: {TEXT_MUTED};
}}
QPushButton#danger {{
    background-color: {ACCENT_RED};
}}
QPushButton#danger:hover {{
    background-color: #dc2626;
}}
QPushButton#secondary {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
}}
QPushButton#secondary:hover {{
    background-color: #252538;
}}
QLineEdit, QComboBox, QSpinBox {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 8px 12px;
    color: {TEXT_PRIMARY};
}}
QLineEdit:focus, QComboBox:focus {{
    border-color: {ACCENT_PURPLE};
}}
QGroupBox {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 8px;
    margin-top: 16px;
    padding-top: 24px;
    font-weight: 700;
    font-size: 14px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 16px;
    padding: 0 8px;
    color: {ACCENT_PURPLE};
}}
QCheckBox {{
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 2px solid {DARK_BORDER};
    background-color: {DARK_CARD};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT_PURPLE};
    border-color: {ACCENT_PURPLE};
}}
QSlider::groove:horizontal {{
    height: 6px;
    background-color: {DARK_CARD};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    width: 18px;
    height: 18px;
    margin: -6px 0;
    background-color: {ACCENT_PURPLE};
    border-radius: 9px;
}}
QSlider::sub-page:horizontal {{
    background-color: {ACCENT_PURPLE};
    border-radius: 3px;
}}
QTextEdit {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 8px;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 12px;
}}
QListWidget {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 4px;
}}
QListWidget::item {{
    padding: 8px 12px;
    border-radius: 4px;
}}
QListWidget::item:selected {{
    background-color: {ACCENT_PURPLE};
}}
QListWidget::item:hover:!selected {{
    background-color: #252538;
}}
QTableWidget {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    gridline-color: {DARK_BORDER};
}}
QTableWidget::item {{
    padding: 6px;
}}
QHeaderView::section {{
    background-color: {DARK_SURFACE};
    color: {TEXT_SECONDARY};
    padding: 8px;
    border: none;
    font-weight: 700;
    text-transform: uppercase;
    font-size: 11px;
}}
QProgressBar {{
    background-color: {DARK_CARD};
    border: 1px solid {DARK_BORDER};
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background-color: {ACCENT_PURPLE};
    border-radius: 4px;
}}
QScrollBar:vertical {{
    background-color: {DARK_BG};
    width: 8px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical {{
    background-color: {DARK_BORDER};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {ACCENT_PURPLE};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QStatusBar {{
    background-color: {DARK_BG};
    color: {TEXT_MUTED};
    font-size: 11px;
    border-top: 1px solid {DARK_BORDER};
}}
"""


class LogoWidget(QWidget):
    """Custom CachyVI logo widget — painted dynamically."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(280, 80)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        gradient = QLinearGradient(0, 0, self.width(), 0)
        gradient.setColorAt(0.0, QColor(ACCENT_PURPLE))
        gradient.setColorAt(0.5, QColor(ACCENT_BLUE))
        gradient.setColorAt(1.0, QColor(ACCENT_GREEN))

        logo_font = QFont("Inter", 36, QFont.Black)
        logo_font.setLetterSpacing(QFont.AbsoluteSpacing, 2)
        painter.setFont(logo_font)

        pen = QPen(QBrush(gradient), 1)
        painter.setPen(pen)
        painter.drawText(10, 55, "CachyVI")

        sub_font = QFont("Inter", 10, QFont.Normal)
        painter.setFont(sub_font)
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(12, 72, "NVIDIA · Linux · GTA VI")

        painter.end()


class StatusCard(QFrame):
    """Rounded status card with icon, label, and value."""

    def __init__(self, label: str, value: str, color: str = ACCENT_PURPLE, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {DARK_CARD};
                border: 1px solid {DARK_BORDER};
                border-radius: 10px;
                padding: 16px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(4)

        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 1px; border: none;")
        layout.addWidget(lbl)

        self._value_label = QLabel(value)
        self._value_label.setStyleSheet(f"color: {color}; font-size: 22px; font-weight: 800; border: none;")
        layout.addWidget(self._value_label)

    def set_value(self, value: str):
        self._value_label.setText(value)


class UpdateCheckWorker(QThread):
    """Background thread — checks GitHub for a newer CachyVI release."""

    update_available = Signal(object)  # ReleaseInfo
    no_update = Signal()
    error = Signal(str)

    def run(self):
        try:
            release = check_for_update(include_prerelease=False)
            if release:
                self.update_available.emit(release)
            else:
                self.no_update.emit()
        except Exception as exc:
            self.error.emit(str(exc))


class UpdateDownloadWorker(QThread):
    """Downloads an AppImage update in the background."""

    progress = Signal(int)  # 0-100
    finished = Signal(str)  # path to downloaded file
    error = Signal(str)

    def __init__(self, release: "ReleaseInfo", parent=None):
        super().__init__(parent)
        self._release = release

    def run(self):
        import tempfile
        try:
            dest = Path(tempfile.mkdtemp(prefix="cachyvi_update_"))
            path = download_update(
                self._release, dest,
                on_progress=lambda cur, total: self.progress.emit(int(cur / total * 100) if total else 0),
            )
            self.finished.emit(str(path))
        except Exception as exc:
            self.error.emit(str(exc))


class UpdateBanner(QFrame):
    """Notification bar shown when a newer version is available."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._release = None
        self.setVisible(False)
        self.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1a1a3e, stop:1 #0d2847);
                border: 1px solid {ACCENT_BLUE};
                border-radius: 10px;
                padding: 8px 16px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)

        self._icon = QLabel("⬆")
        self._icon.setStyleSheet("font-size: 18px; border: none;")
        layout.addWidget(self._icon)

        self._label = QLabel("")
        self._label.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13px; font-weight: 600; border: none;")
        layout.addWidget(self._label)
        layout.addStretch()

        self._progress = QProgressBar()
        self._progress.setFixedWidth(180)
        self._progress.setVisible(False)
        self._progress.setStyleSheet(f"""
            QProgressBar {{
                background: {DARK_SURFACE};
                border: 1px solid {DARK_BORDER};
                border-radius: 4px;
                height: 14px;
                text-align: center;
                color: {TEXT_PRIMARY};
                font-size: 10px;
            }}
            QProgressBar::chunk {{
                background: {ACCENT_GREEN};
                border-radius: 3px;
            }}
        """)
        layout.addWidget(self._progress)

        self._update_btn = QPushButton("Download & Install")
        self._update_btn.setStyleSheet(f"""
            QPushButton {{
                background: {ACCENT_GREEN};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 700;
                font-size: 12px;
            }}
            QPushButton:hover {{ background: #22c55e; }}
        """)
        self._update_btn.clicked.connect(self._start_download)
        layout.addWidget(self._update_btn)

        self._dismiss_btn = QPushButton("✕")
        self._dismiss_btn.setFixedSize(28, 28)
        self._dismiss_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {TEXT_SECONDARY};
                border: none;
                font-size: 14px;
            }}
            QPushButton:hover {{ color: {TEXT_PRIMARY}; }}
        """)
        self._dismiss_btn.clicked.connect(lambda: self.setVisible(False))
        layout.addWidget(self._dismiss_btn)

    def show_update(self, release: "ReleaseInfo"):
        self._release = release
        self._label.setText(f"CachyVI {release.version} available — {release.name}")
        self._update_btn.setVisible(True)
        self._progress.setVisible(False)
        self.setVisible(True)

    def _start_download(self):
        if not self._release:
            return
        self._update_btn.setVisible(False)
        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._label.setText(f"Downloading CachyVI {self._release.version}...")

        self._dl_worker = UpdateDownloadWorker(self._release, self)
        self._dl_worker.progress.connect(self._progress.setValue)
        self._dl_worker.finished.connect(self._on_download_done)
        self._dl_worker.error.connect(self._on_download_error)
        self._dl_worker.start()

    def _on_download_done(self, path: str):
        self._progress.setValue(100)
        self._label.setText("Update downloaded — restarting...")
        QTimer.singleShot(500, lambda: apply_appimage_update(Path(path), restart=True))

    def _on_download_error(self, msg: str):
        self._label.setText(f"Update failed: {msg}")
        self._update_btn.setVisible(True)
        self._update_btn.setText("Retry")
        self._progress.setVisible(False)


class PlayTab(QWidget):
    """Main play tab — game path, launch button, session stats."""

    launch_requested = Signal()

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self._config = config
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(24, 24, 24, 24)

        logo = LogoWidget()
        layout.addWidget(logo, alignment=Qt.AlignCenter)

        self._update_banner = UpdateBanner()
        layout.addWidget(self._update_banner)

        path_group = QGroupBox("Game Location")
        path_layout = QHBoxLayout()
        self._path_input = QLineEdit(self._config.get("game_path", ""))
        self._path_input.setPlaceholderText("Path to GTA VI installation...")
        self._path_input.setMinimumHeight(40)
        path_layout.addWidget(self._path_input)

        browse_btn = QPushButton("Browse")
        browse_btn.setObjectName("secondary")
        browse_btn.clicked.connect(self._browse_path)
        path_layout.addWidget(browse_btn)

        detect_btn = QPushButton("Auto-Detect")
        detect_btn.setObjectName("secondary")
        detect_btn.clicked.connect(self._auto_detect)
        path_layout.addWidget(detect_btn)

        path_group.setLayout(path_layout)
        layout.addWidget(path_group)

        self._status_label = QLabel("")
        self._status_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self._status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._status_label)

        cards_layout = QHBoxLayout()
        self._gpu_card = StatusCard("GPU", "Detecting...", ACCENT_BLUE)
        self._vram_card = StatusCard("VRAM", "—", ACCENT_GREEN)
        self._plays_card = StatusCard("Sessions", str(self._config.get("play_count", 0)), ACCENT_PURPLE)
        self._time_card = StatusCard("Play Time", self._format_time(self._config.get("total_play_time_seconds", 0)), ACCENT_ORANGE)

        for card in [self._gpu_card, self._vram_card, self._plays_card, self._time_card]:
            cards_layout.addWidget(card)
        layout.addLayout(cards_layout)

        self._play_btn = QPushButton("▶  PLAY")
        self._play_btn.setMinimumHeight(60)
        self._play_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {ACCENT_PURPLE}, stop:1 {ACCENT_BLUE});
                color: white;
                border: none;
                border-radius: 12px;
                font-size: 20px;
                font-weight: 900;
                letter-spacing: 4px;
            }}
            QPushButton:hover {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #7c3aed, stop:1 #2563eb);
            }}
            QPushButton:pressed {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #6d28d9, stop:1 #1d4ed8);
            }}
        """)
        self._play_btn.clicked.connect(self._on_play)
        layout.addWidget(self._play_btn)

        self._log_output = QTextEdit()
        self._log_output.setReadOnly(True)
        self._log_output.setMaximumHeight(120)
        self._log_output.setPlaceholderText("Launch log output...")
        layout.addWidget(self._log_output)

        layout.addStretch()

        self._detect_gpu()

    def _detect_gpu(self):
        try:
            gpu = detect_gpu()
            self._gpu_card.set_value(gpu.name if not gpu.errors else "Not Found")
            self._vram_card.set_value(f"{gpu.vram_total_mb} MiB" if not gpu.errors else "—")
        except Exception:
            self._gpu_card.set_value("Detection Failed")

    def _browse_path(self):
        path = QFileDialog.getExistingDirectory(self, "Select GTA VI Installation")
        if path:
            self._path_input.setText(path)
            self._config.set("game_path", path)
            valid, msg = validate_game_path(Path(path))
            self._status_label.setText(msg)
            self._status_label.setStyleSheet(
                f"color: {ACCENT_GREEN if valid else ACCENT_RED}; font-size: 12px;"
            )

    def _auto_detect(self):
        found = find_game_path()
        if found:
            self._path_input.setText(str(found))
            self._config.set("game_path", str(found))
            self._status_label.setText(f"Found: {found}")
            self._status_label.setStyleSheet(f"color: {ACCENT_GREEN}; font-size: 12px;")
        else:
            self._status_label.setText("GTA VI installation not found — set the path manually")
            self._status_label.setStyleSheet(f"color: {ACCENT_RED}; font-size: 12px;")

    def _on_play(self):
        path = self._path_input.text().strip()
        if path:
            self._config.set("game_path", path)

        # Pre-flight: game path must be set
        game_path = self._config.get("game_path", "")
        if not game_path:
            QMessageBox.warning(
                self,
                "Game Path Not Set",
                "Set the path to your GTA VI installation folder first.\n\n"
                "Click 'Browse' or 'Auto-Detect' above, or paste the path "
                "to the folder containing game_scarlett_master.exe.",
            )
            return

        self._log_output.clear()
        self._play_btn.setEnabled(False)
        self._play_btn.setText("LAUNCHING...")
        QApplication.processEvents()  # Force UI repaint so user sees the state change

        def on_status(msg):
            self._log_output.append(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")
            QApplication.processEvents()

        try:
            result = launch_game(self._config, on_status=on_status)
        except Exception as exc:
            # Catch ANY crash inside the engine so the user always gets feedback
            result = LaunchResult(
                success=False,
                error=f"Unexpected engine crash: {exc}",
            )
            on_status(f"CRASH: {exc}")

        if result.success:
            self._status_label.setText(f"Game running (PID {result.pid})")
            self._status_label.setStyleSheet(f"color: {ACCENT_GREEN}; font-size: 12px;")
            count = self._config.get("play_count", 0) + 1
            self._config.set("play_count", count)
            self._plays_card.set_value(str(count))
            on_status(f"Game launched — PID {result.pid}")
            if result.warnings:
                for w in result.warnings:
                    on_status(f"WARNING: {w}")
        else:
            self._status_label.setText(f"Launch failed")
            self._status_label.setStyleSheet(f"color: {ACCENT_RED}; font-size: 12px;")
            on_status(f"ERROR: {result.error}")
            # Show a real error dialog so the user can't miss it
            QMessageBox.critical(
                self,
                "Launch Failed",
                f"{result.error}\n\nCheck the log below for details.",
            )

        self._play_btn.setEnabled(True)
        self._play_btn.setText("▶  PLAY")

    @staticmethod
    def _format_time(seconds: int) -> str:
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"


class SettingsTab(QWidget):
    """Graphics, Vulkan, DLSS, RT, display, and performance settings."""

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self._config = config
        self._init_ui()

    def _init_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        profiles_group = QGroupBox("Profiles")
        profiles_layout = QHBoxLayout()
        self._profile_combo = QComboBox()
        self._profile_combo.addItems(self._config.list_profiles() or ["default"])
        profiles_layout.addWidget(QLabel("Active Profile:"))
        profiles_layout.addWidget(self._profile_combo)
        save_profile_btn = QPushButton("Save Profile")
        save_profile_btn.setObjectName("secondary")
        save_profile_btn.clicked.connect(self._save_profile)
        profiles_layout.addWidget(save_profile_btn)
        profiles_group.setLayout(profiles_layout)
        layout.addWidget(profiles_group)

        dlss_group = QGroupBox("DLSS")
        dlss_layout = QGridLayout()

        self._dlss_enabled = QCheckBox("Enable DLSS")
        self._dlss_enabled.setChecked(self._config.get("dlss.enabled", True))
        self._dlss_enabled.stateChanged.connect(lambda s: self._config.set("dlss.enabled", bool(s)))
        dlss_layout.addWidget(self._dlss_enabled, 0, 0, 1, 2)

        dlss_layout.addWidget(QLabel("Quality Mode:"), 1, 0)
        self._dlss_quality = QComboBox()
        from ..utils.config import DLSS_QUALITY_MODES
        for key, mode in DLSS_QUALITY_MODES.items():
            self._dlss_quality.addItem(mode["label"], key)
        current_mode = self._config.get("dlss.quality_mode", "quality")
        idx = self._dlss_quality.findData(current_mode)
        if idx >= 0:
            self._dlss_quality.setCurrentIndex(idx)
        self._dlss_quality.currentIndexChanged.connect(
            lambda: self._config.set("dlss.quality_mode", self._dlss_quality.currentData())
        )
        dlss_layout.addWidget(self._dlss_quality, 1, 1)

        self._dlss_rr = QCheckBox("Ray Reconstruction")
        self._dlss_rr.setChecked(self._config.get("dlss.ray_reconstruction", True))
        self._dlss_rr.stateChanged.connect(lambda s: self._config.set("dlss.ray_reconstruction", bool(s)))
        dlss_layout.addWidget(self._dlss_rr, 2, 0)

        self._dlss_fg = QCheckBox("Frame Generation (DLSS-G)")
        self._dlss_fg.setChecked(self._config.get("dlss.frame_generation", False))
        self._dlss_fg.stateChanged.connect(lambda s: self._config.set("dlss.frame_generation", bool(s)))
        dlss_layout.addWidget(self._dlss_fg, 2, 1)

        self._dlss_mfg = QCheckBox("Multi Frame Generation")
        self._dlss_mfg.setChecked(self._config.get("dlss.multi_frame_generation", False))
        self._dlss_mfg.stateChanged.connect(lambda s: self._config.set("dlss.multi_frame_generation", bool(s)))
        dlss_layout.addWidget(self._dlss_mfg, 3, 0)

        dlss_layout.addWidget(QLabel("Sharpness:"), 4, 0)
        self._dlss_sharpness = QSlider(Qt.Horizontal)
        self._dlss_sharpness.setRange(0, 100)
        self._dlss_sharpness.setValue(int(self._config.get("dlss.sharpness", 0.5) * 100))
        self._dlss_sharpness.valueChanged.connect(
            lambda v: self._config.set("dlss.sharpness", v / 100.0)
        )
        dlss_layout.addWidget(self._dlss_sharpness, 4, 1)

        dlss_group.setLayout(dlss_layout)
        layout.addWidget(dlss_group)

        rt_group = QGroupBox("Ray Tracing")
        rt_layout = QGridLayout()

        self._rt_enabled = QCheckBox("Enable Ray Tracing")
        self._rt_enabled.setChecked(self._config.get("ray_tracing.enabled", True))
        self._rt_enabled.stateChanged.connect(lambda s: self._config.set("ray_tracing.enabled", bool(s)))
        rt_layout.addWidget(self._rt_enabled, 0, 0, 1, 2)

        self._rt_shadows = QCheckBox("RT Shadows")
        self._rt_shadows.setChecked(self._config.get("ray_tracing.shadows", True))
        rt_layout.addWidget(self._rt_shadows, 1, 0)

        self._rt_reflections = QCheckBox("RT Reflections")
        self._rt_reflections.setChecked(self._config.get("ray_tracing.reflections", True))
        rt_layout.addWidget(self._rt_reflections, 1, 1)

        self._rt_gi = QCheckBox("RT Global Illumination")
        self._rt_gi.setChecked(self._config.get("ray_tracing.global_illumination", True))
        rt_layout.addWidget(self._rt_gi, 2, 0)

        rt_layout.addWidget(QLabel("RT Quality:"), 3, 0)
        self._rt_quality = QComboBox()
        self._rt_quality.addItems(["Low", "Medium", "High", "Ultra", "Psycho"])
        current_rt = self._config.get("ray_tracing.quality", "high").capitalize()
        idx = self._rt_quality.findText(current_rt)
        if idx >= 0:
            self._rt_quality.setCurrentIndex(idx)
        rt_layout.addWidget(self._rt_quality, 3, 1)

        rt_group.setLayout(rt_layout)
        layout.addWidget(rt_group)

        vulkan_group = QGroupBox("Vulkan & Display")
        vk_layout = QGridLayout()

        self._vsync = QCheckBox("V-Sync")
        self._vsync.setChecked(self._config.get("vulkan.vsync", True))
        vk_layout.addWidget(self._vsync, 0, 0)

        self._triple_buf = QCheckBox("Triple Buffering")
        self._triple_buf.setChecked(self._config.get("vulkan.triple_buffer", True))
        vk_layout.addWidget(self._triple_buf, 0, 1)

        self._hdr = QCheckBox("HDR")
        self._hdr.setChecked(self._config.get("vulkan.hdr", False))
        vk_layout.addWidget(self._hdr, 1, 0)

        self._fullscreen = QCheckBox("Fullscreen")
        self._fullscreen.setChecked(self._config.get("display.fullscreen", True))
        vk_layout.addWidget(self._fullscreen, 1, 1)

        self._borderless = QCheckBox("Borderless")
        self._borderless.setChecked(self._config.get("display.borderless", False))
        vk_layout.addWidget(self._borderless, 2, 0)

        self._wayland = QCheckBox("Wayland")
        self._wayland.setChecked(self._config.get("display.wayland", True))
        vk_layout.addWidget(self._wayland, 2, 1)

        vk_layout.addWidget(QLabel("Max FPS (0 = unlimited):"), 3, 0)
        self._max_fps = QSpinBox()
        self._max_fps.setRange(0, 500)
        self._max_fps.setValue(self._config.get("vulkan.max_fps", 0))
        vk_layout.addWidget(self._max_fps, 3, 1)

        vulkan_group.setLayout(vk_layout)
        layout.addWidget(vulkan_group)

        perf_group = QGroupBox("Performance")
        perf_layout = QGridLayout()

        self._shader_cache = QCheckBox("Shader Cache")
        self._shader_cache.setChecked(self._config.get("performance.shader_cache_enabled", True))
        perf_layout.addWidget(self._shader_cache, 0, 0)

        self._tex_cache = QCheckBox("Texture Cache")
        self._tex_cache.setChecked(self._config.get("performance.texture_cache_enabled", True))
        perf_layout.addWidget(self._tex_cache, 0, 1)

        self._precompile = QCheckBox("Precompile Shaders")
        self._precompile.setChecked(self._config.get("performance.precompile_shaders", True))
        perf_layout.addWidget(self._precompile, 1, 0)

        self._async_compute = QCheckBox("Async Compute")
        self._async_compute.setChecked(self._config.get("performance.async_compute", True))
        perf_layout.addWidget(self._async_compute, 1, 1)

        self._rebar = QCheckBox("Resizable BAR")
        self._rebar.setChecked(self._config.get("performance.resizable_bar", True))
        perf_layout.addWidget(self._rebar, 2, 0)

        perf_group.setLayout(perf_layout)
        layout.addWidget(perf_group)

        save_btn = QPushButton("Save All Settings")
        save_btn.clicked.connect(self._save_all)
        layout.addWidget(save_btn)

        layout.addStretch()
        scroll.setWidget(container)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _save_all(self):
        self._config.set("vulkan.vsync", self._vsync.isChecked())
        self._config.set("vulkan.triple_buffer", self._triple_buf.isChecked())
        self._config.set("vulkan.hdr", self._hdr.isChecked())
        self._config.set("vulkan.max_fps", self._max_fps.value())
        self._config.set("ray_tracing.shadows", self._rt_shadows.isChecked())
        self._config.set("ray_tracing.reflections", self._rt_reflections.isChecked())
        self._config.set("ray_tracing.global_illumination", self._rt_gi.isChecked())
        self._config.set("ray_tracing.quality", self._rt_quality.currentText().lower())
        self._config.set("display.fullscreen", self._fullscreen.isChecked())
        self._config.set("display.borderless", self._borderless.isChecked())
        self._config.set("display.wayland", self._wayland.isChecked())
        self._config.set("performance.shader_cache_enabled", self._shader_cache.isChecked())
        self._config.set("performance.texture_cache_enabled", self._tex_cache.isChecked())
        self._config.set("performance.precompile_shaders", self._precompile.isChecked())
        self._config.set("performance.async_compute", self._async_compute.isChecked())
        self._config.set("performance.resizable_bar", self._rebar.isChecked())
        self._config.save()

    def _save_profile(self):
        name = self._profile_combo.currentText()
        self._config.export_profile(name)


class ModsTab(QWidget):
    """Mod management interface."""

    def __init__(self, mod_manager: ModManager, parent=None):
        super().__init__(parent)
        self._manager = mod_manager
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        toolbar = QHBoxLayout()
        install_btn = QPushButton("Install Mod")
        install_btn.clicked.connect(self._install_mod)
        toolbar.addWidget(install_btn)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("secondary")
        refresh_btn.clicked.connect(self._refresh_list)
        toolbar.addWidget(refresh_btn)
        toolbar.addStretch()

        layout.addLayout(toolbar)

        self._mod_list = QListWidget()
        self._mod_list.setMinimumHeight(300)
        layout.addWidget(self._mod_list)

        controls = QHBoxLayout()
        toggle_btn = QPushButton("Toggle")
        toggle_btn.setObjectName("secondary")
        toggle_btn.clicked.connect(self._toggle_selected)
        controls.addWidget(toggle_btn)

        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("danger")
        remove_btn.clicked.connect(self._remove_selected)
        controls.addWidget(remove_btn)
        controls.addStretch()

        layout.addLayout(controls)
        self._refresh_list()

    def _refresh_list(self):
        self._mod_list.clear()
        for mod in self._manager.list_mods():
            status = "✓" if mod.enabled else "✗"
            item = QListWidgetItem(f"[{status}] {mod.name} v{mod.version} — {mod.description}")
            item.setData(Qt.UserRole, mod.id)
            if not mod.enabled:
                item.setForeground(QColor(TEXT_MUTED))
            self._mod_list.addItem(item)

    def _install_mod(self):
        path = QFileDialog.getExistingDirectory(self, "Select Mod Directory")
        if path:
            self._manager.install_mod(Path(path))
            self._refresh_list()

    def _toggle_selected(self):
        item = self._mod_list.currentItem()
        if item:
            mod_id = item.data(Qt.UserRole)
            self._manager.toggle_mod(mod_id)
            self._refresh_list()

    def _remove_selected(self):
        item = self._mod_list.currentItem()
        if item:
            mod_id = item.data(Qt.UserRole)
            self._manager.uninstall_mod(mod_id)
            self._refresh_list()


class BenchmarkTab(QWidget):
    """Benchmark runner with history and comparison."""

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self._config = config
        self._history = BenchmarkHistory()
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        run_group = QGroupBox("Run Benchmark")
        run_layout = QHBoxLayout()
        self._run_btn = QPushButton("Run Synthetic Benchmark")
        self._run_btn.clicked.connect(self._run_benchmark)
        run_layout.addWidget(self._run_btn)

        export_btn = QPushButton("Export CSV")
        export_btn.setObjectName("secondary")
        export_btn.clicked.connect(self._export_csv)
        run_layout.addWidget(export_btn)

        clear_btn = QPushButton("Clear History")
        clear_btn.setObjectName("danger")
        clear_btn.clicked.connect(self._clear_history)
        run_layout.addWidget(clear_btn)

        run_group.setLayout(run_layout)
        layout.addWidget(run_group)

        self._table = QTableWidget()
        self._table.setColumnCount(8)
        self._table.setHorizontalHeaderLabels([
            "Date", "GPU", "Resolution", "DLSS", "Avg FPS", "Min FPS", "1% Low", "VRAM Peak"
        ])
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self._table)

        self._refresh_table()

    def _refresh_table(self):
        results = self._history.get_latest(50)
        self._table.setRowCount(len(results))
        for i, r in enumerate(reversed(results)):
            self._table.setItem(i, 0, QTableWidgetItem(r.timestamp[:16]))
            self._table.setItem(i, 1, QTableWidgetItem(r.gpu_name))
            self._table.setItem(i, 2, QTableWidgetItem(r.resolution))
            self._table.setItem(i, 3, QTableWidgetItem(r.dlss_mode))
            self._table.setItem(i, 4, QTableWidgetItem(f"{r.avg_fps:.1f}"))
            self._table.setItem(i, 5, QTableWidgetItem(f"{r.min_fps:.1f}"))
            self._table.setItem(i, 6, QTableWidgetItem(f"{r.p1_fps:.1f}"))
            self._table.setItem(i, 7, QTableWidgetItem(f"{r.vram_peak_mb} MiB"))

    def _run_benchmark(self):
        self._run_btn.setEnabled(False)
        self._run_btn.setText("Running...")
        result = run_synthetic_benchmark(self._config)
        self._history.add(result)
        self._refresh_table()
        self._run_btn.setEnabled(True)
        self._run_btn.setText("Run Synthetic Benchmark")

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Benchmarks", "benchmarks.csv", "CSV (*.csv)")
        if path:
            self._history.export_csv(Path(path))

    def _clear_history(self):
        self._history.clear()
        self._refresh_table()


class HardwareTab(QWidget):
    """GPU and system hardware inspector."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        toolbar = QHBoxLayout()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self._refresh)
        toolbar.addWidget(refresh_btn)

        copy_btn = QPushButton("Copy Report")
        copy_btn.setObjectName("secondary")
        copy_btn.clicked.connect(self._copy_report)
        toolbar.addWidget(copy_btn)
        toolbar.addStretch()

        layout.addLayout(toolbar)

        self._report = QTextEdit()
        self._report.setReadOnly(True)
        self._report.setFont(QFont("JetBrains Mono", 12))
        layout.addWidget(self._report)

        self._refresh()

    def _refresh(self):
        gpu = detect_gpu()
        report = generate_hardware_report(gpu)
        self._report.setPlainText(report)

    def _copy_report(self):
        clipboard = QApplication.clipboard()
        clipboard.setText(self._report.toPlainText())


class SavesTab(QWidget):
    """Save file manager with backup and restore."""

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self._config = config
        self._manager = SaveManager(Path(config.get("game_path", "")) if config.get("game_path") else None)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        toolbar = QHBoxLayout()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("secondary")
        refresh_btn.clicked.connect(self._refresh)
        toolbar.addWidget(refresh_btn)

        backup_all_btn = QPushButton("Backup All")
        backup_all_btn.clicked.connect(self._backup_all)
        toolbar.addWidget(backup_all_btn)
        toolbar.addStretch()

        layout.addLayout(toolbar)

        self._saves_list = QListWidget()
        self._saves_list.setMinimumHeight(200)
        layout.addWidget(QLabel("Save Files:"))
        layout.addWidget(self._saves_list)

        controls = QHBoxLayout()
        backup_btn = QPushButton("Backup Selected")
        backup_btn.setObjectName("secondary")
        backup_btn.clicked.connect(self._backup_selected)
        controls.addWidget(backup_btn)
        controls.addStretch()
        layout.addLayout(controls)

        layout.addWidget(QLabel("Backups:"))
        self._backups_list = QListWidget()
        layout.addWidget(self._backups_list)

        restore_btn = QPushButton("Restore Selected Backup")
        restore_btn.setObjectName("secondary")
        layout.addWidget(restore_btn)

        self._refresh()

    def _refresh(self):
        self._saves_list.clear()
        for save in self._manager.list_saves():
            size_str = f"{save.size_bytes / 1024:.1f} KB" if save.size_bytes < 1048576 else f"{save.size_bytes / 1048576:.1f} MB"
            self._saves_list.addItem(f"{save.filename}  —  {size_str}  —  {save.modified[:16]}  —  {save.backup_count} backups")

    def _backup_selected(self):
        item = self._saves_list.currentItem()
        if item:
            saves = self._manager.list_saves()
            idx = self._saves_list.currentRow()
            if idx < len(saves):
                self._manager.backup_save(Path(saves[idx].filepath))
                self._refresh()

    def _backup_all(self):
        count = self._manager.backup_all()
        self._refresh()


class CacheTab(QWidget):
    """Texture and shader cache management."""

    def __init__(self, config: Config, parent=None):
        super().__init__(parent)
        self._config = config
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        from ..utils.config import TEXTURE_CACHE_DIR, SHADER_CACHE_DIR

        tex_group = QGroupBox("Texture Cache")
        tex_layout = QGridLayout()

        self._tex_enabled = QCheckBox("Enable Texture Cache")
        self._tex_enabled.setChecked(self._config.get("performance.texture_cache_enabled", True))
        tex_layout.addWidget(self._tex_enabled, 0, 0, 1, 2)

        tex_layout.addWidget(QLabel("Cache Limit (GB):"), 1, 0)
        self._tex_limit = QSpinBox()
        self._tex_limit.setRange(10, 500)
        self._tex_limit.setValue(self._config.get("performance.texture_cache_limit_gb", 200))
        tex_layout.addWidget(self._tex_limit, 1, 1)

        tex_size = self._get_dir_size(TEXTURE_CACHE_DIR)
        self._tex_size_label = QLabel(f"Current Size: {tex_size}")
        tex_layout.addWidget(self._tex_size_label, 2, 0, 1, 2)

        clear_tex_btn = QPushButton("Clear Texture Cache")
        clear_tex_btn.setObjectName("danger")
        clear_tex_btn.clicked.connect(lambda: self._clear_cache(TEXTURE_CACHE_DIR))
        tex_layout.addWidget(clear_tex_btn, 3, 0, 1, 2)

        tex_group.setLayout(tex_layout)
        layout.addWidget(tex_group)

        shader_group = QGroupBox("Shader Cache")
        shader_layout = QGridLayout()

        self._shader_enabled = QCheckBox("Enable Shader Cache")
        self._shader_enabled.setChecked(self._config.get("performance.shader_cache_enabled", True))
        shader_layout.addWidget(self._shader_enabled, 0, 0, 1, 2)

        shader_layout.addWidget(QLabel("Cache Limit (GB):"), 1, 0)
        self._shader_limit = QSpinBox()
        self._shader_limit.setRange(1, 50)
        self._shader_limit.setValue(self._config.get("performance.shader_cache_limit_gb", 10))
        shader_layout.addWidget(self._shader_limit, 1, 1)

        shader_size = self._get_dir_size(SHADER_CACHE_DIR)
        self._shader_size_label = QLabel(f"Current Size: {shader_size}")
        shader_layout.addWidget(self._shader_size_label, 2, 0, 1, 2)

        clear_shader_btn = QPushButton("Clear Shader Cache")
        clear_shader_btn.setObjectName("danger")
        clear_shader_btn.clicked.connect(lambda: self._clear_cache(SHADER_CACHE_DIR))
        shader_layout.addWidget(clear_shader_btn, 3, 0, 1, 2)

        shader_group.setLayout(shader_layout)
        layout.addWidget(shader_group)

        save_btn = QPushButton("Save Cache Settings")
        save_btn.clicked.connect(self._save_settings)
        layout.addWidget(save_btn)

        layout.addStretch()

    @staticmethod
    def _get_dir_size(path: Path) -> str:
        if not path.exists():
            return "0 B"
        total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
        if total < 1024:
            return f"{total} B"
        elif total < 1048576:
            return f"{total / 1024:.1f} KB"
        elif total < 1073741824:
            return f"{total / 1048576:.1f} MB"
        return f"{total / 1073741824:.2f} GB"

    def _clear_cache(self, path: Path):
        import shutil
        if path.exists():
            shutil.rmtree(path)
            path.mkdir(parents=True, exist_ok=True)
        self._tex_size_label.setText("Current Size: 0 B")
        self._shader_size_label.setText("Current Size: 0 B")

    def _save_settings(self):
        self._config.set("performance.texture_cache_enabled", self._tex_enabled.isChecked())
        self._config.set("performance.texture_cache_limit_gb", self._tex_limit.value())
        self._config.set("performance.shader_cache_enabled", self._shader_enabled.isChecked())
        self._config.set("performance.shader_cache_limit_gb", self._shader_limit.value())
        self._config.save()


class CachyVIWindow(QMainWindow):
    """Main CachyVI launcher window."""

    def __init__(self):
        super().__init__()
        self._config = Config()
        self._mod_manager = ModManager()

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)

        self._init_ui()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)

        self._play_tab = PlayTab(self._config)
        tabs.addTab(self._play_tab, "⬤  PLAY")
        tabs.addTab(SettingsTab(self._config), "⚙  SETTINGS")
        tabs.addTab(ModsTab(self._mod_manager), "🧩  MODS")
        tabs.addTab(BenchmarkTab(self._config), "📊  BENCHMARK")
        tabs.addTab(HardwareTab(), "🖥  HARDWARE")
        tabs.addTab(SavesTab(self._config), "💾  SAVES")
        tabs.addTab(CacheTab(self._config), "📦  CACHE")

        layout.addWidget(tabs)

        status_bar = QStatusBar()
        status_bar.showMessage(f"{APP_NAME} v{APP_VERSION} — NVIDIA Linux Launcher — Ready")
        self.setStatusBar(status_bar)

        self._check_for_updates()

    def _check_for_updates(self):
        """Fire a background update check against GitHub releases."""
        self._update_worker = UpdateCheckWorker(self)
        self._update_worker.update_available.connect(self._on_update_found)
        self._update_worker.start()

    def _on_update_found(self, release):
        self._play_tab._update_banner.show_update(release)
        self.statusBar().showMessage(
            f"{APP_NAME} v{APP_VERSION} — Update available: {release.version}", 10000
        )


def main():
    """Entry point for the CachyVI launcher."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(GLOBAL_STYLE)

    window = CachyVIWindow()
    window.show()

    sys.exit(app.exec())
