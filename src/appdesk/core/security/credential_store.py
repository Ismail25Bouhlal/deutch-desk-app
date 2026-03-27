"""Encrypted credential storage for external connectors."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from appdesk.core.security.encryption import EncryptionManager


class CredentialStore:
    def __init__(self, path: Path, encryption: EncryptionManager) -> None:
        self.path = path
        self.encryption = encryption
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._cache = {}
            return
        token = self.path.read_bytes()
        if not token:
            self._cache = {}
            return
        data = self.encryption.decrypt(token)
        self._cache = json.loads(data.decode("utf-8"))

    def _save(self) -> None:
        payload = json.dumps(self._cache, indent=2).encode("utf-8")
        encrypted = self.encryption.encrypt(payload)
        self.path.write_bytes(encrypted)

    def refresh(self) -> None:
        """Reload credentials from disk to pick up external changes."""
        self._load()

    def get(self, slug: str) -> Optional[Dict[str, Any]]:
        return self._cache.get(slug)

    def set(self, slug: str, credentials: Dict[str, Any]) -> None:
        credentials["updated_at"] = datetime.utcnow().isoformat()
        self._cache[slug] = credentials
        self._save()

    def has_credentials(self, slug: str) -> bool:
        return slug in self._cache

    def clear(self, slug: str) -> None:
        if slug in self._cache:
            del self._cache[slug]
            self._save()
