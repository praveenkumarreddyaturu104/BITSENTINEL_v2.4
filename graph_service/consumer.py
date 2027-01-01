"""Kafka consumer orchestrating feature parsing, graph persistence, and ML/XAI scoring."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any, Awaitable, Callable

from ingestion.kafka_producer import InMemoryEventBus

from .features import FeatureExtractor
from .neo4j_store import GraphStore

logger = logging.getLogger(__name__)

try:
    from aiokafka import AIOKafkaConsumer  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional at unit-test time
    AIOKafkaConsumer = None  # type: ignore[assignment]

ScoredCallback = Callable[[dict[str, Any]], Awaitable[None]]


class GraphPipelineConsumer:
    """Consumes raw mempool tx envelopes, extracts multi-view features, updates Neo4j, and scores."""

    def __init__(
        self,
        graph_store: GraphStore,
        feature_extractor: FeatureExtractor,
        ml_engine: Any,
        on_scored: ScoredCallback,
        memory_bus: InMemoryEventBus | None = None,
        bootstrap_servers: str | None = None,
        topic: str | None = None,
        group_id: str | None = None,
        mode: str | None = None,
    ) -> None:
        self.graph_store = graph_store
        self.feature_extractor = feature_extractor
        self.ml_engine = ml_engine
        self.on_scored = on_scored
        self.memory_bus = memory_bus or InMemoryEventBus()
        self.bootstrap_servers = bootstrap_servers or os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        self.topic = topic or os.getenv("KAFKA_TOPIC_RAW_TX", "raw.mempool.tx")
        self.group_id = group_id or os.getenv("KAFKA_GROUP_ID", "mempool-sentinel-graph")
        self.mode = (mode or os.getenv("KAFKA_ENABLED", "auto")).lower()
        self._consumer: Any = None
        self._task: asyncio.Task[None] | None = None
        self._running: bool = False
        self.backend_kind: str = "memory"
        self.feature_cache: dict[str, list[float]] = {}
        self.processed_count: int = 0

    async def start(self) -> str:
        self._running = True
        if self.mode != "false" and AIOKafkaConsumer is not None:
            try:
                consumer = AIOKafkaConsumer(
                    self.topic,
                    bootstrap_servers=self.bootstrap_servers,
                    group_id=self.group_id,
                    value_deserializer=lambda b: json.loads(b.decode("utf-8")),
                    auto_offset_reset="latest",
                )
                await asyncio.wait_for(consumer.start(), timeout=3.0)
                self._consumer = consumer
                self.backend_kind = "kafka"
                logger.info("AIOKafkaConsumer listening on %s (topic=%s).", self.bootstrap_servers, self.topic)
            except Exception as exc:
                if self.mode == "true":
                    raise
                self._consumer = None
                self.backend_kind = "memory"
                logger.warning("Kafka consumer unavailable (%s); using in-memory queue consumer.", exc)
        else:
            self.backend_kind = "memory"

        self._task = asyncio.create_task(self._consume_loop(), name="graph-pipeline-consumer")
        return self.backend_kind

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._consumer is not None:
            try:
                await self._consumer.stop()
            except Exception:
                pass
            self._consumer = None

    async def process_raw_tx(self, raw_tx: dict[str, Any]) -> dict[str, Any]:
        """Execute full Parse -> Graph stats -> Multi-view AI + XAI -> Persist -> Emit flow."""
        t0 = time.perf_counter()
        graph_stats = self.graph_store.preview_graph_stats(raw_tx)
        parsed = self.feature_extractor.extract(raw_tx, graph_stats)

        # Register features before building ego-subgraph tensor
        self.feature_cache[parsed.txid] = parsed.feature_vector
        if len(self.feature_cache) > 1500:
            oldest_key = next(iter(self.feature_cache))
            self.feature_cache.pop(oldest_key, None)

        # Temporarily seed node links? Better: query neighbors sharing addresses via store + current graph
        node_feats, edge_pairs = self.graph_store.get_local_neighborhood_vectors(
            parsed.txid,
            self.feature_cache,
            parsed.feature_vector,
        )

        # Run ML + XAI inference off the event loop so WS stays crisp (<1s target)
        score_result = await asyncio.to_thread(
            self.ml_engine.score_transaction,
            parsed,
            node_feats,
            edge_pairs,
        )

        # Persist scored tx and relationships into Neo4j / embedded graph store
        await self.graph_store.upsert_transaction(
            parsed,
            risk_score=score_result["risk_score"],
            severity=score_result["severity"],
            reason_code=score_result["primary_reason_code"],
        )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.processed_count += 1

        record = {
            "txid": parsed.txid,
            "timestamp": parsed.timestamp,
            "source": parsed.source,
            "scenario": parsed.scenario,
            "total_value_btc": parsed.total_value_btc,
            "fee_sats": parsed.fee_sats,
            "fee_rate_sat_vb": parsed.fee_rate_sat_vb,
            "vin_count": parsed.vin_count,
            "vout_count": parsed.vout_count,
            "vsize_vb": parsed.vsize_vb,
            "input_addresses": parsed.input_addresses[:12],
            "output_addresses": parsed.output_addresses[:12],
            "parent_txids": parsed.parent_txids[:8],
            "features": parsed.features,
            "temporal_series": parsed.temporal_series,
            "risk_score": score_result["risk_score"],
            "severity": score_result["severity"],
            "primary_reason_code": score_result["primary_reason_code"],
            "reason_codes": score_result["reason_codes"],
            "model_scores": score_result["model_scores"],
            "explanation": score_result["explanation"],
            "shap_contributions": score_result["shap_contributions"],
            "advisory_notice": score_result["advisory_notice"],
            "latency_ms": latency_ms,
            "status": "open",
            "analyst_notes": [],
        }
        await self.on_scored(record)
        return record

    async def _consume_loop(self) -> None:
        if self._consumer is not None and self.backend_kind == "kafka":
            async for msg in self._consumer:
                if not self._running:
                    break
                try:
                    await self.process_raw_tx(msg.value)
                except Exception as exc:
                    logger.exception("Error processing Kafka tx event: %s", exc)
        else:
            queue = self.memory_bus.topic_queue(self.topic)
            while self._running:
                envelope = await queue.get()
                try:
                    await self.process_raw_tx(envelope["value"])
                except Exception as exc:
                    logger.exception("Error processing buffered tx event: %s", exc)
                finally:
                    queue.task_done()
