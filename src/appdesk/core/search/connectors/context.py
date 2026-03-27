"""Shared context passed into connectors."""

from __future__ import annotations

from dataclasses import dataclass

from appdesk.config import AppConfig
from appdesk.core.security.credential_store import CredentialStore


@dataclass(slots=True)
class ConnectorContext:
    config: AppConfig
    credentials: CredentialStore
    headless: bool = True
