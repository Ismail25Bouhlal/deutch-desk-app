"""Qt main window layout."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtWidgets import QMainWindow, QTabWidget

from appdesk.config import AppConfig
from appdesk.core.auto_apply.engine import AutoApplyEngine
from appdesk.ui.widgets.applications import ApplicationsWidget
from appdesk.ui.widgets.dashboard import DashboardWidget
from appdesk.ui.widgets.documents import DocumentsWidget
from appdesk.ui.widgets.search import SearchWidget


class MainWindow(QMainWindow):
    def __init__(self, *, config: AppConfig, loop: asyncio.AbstractEventLoop, parent: Optional[QMainWindow] = None) -> None:
        super().__init__(parent)
        self.config = config
        self.loop = loop
        self.auto_engine = AutoApplyEngine()
        self.auto_engine.start()

        self.setWindowTitle("App Desk")
        self.resize(1200, 800)

        self.tabs = QTabWidget(self)
        self.tabs.setContentsMargins(24, 12, 24, 24)
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBarAutoHide(False)
        self.tabs.setStyleSheet("QTabWidget::pane { border: none; margin-top: 12px; }")
        self.setCentralWidget(self.tabs)

        self.dashboard = DashboardWidget(config=config, loop=loop)
        self.tabs.addTab(self.dashboard, "Dashboard")

        self.documents_widget = DocumentsWidget(config=config, loop=loop)
        self.tabs.addTab(self.documents_widget, "Documents")

        self.search_widget = SearchWidget(config=config, loop=loop)
        self.tabs.addTab(self.search_widget, "Search")

        self.applications_widget = ApplicationsWidget(engine=self.auto_engine)
        self.tabs.addTab(self.applications_widget, "Applications")
    def closeEvent(self, event) -> None:  # type: ignore[override]
        if hasattr(self, "applications_widget"):
            self.applications_widget.stop()
        self.auto_engine.shutdown()
        super().closeEvent(event)
