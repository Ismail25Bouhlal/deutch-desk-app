"""Job search orchestration."""

from __future__ import annotations

import asyncio
from typing import Iterable

from appdesk.core.search.connectors.base import BaseConnector
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.connectors.registry import ConnectorRegistry
from appdesk.schemas import JobListing


class SearchManager:
    def __init__(
        self,
        registry: ConnectorRegistry | None = None,
        *,
        context: ConnectorContext | None = None,
    ) -> None:
        self.registry = registry or ConnectorRegistry()
        self.context = context

    async def search(self, keyword: str, *, connectors: Iterable[str] | None = None) -> list[JobListing]:
        tasks = []
        chosen = self.registry.iter_connectors(connectors, context=self.context)
        for connector in chosen:
            tasks.append(asyncio.create_task(connector.search(keyword=keyword)))

        results: list[JobListing] = []
        for task in asyncio.as_completed(tasks):
            try:
                listings = await task
                results.extend(listings)
            except Exception as exc:  # pragma: no cover
                # TODO: log error details and surface in UI.
                print(f"Search connector failed: {exc}")
        return self._dedupe(results)

    def _dedupe(self, listings: list[JobListing]) -> list[JobListing]:
        seen: set[str] = set()
        deduped: list[JobListing] = []
        for job in listings:
            key = f"{job.source}:{job.id}"
            if key in seen:
                continue
            seen.add(key)
            deduped.append(job)
        return deduped
