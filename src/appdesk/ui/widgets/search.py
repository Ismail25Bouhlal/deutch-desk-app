"""Search tab widget for querying connectors."""

from __future__ import annotations

from typing import Optional

import asyncio

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl

from appdesk.config import AppConfig
from appdesk.core.documents.vault import (
    DocumentVault,
    REQUIRED_DOSSIER_LABELS,
    REQUIRED_DOSSIER_TYPES,
)
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.manager import SearchManager
from appdesk.core.security.credential_store import CredentialStore
from appdesk.core.security.encryption import EncryptionManager
from appdesk.schemas import DocumentType, JobListing
from appdesk.ui.widgets.components import AsyncWorker, BusyIndicator, CardFrame, LoadingOverlay


class SearchWidget(QWidget):
    def __init__(
        self,
        *,
        config: AppConfig,
        loop: asyncio.AbstractEventLoop,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.loop = loop
        encryption = EncryptionManager(config.encryption_key_path)
        self.credential_store = CredentialStore(config.credentials_path, encryption)
        self.document_vault = DocumentVault(config.data_dir / "documents", encryption=encryption)
        self.connector_context = ConnectorContext(
            config=config,
            credentials=self.credential_store,
            headless=True,
        )
        self.manager = SearchManager(context=self.connector_context)
        self._is_searching = False
        self._search_worker: AsyncWorker | None = None
        self._search_overlay: LoadingOverlay | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root_layout.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)

        layout = QVBoxLayout(content)
        layout.setSpacing(20)

        hero = CardFrame()
        heading = QLabel("Discover live Ausbildung & tech roles")
        heading.setStyleSheet("font-size: 26px; font-weight: 700;")
        sub = QLabel("Search across LinkedIn, Ausbildung.de, Arbeitsagentur und mehr via unified connectors.")
        sub.setProperty("role", "muted")
        hero.card_layout.addWidget(heading)
        hero.card_layout.addWidget(sub)
        cta = QPushButton("Start searching →")
        cta.clicked.connect(self._handle_search_clicked)
        hero.card_layout.addWidget(cta)
        layout.addWidget(hero)

        control_card = CardFrame()
        controls = QHBoxLayout()
        controls.setSpacing(12)
        self.keyword_input = QLineEdit()
        self.keyword_input.setPlaceholderText("e.g. Fachinformatiker, Mechatroniker")
        self.search_button = QPushButton("Search")
        self.search_button.clicked.connect(self._handle_search_clicked)
        self.status_label = QLabel("Enter a keyword and press Search.")
        self.status_label.setProperty("role", "muted")
        self.status_indicator = BusyIndicator(18, self)
        self.status_indicator.setVisible(False)

        controls.addWidget(self.keyword_input)
        controls.addWidget(self.search_button)
        control_card.card_layout.addLayout(controls)
        status_row = QHBoxLayout()
        status_row.addWidget(self.status_label)
        status_row.addWidget(self.status_indicator)
        status_row.addStretch()
        control_card.card_layout.addLayout(status_row)
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(4)
        self.loading_bar.setVisible(False)
        control_card.card_layout.addWidget(self.loading_bar)
        layout.addWidget(control_card)

        email_card = CardFrame()
        email_card.card_layout.setSpacing(10)
        email_title = QLabel("Apply by email")
        email_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        email_card.card_layout.addWidget(email_title)
        email_sub = QLabel(
            "Generate a ready-to-send email body. Add keywords to tailor it for different domains."
        )
        email_sub.setProperty("role", "muted")
        email_card.card_layout.addWidget(email_sub)

        email_controls = QHBoxLayout()
        email_controls.setSpacing(10)
        self.email_keywords = QLineEdit()
        self.email_keywords.setPlaceholderText("Keywords (comma separated, e.g. Python, DevOps)")
        self.generate_email_button = QPushButton("Generate email body")
        self.generate_email_button.clicked.connect(self._handle_generate_email)
        self.copy_email_button = QPushButton("Copy body")
        self.copy_email_button.clicked.connect(self._handle_copy_email)
        email_controls.addWidget(self.email_keywords)
        email_controls.addWidget(self.generate_email_button)
        email_controls.addWidget(self.copy_email_button)
        email_card.card_layout.addLayout(email_controls)

        self.email_body = QTextEdit()
        self.email_body.setReadOnly(False)
        self.email_body.setAcceptRichText(False)
        self.email_body.setPlaceholderText("Generated email body will appear here.")
        self.email_body.setMinimumHeight(320)
        self.email_body.setLineWrapMode(QTextEdit.WidgetWidth)
        self.email_body.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        email_card.card_layout.addWidget(self.email_body)
        layout.addWidget(email_card)

        table_card = CardFrame()
        table_card.card_layout.setContentsMargins(12, 12, 12, 12)
        table_card.card_layout.setSpacing(12)

        table_header_row = QHBoxLayout()
        table_header_row.setSpacing(12)
        table_title = QLabel("Results")
        table_title.setStyleSheet("font-size: 18px; font-weight: 600;")
        table_header_row.addWidget(table_title)
        table_header_row.addStretch()
        self.apply_all_button = QPushButton("Apply to all")
        self.apply_all_button.clicked.connect(self._handle_apply_all)
        table_header_row.addWidget(self.apply_all_button)
        table_card.card_layout.addLayout(table_header_row)

        self.results_table = QTableWidget(0, 6)
        self.results_table.setHorizontalHeaderLabels([
            "Title",
            "Company",
            "Location",
            "Source",
            "Email",
            "Actions",
        ])
        self.results_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.results_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.results_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.results_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.results_table.setMinimumHeight(360)
        header = self.results_table.horizontalHeader()
        for col in range(5):
            header.setSectionResizeMode(col, QHeaderView.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        table_card.card_layout.addWidget(self.results_table)
        layout.addWidget(table_card)

    def _handle_search_clicked(self) -> None:
        if self._is_searching:
            return
        keyword = self.keyword_input.text().strip()
        if not keyword:
            self.status_label.setText("Please enter a keyword to search.")
            return

        self.credential_store.refresh()
        active_connectors = self._resolve_active_connectors()
        if not active_connectors:
            self.status_label.setText("Link at least one connector on the Dashboard before searching.")
            return

        self._set_loading(True)
        self.status_label.setText(f"Searching {len(active_connectors)} linked source(s)...")
        self._is_searching = True
        self._launch_search(keyword, active_connectors)

    def _set_loading(self, is_loading: bool) -> None:
        self.search_button.setDisabled(is_loading)
        self.keyword_input.setDisabled(is_loading)
        self.loading_bar.setVisible(is_loading)
        if is_loading:
            self.status_indicator.setVisible(True)
            self.status_indicator.start()
        else:
            self.status_indicator.stop()
            self.status_indicator.setVisible(False)

    def _launch_search(self, keyword: str, connectors: tuple[str, ...]) -> None:
        self._close_search_overlay()
        message = f"Searching {len(connectors)} source(s)..."
        overlay = LoadingOverlay(message, parent=self)
        overlay.show()
        self._search_overlay = overlay

        worker = AsyncWorker(
            lambda: self.manager.search(keyword=keyword, connectors=connectors),
            parent=self,
        )
        self._search_worker = worker
        worker.finished.connect(self._handle_search_worker_finished)
        worker.failed.connect(self._handle_search_worker_failed)
        worker.start()

    def _handle_search_worker_finished(self, listings: list[JobListing]) -> None:
        self._is_searching = False
        self._set_loading(False)
        self._close_search_overlay()
        self._clear_search_worker()
        self.status_label.setText(f"Found {len(listings)} result(s).")
        self._render_results(listings)
        # refresh email template hint with latest keyword if empty
        if not self.email_body.toPlainText().strip():
            self._populate_email_body()

    def _handle_search_worker_failed(self, exc: Exception) -> None:
        self._is_searching = False
        self._set_loading(False)
        self._close_search_overlay()
        self._clear_search_worker()
        self.status_label.setText(f"Search failed: {exc}")
        self._render_results([])

    def _close_search_overlay(self) -> None:
        if self._search_overlay:
            self._search_overlay.close()
            self._search_overlay = None

    def _clear_search_worker(self) -> None:
        if self._search_worker:
            self._search_worker.deleteLater()
            self._search_worker = None

    def _resolve_active_connectors(self) -> tuple[str, ...]:
        allowed = set(self.config.connectors_enabled) if self.config.connectors_enabled else None
        linked: list[str] = []
        for slug in self.manager.registry.available():
            if allowed and slug not in allowed:
                continue
            needs_credentials = self.manager.registry.requires_credentials(slug)
            if needs_credentials and not self.credential_store.has_credentials(slug):
                continue
            linked.append(slug)
        return tuple(linked)

    def _render_results(self, listings: list[JobListing]) -> None:
        self.results_table.setRowCount(0)
        missing_docs = self.document_vault.missing_required_documents(REQUIRED_DOSSIER_TYPES)
        dossier_complete = len(missing_docs) == 0
        self._update_apply_all_state(dossier_complete, listings, missing_docs)
        tooltip = self._format_dossier_tooltip(missing_docs)
        missing_labels = self._format_missing_labels(missing_docs)
        for row, job in enumerate(listings):
            self.results_table.insertRow(row)
            self.results_table.setItem(row, 0, QTableWidgetItem(job.title))
            self.results_table.setItem(row, 1, QTableWidgetItem(job.company))
            self.results_table.setItem(row, 2, QTableWidgetItem(job.location or ""))
            self.results_table.setItem(row, 3, QTableWidgetItem(job.source))
            contact_email = job.metadata.get("email") or job.metadata.get("contact_email") or ""
            email_item = QTableWidgetItem(contact_email if contact_email else "—")
            self.results_table.setItem(row, 4, email_item)
            action_cell = self._build_action_cell(
                job,
                dossier_complete=dossier_complete,
                tooltip=tooltip,
                missing_labels=missing_labels,
                contact_email=contact_email,
            )
            self.results_table.setCellWidget(row, 5, action_cell)

    def _update_apply_all_state(
        self,
        dossier_complete: bool,
        listings: list[JobListing],
        missing_docs: list[DocumentType],
    ) -> None:
        if not listings:
            self.apply_all_button.setDisabled(True)
            self._style_apply_button(self.apply_all_button, primary=False)
            self.apply_all_button.setToolTip("Start a search to enable bulk apply.")
            return
        self.apply_all_button.setDisabled(False)
        tooltip = self._format_dossier_tooltip(missing_docs)
        if dossier_complete:
            self._style_apply_button(self.apply_all_button, primary=True)
            self.apply_all_button.setToolTip("Apply using your complete dossier.")
        else:
            self._style_apply_button(self.apply_all_button, primary=False)
            self.apply_all_button.setToolTip(tooltip)
        self.apply_all_button.setProperty("dossier_complete", dossier_complete)
        self.apply_all_button.setProperty("apply_all_count", len(listings))

    def _format_dossier_tooltip(self, missing: list[DocumentType]) -> str:
        if not missing:
            return "Use your encrypted dossier to apply automatically."
        missing_labels = ", ".join(
            REQUIRED_DOSSIER_LABELS.get(doc_type, doc_type.name.title()) for doc_type in missing
        )
        return f"Complete your dossier by uploading: {missing_labels}."

    def _format_missing_labels(self, missing: list[DocumentType]) -> str:
        if not missing:
            return ""
        return ", ".join(
            REQUIRED_DOSSIER_LABELS.get(doc_type, doc_type.name.title()) for doc_type in missing
        )

    def _build_action_cell(
        self,
        job: JobListing,
        *,
        dossier_complete: bool,
        tooltip: str,
        missing_labels: str,
        contact_email: str,
    ) -> QWidget:
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        apply_button = QPushButton("Apply")
        apply_button.setCursor(Qt.PointingHandCursor)
        if dossier_complete:
            self._style_apply_button(apply_button, primary=True)
            apply_button.setToolTip(tooltip)
            apply_button.clicked.connect(
                lambda _=False, listing=job: self._handle_apply_clicked(listing, allow_apply=True)
            )
        else:
            self._style_apply_button(apply_button, primary=False)
            apply_button.setToolTip(tooltip)
            apply_button.clicked.connect(
                lambda _=False,
                listing=job,
                missing=missing_labels: self._handle_apply_clicked(
                    listing, allow_apply=False, missing_labels=missing
                )
            )

        email_button = QPushButton("E-Mail senden")
        email_button.setCursor(Qt.PointingHandCursor)
        self._style_apply_button(email_button, primary=False)
        if contact_email:
            email_button.setToolTip(f"Sende E-Mail an {contact_email}")
            email_button.clicked.connect(
                lambda _=False, email=contact_email, listing=job: self._handle_send_email(email, listing)
            )
        else:
            email_button.setDisabled(True)
            email_button.setToolTip("Keine E-Mail-Adresse gefunden")

        layout.addWidget(apply_button)
        layout.addWidget(email_button)
        return container

    def _style_apply_button(self, button: QPushButton, *, primary: bool) -> None:
        if primary:
            button.setStyleSheet(
                """
                QPushButton {
                    background-color: #2563eb;
                    color: #ffffff;
                    border: none;
                    border-radius: 16px;
                    padding: 6px 18px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #1d4ed8;
                }
                QPushButton:pressed {
                    background-color: #1e40af;
                }
                """
            )
        else:
            button.setStyleSheet(
                """
                QPushButton {
                    background-color: #e2e8f0;
                    color: #64748b;
                    border: 1px solid #cbd5f5;
                    border-radius: 16px;
                    padding: 6px 18px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: #e2e8f0;
                }
                """
            )

    def _handle_apply_clicked(
        self,
        job: JobListing,
        allow_apply: bool = True,
        *,
        missing_labels: str | None = None,
    ) -> None:
        if not allow_apply:
            message = "Complete your dossier before applying."
            if missing_labels:
                message = f"Upload the following to your dossier first: {missing_labels}."
            QMessageBox.information(self, "Dossier incomplete", message)
            return
        self.status_label.setText(f"Apply triggered for {job.title} at {job.company}.")

    def _handle_send_email(self, email: str, job: JobListing) -> None:
        if not email:
            QMessageBox.information(self, "Keine E-Mail", "Für diese Stelle wurde keine E-Mail gefunden.")
            return
        # ensure body exists
        if not self.email_body.toPlainText().strip():
            self._populate_email_body()
        body = self.email_body.toPlainText()
        subject = f"Bewerbung: {job.title} – {job.company}"
        subject_enc = QUrl.toPercentEncoding(subject).data().decode()
        body_enc = QUrl.toPercentEncoding(body).data().decode()
        mailto_str = f"mailto:{email}?subject={subject_enc}&body={body_enc}"
        QDesktopServices.openUrl(QUrl(mailto_str))

    def _handle_apply_all(self) -> None:
        count = self.apply_all_button.property("apply_all_count") or 0
        dossier_complete = bool(self.apply_all_button.property("dossier_complete"))
        if not self.results_table.rowCount():
            QMessageBox.information(self, "No results", "Run a search before applying.")
            return
        if not dossier_complete:
            missing_docs = self.document_vault.missing_required_documents(REQUIRED_DOSSIER_TYPES)
            missing_labels = self._format_missing_labels(missing_docs)
            message = "Complete your dossier before applying to all."
            if missing_labels:
                message = f"Upload the following first: {missing_labels}."
            QMessageBox.information(self, "Dossier incomplete", message)
            return
        QMessageBox.information(self, "Bulk apply", f"Applying to {count} job(s) with your dossier.")

    def _handle_generate_email(self) -> None:
        self._populate_email_body()

    def _populate_email_body(self) -> None:
        keywords_raw = self.email_keywords.text().strip()
        keywords = [kw.strip() for kw in keywords_raw.split(",") if kw.strip()]
        keywords_line = ", ".join(keywords) if keywords else "Ihre wichtigsten Kompetenzen"
        body = (
            "Guten Tag,\n\n"
            "ich bewerbe mich auf offene Positionen in Ihrem Unternehmen. "
            f"Meine Erfahrungen umfassen {keywords_line}.\n\n"
            "Im Anhang finden Sie meinen Lebenslauf, meine Zeugnisse und mein Motivationsschreiben aus meinem Dossier. "
            "Gern erläutere ich persönlich, wie ich Ihr Team unterstützen kann.\n\n"
            "Vielen Dank für Ihre Zeit und Rückmeldung.\n\n"
            "Mit freundlichen Grüßen\n"
            "[Ihr Name]\n"
            "[Telefon] | [E-Mail]"
        )
        self.email_body.setPlainText(body)

    def _handle_copy_email(self) -> None:
        text = self.email_body.toPlainText().strip()
        if not text:
            self._populate_email_body()
            text = self.email_body.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "No content", "Generate the email body first.")
            return
        QGuiApplication.clipboard().setText(text)
        QMessageBox.information(self, "Copied", "Email body copied to clipboard.")
