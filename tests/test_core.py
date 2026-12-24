import json
import shutil
import time
import zipfile

import pytest

from conftest import make_exe
from src.core import engine, history, preflight, runners
from src.mods.manager import BACKUP, ModError, ModManager
from src.saves.manager import SaveManager
from src.utils.config import DEFAULTS, Config

# Starts a process that Linux names "game.exe", as Wine does.
RUN_GAME = 'cp "$(command -v sleep)" "$STEAM_COMPAT_DATA_PATH/game.exe"; "$STEAM_COMPAT_DATA_PATH/game.exe" {} ; '


# -- preflight ---------------------------------------------------------------

def test_normal_game_passes(tmp_path):
    info = preflight.inspect(make_exe(tmp_path / "a.exe", ("KERNEL32.dll", "d3d12.dll")))
    assert info.ok and info.bits == 64 and info.imports == ["kernel32.dll", "d3d12.dll"]


@pytest.mark.parametrize("kw", [{"imports": ("d3d12_xs.dll",)}, {"extra": b"x64/Gaming.Xbox.Scarlett.x64/a.pdb"}])
def test_console_build_is_named_as_such(tmp_path, kw):
    info = preflight.inspect(make_exe(tmp_path / "a.exe", **kw))
    assert not info.ok and info.kind == "console"


@pytest.mark.parametrize("data", [b"", b"MZ", b"\x7fELF" + b"\0" * 200, b"MZ" + b"\xff" * 400])
def test_junk_is_refused_without_crashing(tmp_path, data):
    (tmp_path / "a.exe").write_bytes(data)
    assert preflight.inspect(tmp_path / "a.exe").kind == "invalid"


# -- launching ---------------------------------------------------------------

def test_successful_session(config, proton):
    proton("echo hello from proton; " + RUN_GAME.format(2))
    seen, started = [], []
    out = engine.Session(config, on_line=seen.append, on_started=lambda: started.append(1)).run()
    assert out.ok and out.exit_code == 0 and started == [1] and out.seconds >= 1
    assert "hello from proton" in seen and "hello from proton" in out.log_file.read_text()
    assert history.load()[0]["game"] == config.game_name


def test_missing_dll_is_explained(config, proton):
    proton('echo "err:module:import_dll Library MSVCP140.dll (which is needed by L\\"Z:game.exe\\") not found" >&2; exit 53')
    out = engine.Session(config).run()
    assert not out.ok and out.exit_code == 53 and "MSVCP140.dll" in out.detail


def test_clean_exit_without_a_game_is_not_success(config, proton):
    proton("exit 0")
    out = engine.Session(config).run()
    assert not out.ok and out.title == "The game never opened"


def test_console_build_never_reaches_proton(config, proton, tmp_path):
    proton(f"touch {tmp_path}/ran")
    make_exe(config.executable, ("d3d12_xs.dll",))
    out = engine.Session(config).run()
    assert out.kind == "console" and not (tmp_path / "ran").exists() and not config.prefix.exists()


def test_stop_closes_the_game_and_removes_mods(config, proton, tmp_path):
    proton(RUN_GAME.format(60))
    src = tmp_path / "mod"
    src.mkdir()
    (src / "extra.txt").write_text("mod")
    mods = ModManager()
    mod = mods.install(src)
    added = config.executable.parent / "extra.txt"
    during = []
    session = engine.Session(config, on_started=lambda: (during.append(added.exists()), session.stop()))
    t0 = time.monotonic()
    out = session.run()
    ModManager().remove(mod.id)
    assert out.ok and time.monotonic() - t0 < 20
    assert during == [True] and not added.exists()


def test_a_helper_holding_the_pipe_does_not_hang(config, proton):
    proton("setsid sleep 40 & exit 3")
    t0 = time.monotonic()
    out = engine.Session(config).run()
    assert not out.ok and time.monotonic() - t0 < 15


def test_no_proton(config, monkeypatch):
    monkeypatch.setattr(runners, "find_runners", lambda: [])
    assert "Proton" in engine.Session(config).run().title


# -- environment -------------------------------------------------------------

def test_env_leaves_proton_in_charge(config, proton):
    runner = runners.Runner("p", proton("exit 0"))
    env = engine.build_env(config, runner, use_umu=False)
    for bad in ("WINEDLLOVERRIDES", "VK_ICD_FILENAMES", "VK_LAYER_PATH", "PROTON_LOG"):
        assert bad not in env
    assert env["WINEDEBUG"] == "fixme-all" and env["PROTON_ENABLE_NVAPI"] == "1"
    umu = engine.build_env(config, runner, use_umu=True)
    assert umu["WINEPREFIX"] == str(config.prefix) and umu["PROTONPATH"] == str(runner.path)


def test_appimage_libraries_do_not_leak(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_x")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_x/usr/lib:/opt/mine")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/.mount_x/plugins")
    monkeypatch.setenv("PYTHONHOME", "/tmp/.mount_x")
    env = engine.clean_environ()
    assert env["LD_LIBRARY_PATH"] == "/opt/mine" and "QT_PLUGIN_PATH" not in env and "PYTHONHOME" not in env


def test_runner_order():
    names = ["Proton 9.0", "GE-Proton10-9", "Proton - Experimental", "GE-Proton10-25", "Proton-CachyOS Latest"]
    assert sorted(names, key=runners._rank) == ["Proton-CachyOS Latest", "GE-Proton10-25", "GE-Proton10-9",
                                                "Proton - Experimental", "Proton 9.0"]


# -- mods --------------------------------------------------------------------

@pytest.fixture
def modded(tmp_path):
    game = tmp_path / "game"
    (game / "data").mkdir(parents=True)
    (game / "data/a.txt").write_text("original")
    manager = ModManager(tmp_path / "mods")
    for name, text in (("one", "1"), ("two", "2")):
        d = tmp_path / name
        (d / "data").mkdir(parents=True)
        (d / "data/a.txt").write_text(text)
        (d / f"new/{name}").mkdir(parents=True)
        (d / f"new/{name}/f").write_text(text)
        manager.install(d)
    return manager, game


def listing(folder):
    return {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob("*") if p.is_file()}


def test_mods_apply_in_order_and_leave_no_trace(modded):
    manager, game = modded
    before = listing(game)
    assert manager.deploy(game) == 3 and (game / "data/a.txt").read_text() == "2"
    manager.restore(game)
    assert listing(game) == before and not (game / "new").exists() and not (game / BACKUP).exists()


def test_interrupted_deploy_is_undone(modded, monkeypatch):
    manager, game = modded
    before = listing(game)
    monkeypatch.setattr(shutil, "copy2", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        manager.deploy(game)
    monkeypatch.undo()
    manager.restore(game)
    assert listing(game) == before


def test_damaged_journal_keeps_the_originals(modded):
    manager, game = modded
    manager.deploy(game)
    (game / BACKUP / "journal.json").write_text("{oops")
    with pytest.raises(OSError):
        manager.restore(game)
    assert (game / BACKUP / "files/data/a.txt").read_text() == "original"


def test_zip_cannot_escape(tmp_path):
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as z:
        z.writestr("../../evil.txt", "x")
    with pytest.raises(ModError):
        ModManager(tmp_path / "mods").install(tmp_path / "evil.zip")


# -- saves -------------------------------------------------------------------

def test_restore_replaces_saves_and_can_be_undone(config, tmp_path):
    folder = tmp_path / "saves"
    folder.mkdir()
    config.set("saves_path", str(folder))
    saves = SaveManager(config)
    (folder / "slot1").write_text("old")
    saves.snapshot("first")
    (folder / "slot1").write_text("new")
    (folder / "slot2").write_text("later")
    saves.restore(saves.snapshots()[0])
    assert listing(folder) == {"slot1": "old"}
    saves.restore(saves.snapshots()[0])         # the automatic "Before restore" copy
    assert listing(folder) == {"slot1": "new", "slot2": "later"}


def test_automatic_backup_skips_unchanged(config, tmp_path):
    folder = tmp_path / "saves"
    folder.mkdir()
    (folder / "s").write_text("x")
    config.set("saves_path", str(folder))
    assert SaveManager(config).snapshot("a", automatic=True)
    assert SaveManager(config).snapshot("a", automatic=True) is None


# -- settings and history ----------------------------------------------------

def test_settings_never_change_the_defaults(tmp_path):
    before = json.dumps(DEFAULTS)
    Config(tmp_path / "a.json").set("nvidia.dlss", False)
    assert json.dumps(DEFAULTS) == before and Config(tmp_path / "b.json").get("nvidia.dlss") is True


def test_broken_and_old_settings_load(tmp_path):
    (tmp_path / "a.json").write_text("{nope")
    assert Config(tmp_path / "a.json").get("runner") == "auto" and (tmp_path / "a.json.broken").exists()
    (tmp_path / "b.json").write_text('{"launch_args": ["-a", "-b"], "vulkan": {"hdr": true}}')
    assert Config(tmp_path / "b.json").get("launch_args") == "-a -b"


def test_mangohud_log(tmp_path):
    rows = "os,cpu\nCachyOS,x\nfps,frametime,cpu_load\n" + "100,10,5\n" * 99 + "20,50,5\n"
    (tmp_path / "game.csv").write_text(rows)
    perf = history.parse_mangohud(tmp_path)
    assert perf["low"] == 20 and 95 < perf["avg"] < 97


# -- the window --------------------------------------------------------------

def test_window_play_cycle(config, proton):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from src.ui.app import MainWindow

    def spin(ms):       # a real event loop, which lets worker threads run like app.exec() does
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    proton(RUN_GAME.format(2))
    w = MainWindow(config, check_updates=False)
    w.show()
    for i in range(w.stack.count()):
        w.stack.setCurrentIndex(i)
        app.processEvents()
    w.home._on_play()
    assert w.home.busy
    states, end = {w.home._play.text()}, time.monotonic() + 20
    while w.home.busy and time.monotonic() < end:
        spin(50)
        states.add(w.home._play.text())
    assert w.home._failure.isHidden(), (w.home._fail_title.text(), w.home._fail_detail.text())
    assert states >= {"Cancel", "Stop game"} and w.home._play.text() == "Play"
    make_exe(config.executable, ("d3d12_xs.dll",))
    w.home._on_play()
    while w.home.busy and time.monotonic() < end + 10:
        spin(50)
    assert not w.home._failure.isHidden() and "Xbox" in w.home._fail_title.text()
    w.close()


def test_rename_keeps_the_prefix_and_new_game_starts_clean(config, tmp_path):
    before = config.prefix
    config.set("game_name", "Something Else")
    config.set("saves_path", str(tmp_path))
    assert config.prefix == before
    config.set_executable(make_exe(tmp_path / "Other" / "o.exe"))
    assert config.prefix != before and config.get("saves_path") == ""
