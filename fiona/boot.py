"""Environment set-up that has to happen before Qt is imported."""
import os
import sys


def prepare():
    tool_run = any(a in sys.argv for a in ("--icon", "--preview", "--selftest"))
    if tool_run:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    elif (sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY")
          and "QT_QPA_PLATFORM" not in os.environ):
        # Native Wayland won't let an app place its own windows, so use XWayland
        os.environ["QT_QPA_PLATFORM"] = "xcb"
