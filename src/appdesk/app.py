"""Application bootstrap for App Desk."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from appdesk.config import AppConfig
from appdesk.logging_config import configure_logging
from appdesk.ui.main_window import MainWindow
from appdesk.ui.theme import apply_theme


def _ensure_event_loop() -> asyncio.AbstractEventLoop:
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop


def main() -> None:
    """Run Qt event loop."""
    configure_logging()
    config = AppConfig.load(Path.cwd())

    app = QApplication(sys.argv)
    app.setApplicationName("App Desk")
    app.setOrganizationName("AppDesk")
    apply_theme(app)

    loop = _ensure_event_loop()
    window = MainWindow(config=config, loop=loop)
    window.show()

    sys.exit(app.exec())
