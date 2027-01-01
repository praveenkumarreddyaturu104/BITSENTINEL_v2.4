"""Kafka producer with automatic in-memory fallback for offline/no-Docker demos."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

try:
    from aiokafka import AIOKafkaProducer  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional runtime dep
    AIOKafkaProducer = None  # type: ignore[assignment]


class InMemoryEventBus:
    """Async FIFO queue mirroring Kafka topic semantics when running without Docker."""

    def __init__(self, maxsize: int = 4096) -> None:
        self._topics: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self._maxsize = maxsize

    def topic_queue(self, topic: str) -> asyncio.Queue[dict[str, Any]]:
        if topic not in self._topics:
            self._topics[topic] = asyncio.Queue(maxsize=self._maxsize)
        return self._topics[topic]

    async def publish(self, topic: str, key: str, payload: dict[str, Any]) -> None:
        queue = self.topic_queue(topic)
        envelope = {"topic": topic, "key": key, "value": payload}
        if queue.full():
            try:
                queue.get_nowait()
                queue.task_done()
            except asyncio.QueueEmpty:
                pass
        await queue.put(envelope)


class EventBusProducer:
    """Publishes raw Bitcoin mempool transactions to Apache Kafka (KRaft) or in-memory bus."""

    def __init__(
        self,
        bootstrap_servers: str | None = None,
        topic: str | None = None,
        mode: str | None = None,
        memory_bus: InMemoryEventBus | None = None,
    ) -> None:
        self.bootstrap_servers = bootstrap_servers or os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        self.topic = topic or os.getenv("KAFKA_TOPIC_RAW_TX", "raw.mempool.tx")
        self.mode = (mode or os.getenv("KAFKA_ENABLED", "auto")).lower()
        self.memory_bus = memory_bus or InMemoryEventBus()
        self._producer: Any = None
        self.backend_kind: str = "memory"

    async def start(self) -> str:
        if self.mode == "false" or AIOKafkaProducer is None:
            self.backend_kind = "memory"
            logger.info("EventBusProducer using in-memory queue (topic=%s).", self.topic)
            return self.backend_kind

        try:
            producer = AIOKafkaProducer(
                bootstrap_servers=self.bootstrap_servers,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8") if k else None,
                request_timeout_ms=2500,
                connections_max_idle_ms=10000,
            )
            await asyncio.wait_for(producer.start(), timeout=3.0)
            self._producer = producer
            self.backend_kind = "kafka"
            logger.info("Connected AIOKafkaProducer to %s (topic=%s).", self.bootstrap_servers, self.topic)
        except Exception as exc:
            if self.mode == "true":
                raise
            self._producer = None
            self.backend_kind = "memory"
            logger.warning(
                "Kafka broker %s unavailable (%s); falling back to in-memory queue.",
                self.bootstrap_servers,
                exc,
            )
        return self.backend_kind

    async def publish(self, txid: str, payload: dict[str, Any]) -> None:
        if self._producer is not None and self.backend_kind == "kafka":
            try:
                await self._producer.send_and_wait(self.topic, value=payload, key=txid)
                return
            except Exception as exc:
                logger.warning("Kafka publish failed (%s); routing event to in-memory bus.", exc)
        await self.memory_bus.publish(self.topic, txid, payload)

    async def stop(self) -> None:
        if self._producer is not None:
            try:
                await self._producer.stop()
            except Exception:
                pass
            self._producer = None
