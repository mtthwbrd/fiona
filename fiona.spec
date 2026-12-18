# PyInstaller spec for Fiona. Build with:  pyinstaller --noconfirm fiona.spec
# Expects icons in build/ (python run_fiona.py --icon build/fiona.ico etc).
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

VERSION = os.environ.get("VERSION", "dev")
icon = {"win32": "build/fiona.ico", "darwin": "build/fiona.icns"}.get(sys.platform)

a = Analysis(
    ["run_fiona.py"],
    pathex=["."],
    datas=collect_data_files("tzdata"),
    hiddenimports=collect_submodules("recurring_ical_events")
    + collect_submodules("icalendar") + ["x_wr_timezone", "PySide6.QtDBus"],
    excludes=["tkinter", "unittest", "pydoc_data"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Fiona", console=False,
          icon=icon, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Fiona", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="Fiona.app", icon=icon, bundle_identifier="com.fiona.desktoppet",
                 info_plist={"LSUIElement": True, "NSHighResolutionCapable": True,
                             "CFBundleShortVersionString": VERSION.lstrip("v")})
