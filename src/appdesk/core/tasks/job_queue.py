"""Simple in-memory job queue abstraction."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator, Generic, TypeVar

T = TypeVar("T")


class JobQueue(Generic[T]):
    def __init__(self) -> None:
        self._queue: asyncio.Queue[T] = asyncio.Queue()

    async def put(self, item: T) -> None:
        await self._queue.put(item)

    async def get(self) -> T:
        return await self._queue.get()

    async def iterate(self) -> AsyncIterator[T]:
        while True:
            item = await self.get()
            yield item
            self._queue.task_done()
