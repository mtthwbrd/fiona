"""Updating herself from the latest GitHub release.

The check and the download go through Net, so they never block her. A
release is only offered if it has a SHA256SUMS file listing the file for this
computer. The download has to match that checksum before anything is
installed, and nothing installs until you click.

Installing is whatever each OS does natively:
- Windows: run the Inno Setup installer silently. It closes her, installs,
  and starts her again.
- macOS: a small script waits for her to quit, swaps the new Fiona.app in
  from the disk image, and opens it. If the app can't be replaced (say it's
  owned by another user), the disk image opens for dragging in by hand.
- Linux: the new AppImage replaces the old file, and a script starts it once
  she has quit.
"""

import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from packaging.version import InvalidVersion, Version

from . import __version__
from .store import FROZEN, IS_LINUX, IS_MAC, IS_WIN, config_dir

REPO = "mtthwbrd/fiona"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
SUMS = "SHA256SUMS"


def parse_version(text):
    """'v2.1.0' or '2.1.0' to a Version. None for dev builds ('dev-1a2b3c4') and junk."""
    try:
        return Version(str(text).strip().lstrip("vV"))
    except InvalidVersion:
        return None


def asset_name(version, system=None, machine=None):
    """The release file for this computer, as CI names them."""
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    if system == "win32":
        return f"Fiona-Setup-{version}.exe"
    if system == "darwin":
        arch = "apple-silicon" if machine in ("arm64", "aarch64") else "intel"
        return f"Fiona-{version}-mac-{arch}.dmg"
    if system.startswith("linux") and machine in ("x86_64", "amd64"):
        return f"Fiona-{version}-x86_64.AppImage"
    return None


def parse_sums(text):
    """sha256sum output ('<hex>  <name>', or '<hex> *<name>') to {name: hex}."""
    out = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and len(parts[0]) == 64:
            out[parts[1].lstrip("*").strip()] = parts[0].lower()
    return out


def pick(release, system=None, machine=None):
    """From the GitHub API's release JSON, the update for this computer:
    {"version", "name", "url", "size", "sums_url"}, or None."""
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    version = parse_version(release.get("tag_name", ""))
    if version is None:
        return None
    name = asset_name(version, system, machine)
    assets = {a.get("name"): a for a in release.get("assets") or [] if isinstance(a, dict)}
    if not name or name not in assets or SUMS not in assets:
        return None
    a = assets[name]
    return {"version": version, "name": name, "url": a.get("browser_download_url", ""),
            "size": int(a.get("size") or 0), "sums_url": assets[SUMS].get("browser_download_url", "")}


def is_newer(candidate, current=None):
    now = parse_version(current if current is not None else __version__)
    return now is not None and candidate is not None and candidate > now


def why_not():
    """None if this copy can update itself, else the reason it can't."""
    if not FROZEN:
        return "You're running me from source. git pull gets the latest."
    if parse_version(__version__) is None:
        return "This is a test build, so I don't update myself."
    if IS_LINUX:
        image = os.environ.get("APPIMAGE")
        if not image:
            return "I can only update myself from the AppImage."
        if not os.access(Path(image).parent, os.W_OK):
            return f"I'm not allowed to change {Path(image).name}."
    if not (IS_WIN or IS_MAC or IS_LINUX):
        return "I don't know how to update on this computer."
    return None


def destination(name):
    if IS_LINUX and os.environ.get("APPIMAGE"):
        # Next to the AppImage, so installing is a rename, not a 70 MB copy
        return Path(os.environ["APPIMAGE"]).with_name(f".{name}.part")
    d = config_dir() / "updates"
    d.mkdir(exist_ok=True)
    return d / name


def clear_downloads():
    """Leftovers from an update that's been installed or abandoned."""
    d = config_dir() / "updates"
    files = list(d.iterdir()) if d.is_dir() else []
    if IS_LINUX and os.environ.get("APPIMAGE"):
        files += Path(os.environ["APPIMAGE"]).parent.glob(".Fiona-*.AppImage.part")
    for f in files:
        try:
            f.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------
# Installing
# --------------------------------------------------------------------------

def _detached(args):
    """Start something that outlives her."""
    if IS_WIN:
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(args, creationflags=flags, close_fds=True)
    else:
        subprocess.Popen(args, start_new_session=True, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def app_bundle():
    """/Applications/Fiona.app when she's running from one."""
    p = Path(sys.executable).resolve()
    for parent in p.parents:
        if parent.suffix == ".app":
            return parent
    return None


MAC_SWAP = r"""
pid=$1; dmg=$2; app=$3
while kill -0 "$pid" 2>/dev/null; do sleep 0.5; done
mnt=$(mktemp -d) || exit 1
if hdiutil attach -nobrowse -readonly -mountpoint "$mnt" "$dmg" >/dev/null; then
    if [ -d "$mnt/Fiona.app" ] && ditto "$mnt/Fiona.app" "$app.new"; then
        rm -rf "$app.old"
        if mv "$app" "$app.old"; then
            if mv "$app.new" "$app"; then rm -rf "$app.old"; else mv "$app.old" "$app"; fi
        fi
    fi
    hdiutil detach "$mnt" >/dev/null
fi
rm -rf "$app.new"
rmdir "$mnt" 2>/dev/null
rm -f "$dmg"
open "$app"
"""

RELAUNCH = r"""
pid=$1; shift
while kill -0 "$pid" 2>/dev/null; do sleep 0.5; done
exec "$@"
"""


def install(path):
    """Starts installing the downloaded file. Returns (quit_now, message).
    If quit_now, she must quit straight away so the new version can take over."""
    path = Path(path)
    pid = str(os.getpid())
    if IS_WIN:
        # /MERGETASKS="!startup" leaves "Start when I log in" as she has it, rather
        # than the installer's default. The installer starts her again when silent.
        _detached([str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                   "/CLOSEAPPLICATIONS", "/MERGETASKS=!startup"])
        return True, None
    if IS_MAC:
        app = app_bundle()
        if app and os.access(app.parent, os.W_OK) and os.access(app, os.W_OK):
            _detached(["/bin/sh", "-c", MAC_SWAP, "fiona-update", pid, str(path), str(app)])
            return True, None
        subprocess.Popen(["open", str(path)])
        return False, "I can't replace myself here. Drag the new me into Applications."
    if IS_LINUX:
        target = Path(os.environ["APPIMAGE"])
        try:
            path.chmod(0o755)
            os.replace(path, target)         # safe while running: the old one stays mounted
        except OSError as e:
            return False, f"I couldn't replace {target.name}: {e.strerror or e}"
        _detached(["/bin/sh", "-c", RELAUNCH, "fiona-update", pid, str(target)])
        return True, None
    return False, "I don't know how to update on this computer."


# --------------------------------------------------------------------------
# Checking and fetching
# --------------------------------------------------------------------------

class Updater:
    def __init__(self, net):
        self.net = net
        self.found = None          # pick() of a newer release, once one has been seen
        self.busy = False

    def check(self, done):
        """done(found or None, error or None), on the UI thread."""
        def got(data, status, err):
            if err or status != 200:
                return done(None, "I couldn't reach GitHub just now.")
            try:
                found = pick(json.loads(data))
            except ValueError:
                return done(None, "GitHub said something I didn't understand.")
            self.found = found if found and is_newer(found["version"]) else None
            done(self.found, None)
        self.net.get(LATEST_URL, got, headers={"Accept": "application/vnd.github+json"})

    def fetch(self, found, done):
        """Downloads the update and checks it against SHA256SUMS.
        done(path or None, error or None), on the UI thread."""
        if self.busy:
            return
        self.busy = True

        def finish(path, error):
            self.busy = False
            done(path, error)

        def got_sums(data, status, err):
            if err or status != 200:
                return finish(None, "I couldn't fetch the checksums.")
            want = parse_sums(data.decode("utf-8", "replace")).get(found["name"])
            if not want:
                return finish(None, "That release doesn't vouch for my file, so I'll leave it.")
            path = destination(found["name"])

            def got_file(digest, size, status, err):
                if err or status != 200 or digest != want or (found["size"] and size != found["size"]):
                    path.unlink(missing_ok=True)
                    return finish(None, "The download didn't check out, so I've thrown it away.")
                finish(path, None)
            self.net.download(found["url"], path, got_file)
        self.net.get(found["sums_url"], got_sums)
