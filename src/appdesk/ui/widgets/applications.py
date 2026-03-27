"""Applications tab to monitor the auto-apply queue."""

from __future__ import annotations

from queue import Empty, Queue
from typing import Dict, Optional
from uuid import uuid4

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from appdesk.core.auto_apply.engine import AutoApplyEngine, AutoApplyEvent
from appdesk.schemas import ApplicationRecord
from appdesk.ui.widgets.components import CardFrame


class ApplicationsWidget(QWidget):
    def __init__(
        self,
        *,
        engine: AutoApplyEngine,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.listener: Queue[AutoApplyEvent] = engine.listen()
        self.records: Dict[str, ApplicationRecord] = {}
        self.status: Dict[str, AutoApplyEvent] = {}

        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._poll_events)
        self._timer.start()

    def _build_ui(self) -> None:
        layout = QVBoxLayout()
        layout.setSpacing(20)

        hero = CardFrame()
        heading = QLabel("Auto-apply queue")
        heading.setStyleSheet("font-size: 26px; font-weight: 700;")
        sub = QLabel("Monitor automation runs, resend applications, and inspect errors in real time.")
        sub.setProperty("role", "muted")
        hero.card_layout.addWidget(heading)
        hero.card_layout.addWidget(sub)
        layout.addWidget(hero)

        form_card = CardFrame()
        form = QHBoxLayout()
        form.setSpacing(12)
        self.job_input = QLineEdit()
        self.job_input.setPlaceholderText("Job ID (auto-filled if blank)")
        self.docs_input = QLineEdit()
        self.docs_input.setPlaceholderText("Document IDs (comma separated)")
        self.queue_button = QPushButton("Queue Application")
        self.queue_button.clicked.connect(self._queue_application)

        form.addWidget(self.job_input)
        form.addWidget(self.docs_input)
        form.addWidget(self.queue_button)
        form_card.card_layout.addLayout(form)
        self.status_label = QLabel("Queued applications will run via the auto-apply engine.")
        self.status_label.setProperty("role", "muted")
        form_card.card_layout.addWidget(self.status_label)
        layout.addWidget(form_card)

        table_card = CardFrame()
        table_card.card_layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Job ID", "Docs", "Status", "Message"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        table_card.card_layout.addWidget(self.table)
        layout.addWidget(table_card)

        self.setLayout(layout)

    def _queue_application(self) -> None:
        job_id = self.job_input.text().strip() or f"manual-{uuid4().hex[:8]}"
        doc_ids = [doc.strip() for doc in self.docs_input.text().split(",") if doc.strip()]
        if not doc_ids:
            self.status_label.setText("Please provide at least one document ID (comma separated).")
            return

        record = ApplicationRecord(job_id=job_id, document_ids=doc_ids)
        self.engine.enqueue(record)
        self.records[job_id] = record
        self.status_label.setText(f"Queued application for {job_id}.")
        self.job_input.clear()
        self.docs_input.clear()
        self._refresh_table()

    def _poll_events(self) -> None:
        updated = False
        while True:
            try:
                event = self.listener.get_nowait()
            except Empty:
                break
            self.status[event.job_id] = event
            updated = True
        if updated:
            self._refresh_table()

    def _refresh_table(self) -> None:
        rows = list(self.records.items())
        self.table.setRowCount(len(rows))
        for row, (job_id, record) in enumerate(rows):
            event = self.status.get(job_id)
            status = event.status if event else "queued"
            message = event.message or ""
            self.table.setItem(row, 0, QTableWidgetItem(job_id))
            self.table.setItem(row, 1, QTableWidgetItem(", ".join(record.document_ids)))
            self.table.setItem(row, 2, QTableWidgetItem(status))
            self.table.setItem(row, 3, QTableWidgetItem(message))

    def stop(self) -> None:
        self._timer.stop()
