"""Reusable UI components."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QCloseEvent, QPainter, QPen, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class CardFrame(QFrame):
    """Rounded container used throughout the UI."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setProperty("card", "true")
        self.setFrameShape(QFrame.StyledPanel)
        self.setFrameShadow(QFrame.Plain)
        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(20, 20, 20, 20)
        self.card_layout.setSpacing(12)


class BusyIndicator(QWidget):
    """Lightweight animated spinner displayed during work."""

    def __init__(self, diameter: int = 32, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._angle = 0
        self._pen = QPen(QColor("#2563eb"))
        self._pen.setWidth(3)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self.setFixedSize(diameter, diameter)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start(80)

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
        self.update()

    def _advance(self) -> None:
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, _) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(self._pen)
        rect = self.rect().adjusted(4, 4, -4, -4)
        painter.drawArc(rect, int(self._angle * 16), int(300 * 16))


class LoadingOverlay(QDialog):
    """Glass overlay with spinner + message for blocking operations."""

    def __init__(self, message: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setModal(True)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        wrapper = QVBoxLayout(self)
        wrapper.setContentsMargins(0, 0, 0, 0)
        wrapper.setAlignment(Qt.AlignCenter)

        card = CardFrame()
        card.card_layout.setAlignment(Qt.AlignCenter)
        card.card_layout.setSpacing(16)
        self._indicator = BusyIndicator(42, self)
        self._message_label = QLabel(message)
        self._message_label.setAlignment(Qt.AlignCenter)
        self._message_label.setWordWrap(True)
        card.card_layout.addWidget(self._indicator, alignment=Qt.AlignCenter)
        card.card_layout.addWidget(self._message_label, alignment=Qt.AlignCenter)
        wrapper.addWidget(card, alignment=Qt.AlignCenter)

    def update_message(self, message: str) -> None:
        self._message_label.setText(message)

    def showEvent(self, event: QShowEvent) -> None:  # type: ignore[override]
        parent = self.parentWidget()
        if parent:
            self.resize(parent.size())
            self.move(parent.mapToGlobal(parent.rect().topLeft()))
        self._indicator.start()
        super().showEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        self._indicator.stop()
        super().closeEvent(event)


class AsyncWorker(QThread):
    """Executes an async coroutine outside the GUI thread."""

    finished = Signal(object)
    failed = Signal(object)

    def __init__(self, coro_factory: Callable[[], Awaitable[Any]], *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._coro_factory = coro_factory

    def run(self) -> None:  # type: ignore[override]
        try:
            coroutine = self._coro_factory()
            result = asyncio.run(coroutine)
        except Exception as exc:  # pragma: no cover - UI level fallback
            self.failed.emit(exc)
        else:
            self.finished.emit(result)


class CredentialsDialog(QDialog):
    """Simple dialog to collect credentials for an external connector."""

    def __init__(
        self,
        connector_name: str,
        *,
        supports_google: bool = False,
        supports_manual: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{connector_name} login")
        self._result: dict[str, str] | None = None
        self._login_method = "credentials"

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Email or username")
        form.addRow("Account", self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setPlaceholderText("Password")
        form.addRow("Password", self.password_input)

        layout.addLayout(form)

        if supports_google:
            self.google_button = QPushButton("Sign in with Google")
            self.google_button.clicked.connect(self._handle_google)
            layout.addWidget(self.google_button)

        if supports_manual:
            manual_button = QPushButton("Complete login in browser")
            manual_button.clicked.connect(self._handle_manual)
            layout.addWidget(manual_button)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._handle_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _handle_accept(self) -> None:
        username = self.username_input.text().strip()
        password = self.password_input.text()
        if not username or not password:
            QMessageBox.warning(self, "Missing information", "Please provide both username and password.")
            return
        self._result = {"username": username, "password": password}
        self.accept()

    def _handle_google(self) -> None:
        self._login_method = "google"
        self._result = {}
        self.accept()

    def _handle_manual(self) -> None:
        self._login_method = "manual"
        self._result = {}
        self.accept()

    def get_credentials(self) -> dict[str, str] | None:
        return self._result

    @property
    def login_method(self) -> str:
        return self._login_method
