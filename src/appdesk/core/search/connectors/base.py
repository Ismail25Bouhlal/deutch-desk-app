"""Base connector abstractions."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from typing import Any, Sequence, TYPE_CHECKING

from appdesk.schemas import JobListing

if TYPE_CHECKING:  # pragma: no cover - for type hints only
    from appdesk.core.search.connectors.context import ConnectorContext


@dataclass(slots=True)
class ConnectorAuthResult:
    success: bool
    profile_name: str | None = None
    session_state: dict[str, Any] | None = None
    needs_mfa: bool = False
    message: str | None = None

    @classmethod
    def ok(
        cls,
        *,
        profile_name: str | None = None,
        session_state: dict[str, Any] | None = None,
    ) -> "ConnectorAuthResult":
        return cls(success=True, profile_name=profile_name, session_state=session_state)

    @classmethod
    def failed(
        cls,
        *,
        message: str | None = None,
        needs_mfa: bool = False,
    ) -> "ConnectorAuthResult":
        return cls(success=False, message=message, needs_mfa=needs_mfa)


class BaseConnector(abc.ABC):
    slug: str
    display_name: str
    supports_auto_apply: bool = False
    requires_credentials: bool = False

    def __init__(self, *, context: "ConnectorContext | None" = None) -> None:
        if not getattr(self, "slug", None):  # pragma: no cover
            raise ValueError("Connector slug is required")
        self.context = context

    @abc.abstractmethod
    async def search(self, keyword: str) -> Sequence[JobListing]:
        """Return listings matching keyword."""

    async def fetch_details(self, job: JobListing) -> JobListing:
        """Optional detail enrichment hook."""
        return job

    async def auto_apply(self, job: JobListing) -> bool:
        """Optional auto-apply workflow."""
        if not self.supports_auto_apply:  # pragma: no cover
            raise NotImplementedError("Connector does not support auto apply")
        raise NotImplementedError

    async def authenticate(
        self,
        *,
        context: "ConnectorContext",
        credentials: dict[str, str],
    ) -> ConnectorAuthResult:
        """Optional login helper for dashboard wiring."""
        return ConnectorAuthResult.failed(message="Authentication not implemented")

    async def authenticate_with_google(
        self,
        *,
        context: "ConnectorContext",
    ) -> ConnectorAuthResult:
        """Optional Google OAuth helper."""
        return ConnectorAuthResult.failed(message="Google login not supported")

    async def authenticate_manually(
        self,
        *,
        context: "ConnectorContext",
    ) -> ConnectorAuthResult:
        """Optional manual browser login helper."""
        return ConnectorAuthResult.failed(message="Browser login not supported")
