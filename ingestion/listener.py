"""Async Bitcoin mempool listener supporting Mempool.space WS/API & Deterministic Replay."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx

from .kafka_producer import EventBusProducer
from .replay_data_generator import generate_replay_dataset, write_replay_dataset

logger = logging.getLogger(__name__)

try:
    import websockets  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional at unit-test time
    websockets = None  # type: ignore[assignment]


class MempoolIngestionService:
    """Read-only mempool telemetry listener publishing raw transactions to Kafka."""

    def __init__(
        self,
        producer: EventBusProducer,
        mode: str | None = None,
        ws_url: str | None = None,
        rest_base: str | None = None,
        replay_path: str | Path | None = None,
        replay_interval: float | None = None,
    ) -> None:
        self.producer = producer
        requested_mode = (mode or os.getenv("MEMPOOL_MODE", "replay")).lower()
        self.mode: str = "live" if requested_mode == "live" else "replay"
        self.ws_url = ws_url or os.getenv("MEMPOOL_WS_URL", "wss://mempool.space/api/v1/ws")
        self.rest_base = (rest_base or os.getenv("MEMPOOL_REST_BASE", "https://mempool.space/api")).rstrip("/")
        self.replay_path = Path(
            replay_path
            or os.getenv("REPLAY_DATA_PATH", str(Path(__file__).parent / "data" / "replay_mempool.json"))
        )
        self.replay_interval = float(
            replay_interval if replay_interval is not None else os.getenv("REPLAY_INTERVAL_SECONDS", "1.6")
        )
        self._replay_records: list[dict[str, Any]] = []
        self._cursor: int = 0
        self._burst_cycle: int = 0
        self._replay_clock: float | None = None
        self._prev_offset: float | None = None
        self._running: bool = False
        self._task: asyncio.Task[None] | None = None
        self._published_count: int = 0
        self._last_error: str | None = None
        self._live_connected: bool = False

    def load_replay_records(self) -> list[dict[str, Any]]:
        if not self.replay_path.exists():
            write_replay_dataset(self.replay_path)
        records = json.loads(self.replay_path.read_text(encoding="utf-8"))
        if not isinstance(records, list) or not records:
            records = generate_replay_dataset()
        self._replay_records = records
        return records

    @property
    def status(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "read_only": True,
            "transport": self.producer.backend_kind,
            "live_connected": self._live_connected,
            "published_count": self._published_count,
            "last_error": self._last_error,
            "replay_size": len(self._replay_records),
        }

    def set_mode(self, new_mode: str) -> str:
        normalized = new_mode.lower().strip()
        if normalized not in {"live", "replay"}:
            raise ValueError("Mode must be 'live' or 'replay'.")
        self.mode = normalized
        self._last_error = None
        if normalized == "replay":
            self._live_connected = False
        return self.mode

    async def start(self, warm_seed_count: int = 16) -> None:
        if not self._replay_records:
            self.load_replay_records()
        self._running = True
        if warm_seed_count > 0:
            await self.seed_initial_batch(warm_seed_count)
        self._task = asyncio.create_task(self._run_loop(), name="mempool-ingestion-loop")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def _next_replay_tx(self, scenario_filter: set[str] | None = None) -> dict[str, Any]:
        if not self._replay_records:
            self.load_replay_records()

        total = len(self._replay_records)
        chosen: dict[str, Any] | None = None
        for _ in range(total):
            candidate = self._replay_records[self._cursor % total]
            self._cursor = (self._cursor + 1) % total
            if scenario_filter is None or candidate.get("scenario") in scenario_filter:
                chosen = candidate
                break
        if chosen is None:
            chosen = self._replay_records[0]

        tx = json.loads(json.dumps(chosen))
        # Preserve authentic relative inter-arrival deltas (e.g., 0.08-0.24s peel
        # chains vs. 2-4s normal flow) while anchoring the clock to real wall time.
        raw_offset = float(chosen.get("timestamp_offset", 0.0))
        now = time.time()
        if self._replay_clock is None or self._prev_offset is None or raw_offset < self._prev_offset:
            self._replay_clock = now
        else:
            delta = max(0.08, min(3.8, raw_offset - self._prev_offset))
            self._replay_clock = min(now + 0.5, max(self._replay_clock + delta, now - 5.0))
        self._prev_offset = raw_offset
        tx["timestamp"] = round(self._replay_clock, 3)
        tx["source"] = "deterministic_replay"
        # Preserve original txid during first pass so graph chains align cleanly.
        if self._burst_cycle > 0:
            suffix = f"{self._burst_cycle:02x}"
            tx["txid"] = tx["txid"][:-2] + suffix
            for inp in tx.get("vin", []):
                if isinstance(inp.get("txid"), str) and len(inp["txid"]) == 64:
                    inp["txid"] = inp["txid"][:-2] + suffix
        if self._cursor == 0:
            self._burst_cycle += 1
        return tx

    async def seed_initial_batch(self, count: int = 16) -> int:
        """Immediately populate the pipeline with a realistic mix of normal + alert transactions."""
        if not self._replay_records:
            self.load_replay_records()
        # Seed a calm baseline with 1 mixing hub, 1 fee outlier, and 1 combined-threat cluster
        # while preserving their authentic relative inter-arrival offsets.
        curated_indices = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 18, 22, 33, 34, 35]
        sent = 0
        now = time.time()
        slice_records = [self._replay_records[i] for i in curated_indices[:count] if i < len(self._replay_records)]
        max_off = max((float(r.get("timestamp_offset", 0.0)) for r in slice_records), default=0.0)
        for rec in slice_records:
            tx = json.loads(json.dumps(rec))
            off = float(rec.get("timestamp_offset", 0.0))
            tx["timestamp"] = round(now - max(0.0, max_off - off), 3)
            tx["source"] = "deterministic_replay"
            await self.producer.publish(tx["txid"], tx)
            self._published_count += 1
            sent += 1
        self._replay_clock = now
        self._prev_offset = max_off
        self._cursor = min(36, len(self._replay_records))
        return sent

    async def trigger_replay_burst(self, size: int = 12) -> list[str]:
        """Inject a high-visibility deterministic burst mixing anomalies and multi-hop chains."""
        if not self._replay_records:
            self.load_replay_records()

        burst_scenarios = {"mixing_cluster", "peel_chain", "fee_outlier", "combined_threat", "burst_velocity"}
        txids: list[str] = []
        self._burst_cycle += 1
        tag = f"b{self._burst_cycle % 99:02d}"
        candidates = [r for r in self._replay_records if r.get("scenario") in burst_scenarios]
        selected = candidates[: max(1, min(size, len(candidates)))]
        now = time.time()
        for i, template in enumerate(selected):
            tx = json.loads(json.dumps(template))
            base_id = tx["txid"]
            # Rewrite txid deterministically per burst while preserving intra-burst parent links
            tx["txid"] = f"{tag}{base_id[3:]}"
            for inp in tx.get("vin", []):
                prev = inp.get("txid", "")
                if any(c["txid"] == prev for c in selected):
                    inp["txid"] = f"{tag}{prev[3:]}"
            tx["timestamp"] = round(now + i * 0.08, 3)
            tx["source"] = "replay_burst"
            await self.producer.publish(tx["txid"], tx)
            self._published_count += 1
            txids.append(tx["txid"])
            await asyncio.sleep(0.03)
        return txids

    async def _run_loop(self) -> None:
        while self._running:
            try:
                if self.mode == "live":
                    await self._stream_live_mempool()
                else:
                    tx = self._next_replay_tx()
                    await self.producer.publish(tx["txid"], tx)
                    self._published_count += 1
                    await asyncio.sleep(self.replay_interval)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = str(exc)
                self._live_connected = False
                logger.warning("Ingestion loop error (%s); continuing via replay fallback.", exc)
                tx = self._next_replay_tx()
                await self.producer.publish(tx["txid"], tx)
                self._published_count += 1
                await asyncio.sleep(min(2.5, max(0.8, self.replay_interval)))

    async def _stream_live_mempool(self) -> None:
        """Connect read-only to Mempool.space WS and enrich newly added transactions via REST."""
        if websockets is None:
            raise RuntimeError("websockets package is unavailable.")

        async with websockets.connect(self.ws_url, ping_interval=20, open_timeout=8) as ws:
            await ws.send(json.dumps({"track-mempool": True}))
            self._live_connected = True
            self._last_error = None
            async with httpx.AsyncClient(timeout=6.0) as client:
                while self._running and self.mode == "live":
                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=15.0)
                    data = json.loads(raw_msg)
                    added = data.get("added")
                    if not added:
                        continue
                    txid = added.get("txid") if isinstance(added, dict) else None
                    if not txid or not isinstance(txid, str):
                        continue
                    tx_payload = await self._fetch_rest_tx(client, txid, added)
                    tx_payload["timestamp"] = round(time.time(), 3)
                    tx_payload["source"] = "mempool_space_live"
                    await self.producer.publish(txid, tx_payload)
                    self._published_count += 1
                    # Rate-limit enrichment cleanly to avoid hitting public API caps
                    await asyncio.sleep(0.8)

    async def _fetch_rest_tx(self, client: httpx.AsyncClient, txid: str, summary: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = await client.get(f"{self.rest_base}/tx/{txid}")
            if resp.status_code == 200:
                tx = resp.json()
                vsize = max(1, int(tx.get("weight", 400)) // 4)
                tx.setdefault("vsize", vsize)
                tx.setdefault("fee", int(summary.get("fee", 0)))
                return tx
        except Exception as exc:
            logger.debug("REST enrichment skipped for %s: %s", txid, exc)

        vsize = max(1, int(summary.get("vsize", 180)))
        value = int(summary.get("value", 0))
        fee = int(summary.get("fee", 0))
        return {
            "txid": txid,
            "version": 2,
            "locktime": 0,
            "vsize": vsize,
            "weight": vsize * 4,
            "fee": fee,
            "vin": [],
            "vout": [{"scriptpubkey_address": f"unknown_{txid[:10]}", "value": value}],
            "status": {"confirmed": False},
        }
