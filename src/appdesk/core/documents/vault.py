"""Document vault for secure dossier storage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List, Optional
from uuid import uuid4

from appdesk.core.security.encryption import EncryptionManager
from appdesk.schemas import DocumentRecord, DocumentType

REQUIRED_DOSSIER_TYPES: tuple[DocumentType, ...] = (
    DocumentType.CERTIFICATE,
    DocumentType.CV,
    DocumentType.MOTIVATION,
)

REQUIRED_DOSSIER_LABELS: dict[DocumentType, str] = {
    DocumentType.CERTIFICATE: "Certificate",
    DocumentType.CV: "CV",
    DocumentType.MOTIVATION: "Motivation letter",
}


class DocumentVault:
    """Stores encrypted dossier files plus metadata JSON."""

    def __init__(self, root: Path, *, encryption: EncryptionManager | None = None) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._encryption = encryption
        self._metadata_path = self.root / "documents.json"
        if not self._metadata_path.exists():
            self._metadata_path.write_text("[]", encoding="utf-8")

    def list_documents(self) -> Iterable[DocumentRecord]:
        data = json.loads(self._metadata_path.read_text(encoding="utf-8"))
        return [DocumentRecord.model_validate(item) for item in data]

    def add_document(
        self,
        file_path: Path,
        *,
        doc_type: DocumentType,
        language: Optional[str] = None,
    ) -> DocumentRecord:
        if not file_path.exists():
            raise FileNotFoundError(file_path)

        file_id = str(uuid4())
        target = self.root / f"{file_id}{file_path.suffix or '.bin'}"
        raw = file_path.read_bytes()
        payload = self._encryption.encrypt(raw) if self._encryption else raw
        target.write_bytes(payload)

        record = DocumentRecord(
            id=file_id,
            name=file_path.name,
            path=str(target),
            doc_type=doc_type,
            language=language,
        )

        entries: List[dict] = [doc.model_dump(mode="json") for doc in self.list_documents()]
        entries.append(record.model_dump(mode="json"))
        self._metadata_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
        return record

    def missing_required_documents(
        self,
        required_types: Iterable[DocumentType] | None = None,
    ) -> list[DocumentType]:
        required = tuple(required_types) if required_types is not None else REQUIRED_DOSSIER_TYPES
        present = {record.doc_type for record in self.list_documents()}
        return [doc_type for doc_type in required if doc_type not in present]

    def is_dossier_complete(self, required_types: Iterable[DocumentType] | None = None) -> bool:
        return not self.missing_required_documents(required_types)
