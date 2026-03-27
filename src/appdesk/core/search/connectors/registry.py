"""Connector registry for dependency injection."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Dict, Type

from appdesk.core.search.connectors.arbeitsagentur import ArbeitsagenturConnector
from appdesk.core.search.connectors.ausbildung import AusbildungConnector
from appdesk.core.search.connectors.indeed import IndeedConnector
from appdesk.core.search.connectors.jooble import JoobleConnector
from appdesk.core.search.connectors.linkedin import LinkedInConnector
from appdesk.core.search.connectors.base import BaseConnector
from appdesk.core.search.connectors.context import ConnectorContext


class ConnectorRegistry:
    def __init__(self) -> None:
        self._registry: Dict[str, Type[BaseConnector]] = {}
        self.register(AusbildungConnector)
        self.register(IndeedConnector)
        self.register(LinkedInConnector)
        self.register(ArbeitsagenturConnector)
        self.register(JoobleConnector)

    def register(self, connector_cls: Type[BaseConnector]) -> None:
        slug = connector_cls.slug
        if slug in self._registry:
            raise ValueError(f"Connector '{slug}' already registered")
        self._registry[slug] = connector_cls

    def requires_credentials(self, slug: str) -> bool:
        connector_cls = self._registry.get(slug)
        if not connector_cls:
            return True
        return getattr(connector_cls, "requires_credentials", False)

    def iter_connectors(
        self,
        slugs: Iterable[str] | None = None,
        *,
        context: ConnectorContext | None = None,
    ) -> Iterable[BaseConnector]:
        if slugs is None:
            chosen = self._registry.values()
        else:
            chosen = [self._registry[s] for s in slugs if s in self._registry]
        for cls in chosen:
            yield cls(context=context)

    def available(self) -> list[str]:
        return sorted(self._registry.keys())

    def create(self, slug: str, *, context: ConnectorContext | None = None) -> BaseConnector | None:
        connector_cls = self._registry.get(slug)
        if not connector_cls:
            return None
        return connector_cls(context=context)
