"""Shared Pydantic models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl


class ApplicationStatus(str, Enum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    FAILED = "failed"
    REQUIRES_INPUT = "requires_input"


class DocumentType(str, Enum):
    CV = "cv"
    MOTIVATION = "motivation"
    CERTIFICATE = "certificate"
    REFERENCE = "reference"
    OTHER = "other"


class DocumentRecord(BaseModel):
    id: str = Field(..., description="UUID of stored file")
    name: str
    path: str
    doc_type: DocumentType
    language: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class JobListing(BaseModel):
    id: str
    title: str
    company: str
    location: str | None = None
    description: str | None = None
    requirements: list[str] = Field(default_factory=list)
    source: str  # connector slug
    apply_url: HttpUrl | None = None
    posted_at: datetime | None = None
    salary: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class ApplicationRecord(BaseModel):
    job_id: str
    document_ids: list[str]
    status: ApplicationStatus = ApplicationStatus.QUEUED
    last_error: Optional[str] = None
    last_updated: datetime = Field(default_factory=datetime.utcnow)
