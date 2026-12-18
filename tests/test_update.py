"""Updating from GitHub releases. No network: GitHub is faked, and nothing is installed."""

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QTimer, QUrl

from fiona import update
from fiona.update import Updater, asset_name, is_newer, parse_sums, parse_version, pick

NAMES = ["Fiona-Setup-2.1.0.exe", "Fiona-2.1.0-mac-apple-silicon.dmg", "Fiona-2.1.0-mac-intel.dmg",
         "Fiona-2.1.0-x86_64.AppImage", "SHA256SUMS"]


def release(tag="v2.1.0", names=NAMES, **extra):
    return dict({"tag_name": tag, "draft": False, "prerelease": False,
                 "assets": [{"name": n, "browser_download_url": f"https://github.com/dl/{n}", "size": 4}
                            for n in names]}, **extra)


def test_versions():
    assert parse_version("v2.1.0") == parse_version("2.1.0")
    assert parse_version("dev-1a2b3c4") is None
    assert is_newer(parse_version("2.10.0"), "2.9.1")         # not a string comparison
    assert not is_newer(parse_version("2.0.0"), "2.0.0")
    assert not is_newer(parse_version("3.0.0"), "dev-1a2b3c4")


@pytest.mark.parametrize("system, machine, name", [
    ("win32", "AMD64", "Fiona-Setup-2.1.0.exe"),
    ("darwin", "arm64", "Fiona-2.1.0-mac-apple-silicon.dmg"),
    ("darwin", "x86_64", "Fiona-2.1.0-mac-intel.dmg"),
    ("linux", "x86_64", "Fiona-2.1.0-x86_64.AppImage"),
    ("linux", "aarch64", None),                                # no ARM AppImage is built
])
def test_the_right_file_for_each_computer(system, machine, name):
    assert asset_name(parse_version("2.1.0"), system, machine) == name


def test_pick():
    found = pick(release(), "darwin", "arm64")
    assert found["name"] == "Fiona-2.1.0-mac-apple-silicon.dmg"
    assert found["sums_url"].endswith("/SHA256SUMS") and found["size"] == 4


@pytest.mark.parametrize("rel", [
    release(names=NAMES[:-1]),                                 # no checksums: never offered
    release(names=NAMES[1:]),                                  # nothing for Windows
    release(draft=True),
    release(prerelease=True),
    release(tag="nightly"),
    {"message": "API rate limit exceeded"},
    [],
])
def test_releases_she_wont_offer(rel):
    assert pick(rel, "win32", "AMD64") is None


def test_parse_sums():
    a, b = "a" * 64, "B" * 64
    assert parse_sums(f"{a}  Fiona-Setup-2.1.0.exe\n{b} *Fiona-2.1.0-x86_64.AppImage\nrubbish\n") == {
        "Fiona-Setup-2.1.0.exe": a, "Fiona-2.1.0-x86_64.AppImage": "b" * 64}


# ---------------------------------------------------------------- check and fetch

class FakeNet:
    """GitHub, as far as the updater can tell."""
    def __init__(self, routes):
        self.routes = routes              # url: (bytes, status, err)
        self.got = []

    def get(self, url, callback, headers=None, timeout_ms=20000):
        self.got.append(url)
        callback(*self.routes.get(url, (b"", 404, "not found")))

    def download(self, url, path, callback, timeout_ms=60000):
        data, status, err = self.routes.get(url, (b"", 404, "not found"))
        Path(path).write_bytes(data)
        callback(hashlib.sha256(data).hexdigest(), len(data), status, err)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(update, "asset_name", lambda v, s=None, m=None: f"Fiona-Setup-{v}.exe")


def github(file_bytes=b"good", sums=None, rel=None):
    name = "Fiona-Setup-2.1.0.exe"
    sums = sums if sums is not None else f"{hashlib.sha256(b'good').hexdigest()}  {name}\n".encode()
    return FakeNet({
        update.LATEST_URL: (json.dumps(rel or release()).encode(), 200, None),
        "https://github.com/dl/SHA256SUMS": (sums, 200, None),
        f"https://github.com/dl/{name}": (file_bytes, 200, None),
    })


def test_check_finds_a_newer_release(windows, monkeypatch):
    monkeypatch.setattr(update, "__version__", "2.0.0")
    got = []
    u = Updater(github())
    u.check(lambda found, err: got.append((found, err)))
    assert got[0][1] is None and str(got[0][0]["version"]) == "2.1.0"
    assert u.found is got[0][0]


def test_check_when_up_to_date(windows, monkeypatch):
    monkeypatch.setattr(update, "__version__", "2.1.0")
    got = []
    Updater(github()).check(lambda found, err: got.append((found, err)))
    assert got == [(None, None)]


def test_check_offline():
    got = []
    Updater(FakeNet({})).check(lambda found, err: got.append((found, err)))
    assert got[0][0] is None and got[0][1]


def test_fetch_checks_the_download(windows, config_home):
    u = Updater(github())
    found = pick(release())
    got = []
    u.fetch(found, lambda path, err: got.append((path, err)))
    path, err = got[0]
    assert err is None and path.read_bytes() == b"good"
    assert not u.busy


@pytest.mark.parametrize("net", [
    github(file_bytes=b"evil"),                                    # doesn't match the checksum
    github(file_bytes=b"goodX"),
    github(sums=b"0" * 64 + b"  Fiona-Setup-2.1.0.exe\n"),
    github(sums=b"nothing useful"),                                # file not listed
])
def test_a_bad_download_is_thrown_away(windows, config_home, net):
    u = Updater(net)
    got = []
    u.fetch(pick(release()), lambda path, err: got.append((path, err)))
    assert got[0][0] is None and got[0][1]
    assert not any((config_home / "Fiona").rglob("*.exe")) and not any((config_home / "fiona").rglob("*.exe"))


def test_net_download_streams_and_hashes(qapp, tmp_path):
    from fiona.senses import Net
    src = tmp_path / "src.bin"
    src.write_bytes(os.urandom(300_000))
    dst = tmp_path / "dst.bin"
    got = []
    loop = QEventLoop()
    net = Net()                      # held, or its network manager goes with it
    net.download(QUrl.fromLocalFile(str(src)).toString(), dst,
                   lambda digest, size, status, err: (got.append((digest, size, err)), loop.quit()))
    QTimer.singleShot(10_000, loop.quit)
    loop.exec()
    assert got == [(hashlib.sha256(src.read_bytes()).hexdigest(), 300_000, None)]
    assert dst.read_bytes() == src.read_bytes()


# ---------------------------------------------------------------- can she, and installing

def test_from_source_she_says_use_git(monkeypatch):
    monkeypatch.setattr(update, "FROZEN", False)
    assert "git pull" in update.why_not()


def test_dev_builds_dont_update(monkeypatch):
    monkeypatch.setattr(update, "FROZEN", True)
    monkeypatch.setattr(update, "__version__", "dev-1a2b3c4")
    assert update.why_not()


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(update, "_detached", calls.append)
    return calls


def test_windows_install_runs_the_installer_silently(monkeypatch, launched, tmp_path):
    monkeypatch.setattr(update, "IS_WIN", True)
    monkeypatch.setattr(update, "IS_MAC", False)
    monkeypatch.setattr(update, "IS_LINUX", False)
    quit_now, msg = update.install(tmp_path / "Fiona-Setup-2.1.0.exe")
    assert quit_now and msg is None
    args = launched[0]
    assert args[0].endswith("Fiona-Setup-2.1.0.exe")
    assert "/VERYSILENT" in args and "/MERGETASKS=!startup" in args


def test_mac_install_swaps_the_app(monkeypatch, launched, tmp_path):
    app = tmp_path / "Fiona.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    monkeypatch.setattr(update, "IS_WIN", False)
    monkeypatch.setattr(update, "IS_MAC", True)
    monkeypatch.setattr(sys, "executable", str(app / "Contents" / "MacOS" / "Fiona"))
    quit_now, msg = update.install(tmp_path / "new.dmg")
    assert quit_now and msg is None
    assert launched[0][:3] == ["/bin/sh", "-c", update.MAC_SWAP]
    assert launched[0][-2:] == [str(tmp_path / "new.dmg"), str(app.resolve())]


def test_linux_install_replaces_the_appimage(monkeypatch, launched, tmp_path):
    image = tmp_path / "Fiona-2.0.0-x86_64.AppImage"
    image.write_bytes(b"old")
    monkeypatch.setenv("APPIMAGE", str(image))
    for flag, on in (("IS_WIN", False), ("IS_MAC", False), ("IS_LINUX", True)):
        monkeypatch.setattr(update, flag, on)
    new = update.destination("Fiona-2.1.0-x86_64.AppImage")
    assert new.parent == tmp_path                         # downloaded next to it
    new.write_bytes(b"new")
    quit_now, msg = update.install(new)
    assert quit_now and msg is None
    assert image.read_bytes() == b"new" and not new.exists()
    assert launched[0][-1] == str(image)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")
@pytest.mark.parametrize("script", [update.MAC_SWAP, update.RELAUNCH])
def test_install_scripts_parse(script):
    import subprocess
    assert subprocess.run(["/bin/sh", "-n", "-c", script]).returncode == 0


# ---------------------------------------------------------------- her side of it

def found_210():
    return pick(release(), "win32", "AMD64")


def test_she_offers_an_update_once_a_day(cat, clock, live, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    cat.updater.check = lambda done: done(found_210(), None)
    cat.updater.found = found_210()
    live(3 * 60 + 2)
    offers = [s for s in cat.said if s.startswith("There's a newer me (2.1.0)")]
    assert len(offers) == 1
    assert cat.bubble["action"] == cat.update_now or cat.queue
    live(60 * 60)
    assert len([s for s in cat.said if s.startswith("There's a newer me")]) == 1


def test_no_daily_check_when_turned_off(cat, clock, live, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    checks = []
    cat.updater.check = lambda done: checks.append(1)
    cat.cfg["auto_update"] = False
    live(10 * 60)
    assert checks == []
    cat.cfg["auto_update"] = True
    live(10 * 60)
    assert checks == [1]


def test_not_during_focus(cat, clock, live, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    cat.updater.check = lambda done: done(found_210(), None)
    cat.start_focus(25)
    live(10 * 60)
    assert not any(s.startswith("There's a newer me") for s in cat.said)


def test_clicking_fetches_installs_and_quits(cat, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    cat.updater.found = found_210()
    fetched, installed, quits = [], [], []
    cat.updater.fetch = lambda found, done: (fetched.append(found), done(Path("x.exe"), None))
    monkeypatch.setattr(update, "install", lambda p: (installed.append(p), (True, None))[1])
    monkeypatch.setattr("fiona.cat.QTimer.singleShot", lambda ms, fn: quits.append(fn))
    cat.update_now()
    assert fetched and installed == [Path("x.exe")]
    assert quits == [cat.app.quit]


def test_a_failed_download_is_explained_and_she_stays(cat, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    cat.updater.found = found_210()
    cat.updater.fetch = lambda found, done: done(None, "The download didn't check out, so I've thrown it away.")
    monkeypatch.setattr(update, "install", lambda p: pytest.fail("installed a bad download"))
    cat.update_now()
    assert "The download didn't check out, so I've thrown it away." in cat.said + [q["text"] for q in cat.queue]


def test_check_now_from_settings(cat, monkeypatch):
    monkeypatch.setattr(update, "why_not", lambda: None)
    cat.updater.check = lambda done: done(None, None)
    notes = []
    cat.check_updates_now(notes.append)
    assert notes[0] == "Looking..." and notes[-1].startswith("You've got the latest")


def test_check_now_from_source(cat):
    notes = []
    cat.check_updates_now(notes.append)        # tests run from source
    assert "git pull" in notes[-1]


def test_windows_uses_its_own_tls(qapp):
    # 2.1.0 crashed on its first HTTPS request with OpenSSL DLLs from the build machine
    from PySide6.QtNetwork import QSslSocket
    from fiona.senses import Net
    from fiona.store import IS_WIN
    net = Net()
    if IS_WIN:
        assert QSslSocket.activeBackend() == "schannel"
    assert net


def test_crash_log_records_uncaught_errors(monkeypatch):
    import sys
    from fiona import app, store
    import threading
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    app.crash_log()
    try:
        raise ValueError("a test error")
    except ValueError:
        sys.excepthook(*sys.exc_info())
    text = (store.config_dir() / "crash.log").read_text(encoding="utf-8")
    assert "Fiona" in text and "ValueError: a test error" in text
    import faulthandler
    faulthandler.enable(sys.__stderr__)
    threading.excepthook = threading.__excepthook__
    getattr(app.crash_log, "file", None) and app.crash_log.file.close()


def test_network_callback_errors_reach_the_crash_log(monkeypatch):
    # The packaged app has no console: a print() here used to vanish
    import sys
    from PySide6.QtNetwork import QNetworkReply
    from fiona.senses import Net
    seen = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: seen.append(a[0]))

    class Reply:
        def readAll(self): return b"{}"
        def attribute(self, _): return 200
        def error(self): return QNetworkReply.NoError
        def deleteLater(self): pass
    Net._done(Reply(), lambda *a: {}["missing"])
    assert seen == [KeyError]
