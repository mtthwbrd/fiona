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
if sys.platform == "win32":
    # Qt uses Windows' own TLS there (senses.use_native_tls). OpenSSL DLLs that
    # PyInstaller picks up from the build machine crashed 2.1.0, so leave them out.
    a.binaries = [b for b in a.binaries
                  if not os.path.basename(b[0]).lower().startswith(("libssl-3-x64", "libcrypto-3-x64"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Fiona", console=False,
          icon=icon, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Fiona", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="Fiona.app", icon=icon, bundle_identifier="com.fiona.desktoppet",
                 info_plist={"LSUIElement": True, "NSHighResolutionCapable": True,
                             "CFBundleShortVersionString": VERSION.lstrip("v")})
