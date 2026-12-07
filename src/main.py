"""MangoDash — Desktop entry point (Edge WebView2 via pywebview)."""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

# Ensure src/ is on sys.path both in dev and PyInstaller frozen bundle
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    SRC_DIR = BASE_DIR / "src"
else:
    SRC_DIR = Path(__file__).resolve().parent
    BASE_DIR = SRC_DIR.parent

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import webview  # noqa: E402

from api import MangoDashAPI  # noqa: E402
from version import APP_USER_MODEL_ID, APP_VERSION  # noqa: E402


def _set_windows_app_id() -> None:
    """Bind process to a fixed AppUserModelID so taskbar pins survive upgrades."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def main() -> None:
    _set_windows_app_id()
    ui_index = SRC_DIR / "ui" / "index.html"
    api = MangoDashAPI()

    window = webview.create_window(
        title=f"MangoDash v{APP_VERSION} — 업무현황 대시보드",
        url=ui_index.as_uri(),
        js_api=api,
        width=1360,
        height=860,
        min_size=(1020, 660),
        background_color="#FFFDF9",
        text_select=True,
    )
    api.attach_window(window)

    def _on_closed() -> None:
        api.shutdown()

    window.events.closed += _on_closed

    # Use Edge Chromium (WebView2) on Windows
    icon_path = BASE_DIR / "assets" / "MangoDash.ico"
    kwargs = {"gui": "edgechromium", "debug": False}
    if icon_path.exists():
        kwargs["icon"] = str(icon_path)

    try:
        webview.start(**kwargs)
    except TypeError:
        # Older pywebview versions may not accept icon in start()
        kwargs.pop("icon", None)
        webview.start(**kwargs)


if __name__ == "__main__":
    main()
