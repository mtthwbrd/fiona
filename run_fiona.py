"""Launcher for running from source (python run_fiona.py) and for PyInstaller."""
from fiona.boot import prepare

prepare()

from fiona.app import main  # noqa: E402

main()
