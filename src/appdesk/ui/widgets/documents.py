"""Documents tab for dossier management."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from appdesk.config import AppConfig
from appdesk.core.documents.vault import (
    DocumentVault,
    REQUIRED_DOSSIER_LABELS,
    REQUIRED_DOSSIER_TYPES,
)
from appdesk.core.security.encryption import EncryptionManager
from appdesk.schemas import DocumentRecord, DocumentType
from appdesk.ui.widgets.components import CardFrame


class DocumentsWidget(QWidget):
    REQUIRED_LABELS = REQUIRED_DOSSIER_LABELS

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
        self.vault = DocumentVault(config.data_dir / "documents", encryption=encryption)

        self._build_ui()
        self._refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout()
        layout.setSpacing(20)

        hero = CardFrame()
        title = QLabel("Local dossier vault")
        title.setStyleSheet("font-size: 24px; font-weight: 700;")
        subtitle = QLabel("Files never leave your device. Everything is encrypted with your local key.")
        subtitle.setProperty("role", "muted")
        hero.card_layout.addWidget(title)
        hero.card_layout.addWidget(subtitle)
        open_btn = QPushButton("Open vault folder")
        open_btn.clicked.connect(self._open_vault_dir)
        hero.card_layout.addWidget(open_btn)
        layout.addWidget(hero)

        form_card = CardFrame()
        controls = QHBoxLayout()
        controls.setSpacing(12)
        self.doc_type_combo = QComboBox()
        for doc_type in DocumentType:
            self.doc_type_combo.addItem(doc_type.name.title(), doc_type)
        self.language_input = QLineEdit()
        self.language_input.setPlaceholderText("Language tag (optional, e.g. DE)")
        self.add_button = QPushButton("Upload & encrypt")
        self.add_button.clicked.connect(self._handle_add_document)

        controls.addWidget(self.doc_type_combo)
        controls.addWidget(self.language_input)
        controls.addWidget(self.add_button)
        form_card.card_layout.addLayout(controls)
        self.status_label = QLabel()
        self.status_label.setProperty("role", "muted")
        form_card.card_layout.addWidget(self.status_label)
        self.feedback_label = QLabel("Documents remain on-device and are encrypted.")
        self.feedback_label.setProperty("role", "muted")
        form_card.card_layout.addWidget(self.feedback_label)
        layout.addWidget(form_card)

        table_card = CardFrame()
        table_card.card_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Language", "Stored Path"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        table_card.card_layout.addWidget(self.table)
        layout.addWidget(table_card)

        self.setLayout(layout)

    def _handle_add_document(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(self, "Select document")
        if not file_path:
            return
        doc_type = self.doc_type_combo.currentData()
        language = self.language_input.text().strip() or None
        try:
            record = self.vault.add_document(Path(file_path), doc_type=doc_type, language=language)
        except Exception as exc:  # pragma: no cover - UI level errors
            self.feedback_label.setText(f"Failed to add document: {exc}")
            return
        self.feedback_label.setText(f"Stored {record.name} as {record.doc_type.value}.")
        self.language_input.clear()
        self._refresh()

    def _open_vault_dir(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.vault.root)))

    def _refresh(self) -> None:
        records = list(self.vault.list_documents())
        self.table.setRowCount(0)
        for row, record in enumerate(records):
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(record.name))
            self.table.setItem(row, 1, QTableWidgetItem(record.doc_type.value))
            self.table.setItem(row, 2, QTableWidgetItem(record.language or ""))
            self.table.setItem(row, 3, QTableWidgetItem(record.path))
        self._update_status(records)

    def _update_status(self, records: list[DocumentRecord]) -> None:
        existing_types = {record.doc_type for record in records}
        missing_types = [doc for doc in REQUIRED_DOSSIER_TYPES if doc not in existing_types]
        if missing_types:
            missing_list = ", ".join(
                self.REQUIRED_LABELS.get(doc_type, doc_type.name.title()) for doc_type in missing_types
            )
            self.status_label.setText(
                f"Dossier incomplete – upload the following required files: {missing_list}."
            )
        else:
            self.status_label.setText(
                f"Dossier complete. {len(records)} document(s) stored locally."
            )
