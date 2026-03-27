"""Dashboard placeholder widget."""

from __future__ import annotations

import asyncio
from typing import Optional

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from appdesk.config import AppConfig
from appdesk.core.search.connectors.base import ConnectorAuthResult
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.connectors.registry import ConnectorRegistry
from appdesk.core.security.credential_store import CredentialStore
from appdesk.core.security.encryption import EncryptionManager
from appdesk.ui.widgets.components import AsyncWorker, CardFrame, CredentialsDialog, LoadingOverlay


class DashboardWidget(QWidget):
    CONNECTOR_DEFINITIONS = (
        {
            "slug": "arbeitsagentur",
            "name": "Bundesagentur für Arbeit",
            "description": "Official Jobbörse API feed maintained by BA",
            "mode": "API bridge",
        },
        {
            "slug": "kimeta",
            "name": "Kimeta",
            "description": "Aggregated apprenticeships via hybrid scrape",
            "mode": "Scraper",
        },
        {
            "slug": "ausbildung",
            "name": "Ausbildung.de",
            "description": "Deep partner listings for trainees",
            "mode": "Scraper",
            "supports_google": True,
            "supports_manual_login": True,
        },
        {
            "slug": "indeed",
            "name": "Indeed",
            "description": "High-volume job feed",
            "mode": "Scraper",
            "supports_google": True,
            "supports_manual_login": True,
        },
        {
            "slug": "jooble",
            "name": "Jooble.de",
            "description": "Aggregated German listings",
            "mode": "Scraper",
        },
        {
            "slug": "linkedin",
            "name": "LinkedIn",
            "description": "Network-driven auto apply",
            "mode": "API + web",
            "supports_google": True,
            "supports_manual_login": True,
        },
    )

    def __init__(self, *, config: AppConfig, loop: asyncio.AbstractEventLoop, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = config
        self.loop = loop
        encryption = EncryptionManager(config.encryption_key_path)
        self.credential_store = CredentialStore(config.credentials_path, encryption)
        self.registry = ConnectorRegistry()
        self.connector_context = ConnectorContext(
            config=config,
            credentials=self.credential_store,
            headless=True,
        )
        self.headful_context = ConnectorContext(
            config=config,
            credentials=self.credential_store,
            headless=False,
        )
        self._connector_status: dict[str, QLabel] = {}
        self._connector_buttons: dict[str, QPushButton] = {}
        self._connector_disconnect_buttons: dict[str, QPushButton] = {}
        self._connector_user_labels: dict[str, QLabel] = {}
        self._connector_tiles: list[tuple[str, CardFrame]] = []
        self._connections_grid: QGridLayout | None = None
        self._active_workers: set[AsyncWorker] = set()
        self._active_overlays: set[LoadingOverlay] = set()

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root_layout.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(24)

        hero_card = CardFrame()
        heading = QLabel("Automation cockpit")
        heading.setStyleSheet("font-size: 28px; font-weight: 700;")
        hero_sub = QLabel("role=muted")
        hero_sub.setText(
            "Secure dossier storage, federated job search, and hands-free applications—all in one place."
        )
        hero_card.card_layout.addWidget(heading)
        hero_card.card_layout.addWidget(hero_sub)
        cta = QPushButton("Start a job search →")
        hero_card.card_layout.addWidget(cta)
        hero_card.card_layout.addStretch()
        layout.addWidget(hero_card)

        stats_grid = QGridLayout()
        stats_grid.setSpacing(16)
        labels = [
            ("Documents", "Vaulted & encrypted"),
            ("Job sources", "Connectors enabled"),
            ("Applications", "Queue health"),
        ]
        for idx, (title, subtitle) in enumerate(labels):
            card = CardFrame()
            metric = QLabel("—")
            metric.setStyleSheet("font-size: 36px; font-weight: 700;")
            caption = QLabel(title)
            caption.setProperty("role", "muted")
            desc = QLabel(subtitle)
            desc.setProperty("role", "muted")
            card.card_layout.addWidget(metric)
            card.card_layout.addWidget(caption)
            card.card_layout.addWidget(desc)
            stats_grid.addWidget(card, 0, idx)
        layout.addLayout(stats_grid)

        layout.addWidget(self._build_connections_card())
        self._refresh_connector_status()

    def _build_connections_card(self) -> CardFrame:
        card = CardFrame()
        title = QLabel("Connections & logins")
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        subtitle = QLabel("Link each source once to unlock automatic searches and submissions.")
        subtitle.setProperty("role", "muted")
        card.card_layout.addWidget(title)
        card.card_layout.addWidget(subtitle)

        grid = QGridLayout()
        grid.setSpacing(16)
        self._connections_grid = grid
        self._connector_tiles.clear()

        for connector in self.CONNECTOR_DEFINITIONS:
            tile = CardFrame()
            tile.card_layout.setContentsMargins(16, 16, 16, 16)
            tile.card_layout.setSpacing(8)

            name = QLabel(connector["name"])
            name.setStyleSheet("font-size: 16px; font-weight: 600;")
            desc = QLabel(connector["description"])
            desc.setWordWrap(True)
            desc.setProperty("role", "muted")
            mode = QLabel(connector["mode"])
            mode.setProperty("role", "muted")

            tile.card_layout.addWidget(name)
            tile.card_layout.addWidget(desc)
            tile.card_layout.addWidget(mode)

            status = QLabel()
            status.setProperty("role", "muted")
            self._connector_status[connector["slug"]] = status

            action_row = QHBoxLayout()
            action_row.addWidget(status)
            action_row.addStretch()

            username_badge = QLabel()
            username_badge.setProperty("role", "muted")
            username_badge.setStyleSheet("font-weight: 600;")
            username_badge.setVisible(False)
            self._connector_user_labels[connector["slug"]] = username_badge
            action_row.addWidget(username_badge)

            login_btn = QPushButton("Login")
            login_btn.setMaximumWidth(130)
            login_btn.clicked.connect(lambda _=False, data=connector: self._handle_login_clicked(data))
            self._connector_buttons[connector["slug"]] = login_btn
            action_row.addWidget(login_btn)

            disconnect_btn = QPushButton("Disconnect")
            disconnect_btn.setMaximumWidth(130)
            disconnect_btn.setVisible(False)
            disconnect_btn.clicked.connect(
                lambda _=False, slug=connector["slug"]: self._handle_disconnect_clicked(slug)
            )
            self._connector_disconnect_buttons[connector["slug"]] = disconnect_btn
            action_row.addWidget(disconnect_btn)
            tile.card_layout.addLayout(action_row)
            self._connector_tiles.append((connector["slug"], tile))

        card.card_layout.addLayout(grid)
        self._relayout_connector_tiles()

        return card

    def resizeEvent(self, event: QResizeEvent) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._relayout_connector_tiles()

    def _relayout_connector_tiles(self) -> None:
        if not self._connections_grid or not self._connector_tiles:
            return

        while self._connections_grid.count():
            item = self._connections_grid.takeAt(0)
            if item and item.widget():
                # keep widget around for reinsert
                pass

        width = max(self.width(), 1)
        if width < 900:
            columns = 1
        elif width < 1400:
            columns = 2
        else:
            columns = 3

        # reset column stretch factors for responsive feel
        for col in range(4):
            self._connections_grid.setColumnStretch(col, 0)
        for col in range(columns):
            self._connections_grid.setColumnStretch(col, 1)

        for idx, (_, tile) in enumerate(self._connector_tiles):
            row = idx // columns
            col = idx % columns
            self._connections_grid.addWidget(tile, row, col)

    def _refresh_connector_status(self) -> None:
        for connector in self.CONNECTOR_DEFINITIONS:
            slug = connector["slug"]
            label = self._connector_status.get(slug)
            if not label:
                continue
            creds = self.credential_store.get(slug)
            if creds:
                updated = creds.get("updated_at", "")
                suffix = f" · {updated}" if updated else ""
                label.setText(f"Linked{suffix}")
                username = creds.get("profile_name") or creds.get("username")
                self._show_username(slug, username)
            else:
                label.setText("Not linked yet")
                self._show_login_button(slug)

    def _handle_login_clicked(self, connector: dict[str, str]) -> None:
        supports_google = connector.get("supports_google", False)
        supports_manual = connector.get("supports_manual_login", False)
        dialog = CredentialsDialog(
            connector_name=connector["name"],
            supports_google=supports_google,
            supports_manual=supports_manual,
            parent=self,
        )
        result = dialog.exec()
        if result != QDialog.Accepted:
            return
        if dialog.login_method == "google":
            QMessageBox.information(
                self,
                "Google sign-in",
                "A browser window will open for Google. Complete the sign-in flow there, then return here.",
            )
            credentials = {}
        elif dialog.login_method == "manual":
            QMessageBox.information(
                self,
                "Browser login",
                "A browser window will open. Complete the login there, then return once signed in.",
            )
            credentials = {}
        else:
            credentials = dialog.get_credentials() or {}
            if not credentials:
                return
        self._begin_auth_flow(connector, credentials, dialog.login_method)

    def _show_username(self, slug: str, username: str | None) -> None:
        button = self._connector_buttons.get(slug)
        badge = self._connector_user_labels.get(slug)
        disconnect_btn = self._connector_disconnect_buttons.get(slug)
        if button:
            button.setVisible(False)
        if badge:
            if username:
                badge.setText(username)
                badge.setVisible(True)
            else:
                badge.clear()
                badge.setVisible(False)
        if disconnect_btn:
            disconnect_btn.setVisible(True)

    def _show_login_button(self, slug: str) -> None:
        button = self._connector_buttons.get(slug)
        badge = self._connector_user_labels.get(slug)
        disconnect_btn = self._connector_disconnect_buttons.get(slug)
        if button:
            button.setVisible(True)
        if badge:
            badge.clear()
            badge.setVisible(False)
        if disconnect_btn:
            disconnect_btn.setVisible(False)

    def _begin_auth_flow(
        self,
        connector_meta: dict[str, str],
        credentials: dict[str, str],
        login_method: str,
    ) -> None:
        slug = connector_meta["slug"]
        implementation = self.registry.create(slug)
        if implementation is None:
            QMessageBox.warning(self, "Login failed", "Connector is not available yet.")
            return

        if login_method == "google":
            message = f"Connecting to {connector_meta['name']} via Google..."
            coro_factory = lambda: implementation.authenticate_with_google(context=self.headful_context)
        elif login_method == "manual":
            message = f"Complete the {connector_meta['name']} login in the browser window..."
            coro_factory = lambda: implementation.authenticate_manually(context=self.headful_context)
        else:
            message = f"Connecting to {connector_meta['name']}..."
            coro_factory = lambda: implementation.authenticate(
                context=self.connector_context, credentials=credentials
            )

        overlay = LoadingOverlay(message, parent=self)
        overlay.show()
        self._register_overlay(overlay)

        worker = AsyncWorker(coro_factory, parent=self)
        self._register_worker(worker)
        worker.finished.connect(
            partial(
                self._handle_auth_worker_finished,
                connector_meta,
                credentials,
                login_method,
                overlay,
                worker,
            )
        )
        worker.failed.connect(
            partial(self._handle_auth_worker_failed, connector_meta, overlay, worker)
        )
        worker.start()

    def _handle_auth_worker_finished(
        self,
        connector: dict[str, str],
        credentials: dict[str, str],
        login_method: str,
        overlay: LoadingOverlay,
        worker: AsyncWorker,
        auth_result: ConnectorAuthResult,
    ) -> None:
        self._dismiss_overlay(overlay)
        self._release_worker(worker)
        self._handle_auth_result(connector, credentials, auth_result, login_method)

    def _handle_auth_worker_failed(
        self,
        connector: dict[str, str],
        overlay: LoadingOverlay,
        worker: AsyncWorker,
        exc: Exception,
    ) -> None:
        self._dismiss_overlay(overlay)
        self._release_worker(worker)
        QMessageBox.warning(
            self,
            "Login failed",
            f"{connector['name']} could not complete login: {exc}",
        )

    def _register_worker(self, worker: AsyncWorker) -> None:
        self._active_workers.add(worker)

    def _release_worker(self, worker: AsyncWorker) -> None:
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        worker.deleteLater()

    def _register_overlay(self, overlay: LoadingOverlay) -> None:
        self._active_overlays.add(overlay)

    def _dismiss_overlay(self, overlay: LoadingOverlay) -> None:
        if overlay in self._active_overlays:
            self._active_overlays.remove(overlay)
        overlay.close()

    def _handle_auth_result(
        self,
        connector: dict[str, str],
        credentials: dict[str, str],
        auth_result: ConnectorAuthResult | None,
        login_method: str,
    ) -> None:
        if auth_result is None:
            QMessageBox.warning(self, "Login failed", "Connector is not available yet.")
            return
        if auth_result.needs_mfa:
            QMessageBox.information(
                self,
                "Manual verification needed",
                auth_result.message
                or "This account requires MFA/CAPTCHA. Please finish verification in browser and retry.",
            )
            return
        if not auth_result.success:
            QMessageBox.warning(
                self,
                "Login failed",
                auth_result.message or "Could not verify credentials. Please try again.",
            )
            return

        stored = dict(credentials)
        if login_method in {"google", "manual"}:
            stored["login_method"] = login_method
        if auth_result.profile_name:
            stored["profile_name"] = auth_result.profile_name
        if auth_result.session_state is not None:
            stored["session_state"] = auth_result.session_state

        self.credential_store.set(connector["slug"], stored)
        self._refresh_connector_status()
        username = auth_result.profile_name or credentials.get("username")
        if not username:
            if login_method == "google":
                username = "Google account"
            elif login_method == "manual":
                username = "Browser login"
            else:
                username = ""
        QMessageBox.information(
            self,
            "Login successful",
            f"{connector['name']} credentials stored for {username}.",
        )

    def _handle_disconnect_clicked(self, slug: str) -> None:
        connector = next((c for c in self.CONNECTOR_DEFINITIONS if c["slug"] == slug), None)
        name = connector["name"] if connector else slug
        self.credential_store.clear(slug)
        self._refresh_connector_status()
        QMessageBox.information(
            self,
            "Disconnected",
            f"Credentials for {name} have been removed.",
        )

