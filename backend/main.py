"""MempoolSentinel FastAPI server enforcing read-only Bitcoin mempool telemetry.

Exposes REST & WebSocket endpoints:
  - GET  /api/health              (public)
  - GET  /api/auth/session        (public, non-401 session probe)
  - POST /api/auth/login          (public)
  - POST /api/auth/logout         (public, revokes active session)
  - GET  /api/auth/me             (auth required)
  - GET  /api/telemetry           (auth required)
  - GET  /api/transactions/live   (auth required)
  - WS   /api/transactions/live   (auth required)
  - GET  /api/alerts              (auth required)
  - GET  /api/alerts/{txid}/evidence (auth required)
  - POST /api/alerts/{txid}/action   (auth required)
  - GET  /api/graph/{txid}        (auth required)
  - POST /api/replay/trigger      (auth required)
  - POST /api/mode                (auth required)
  - POST /api/bitcoin/broadcast   (auth required, always 403 read-only)
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Ensure project root is importable when running `uvicorn backend.main:app`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from graph_service.consumer import GraphPipelineConsumer
from graph_service.features import FeatureExtractor
from graph_service.neo4j_store import GraphStore
from ingestion.kafka_producer import EventBusProducer, InMemoryEventBus
from ingestion.listener import MempoolIngestionService
from ml_service.engine import RiskEngine

from backend.auth import (
    SESSION_COOKIE_NAME,
    AuthStore,
    extract_request_token,
    extract_ws_token,
)
from backend.schemas import (
    AnalystActionRequest,
    AuthUser,
    HealthResponse,
    LoginRequest,
    LoginResponse,
    ModeSwitchRequest,
    ReplayTriggerRequest,
    SessionStatusResponse,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("mempoolsentinel.backend")

READ_ONLY_ENFORCED = os.getenv("READ_ONLY_TELEMETRY", "true").lower() != "false"


class WebSocketHub:
    """Broadcasts scored mempool events and telemetry heartbeats to authenticated dashboards."""

    def __init__(self) -> None:
        self._connections: dict[WebSocket, str] = {}
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, session_jti: str) -> None:
        await ws.accept()
        async with self._lock:
            self._connections[ws] = session_jti

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._connections.pop(ws, None)

    async def disconnect_session(self, session_jti: str) -> None:
        async with self._lock:
            targets = [ws for ws, jti in self._connections.items() if jti == session_jti]
            for ws in targets:
                self._connections.pop(ws, None)
        for ws in targets:
            try:
                await ws.close(code=1008, reason="Session revoked")
            except Exception:
                pass

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._connections.keys())
        if not targets:
            return
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.pop(ws, None)


class SentinelState:
    """In-process state registry wired to ingestion, Kafka, Neo4j, and ML engine."""

    def __init__(
        self,
        weights_dir: Path | None = None,
        auto_start_stream: bool = True,
        auth_db_path: Path | None = None,
    ) -> None:
        self.auth_store = AuthStore(db_path=auth_db_path)
        self.memory_bus = InMemoryEventBus()
        self.producer = EventBusProducer(memory_bus=self.memory_bus)
        self.graph_store = GraphStore()
        self.feature_extractor = FeatureExtractor()
        self.ml_engine = RiskEngine(
            weights_dir=weights_dir or (PROJECT_ROOT / "ml_service" / "weights"),
            auto_train=True,
        )
        self.ingestion = MempoolIngestionService(producer=self.producer)
        self.consumer = GraphPipelineConsumer(
            graph_store=self.graph_store,
            feature_extractor=self.feature_extractor,
            ml_engine=self.ml_engine,
            on_scored=self._handle_scored_tx,
            memory_bus=self.memory_bus,
        )
        self.ws_hub = WebSocketHub()
        self.auto_start_stream = auto_start_stream

        self.transactions: deque[dict[str, Any]] = deque(maxlen=400)
        self.tx_index: dict[str, dict[str, Any]] = {}
        self.audit_log: deque[dict[str, Any]] = deque(maxlen=500)
        self.latencies_ms: deque[float] = deque(maxlen=300)
        self.arrival_times: deque[float] = deque(maxlen=300)
        self.started_at: float = time.time()

    async def startup(self) -> None:
        await asyncio.to_thread(self.ml_engine.load)
        await self.graph_store.start()
        await self.producer.start()
        await self.consumer.start()
        if self.auto_start_stream:
            await self.ingestion.start(warm_seed_count=18)

    async def shutdown(self) -> None:
        await self.ingestion.stop()
        await self.consumer.stop()
        await self.producer.stop()
        await self.graph_store.close()

    async def _handle_scored_tx(self, record: dict[str, Any]) -> None:
        # Preserve analyst state if same txid is re-ingested
        prev = self.tx_index.get(record["txid"])
        if prev and prev.get("status") != "open":
            record["status"] = prev["status"]
            record["analyst_notes"] = list(prev.get("analyst_notes", []))

        self.tx_index[record["txid"]] = record
        # Deduplicate queue head if updated
        if prev is not None:
            try:
                self.transactions.remove(prev)
            except ValueError:
                pass
        self.transactions.appendleft(record)
        self.latencies_ms.append(float(record.get("latency_ms", 0.0)))
        self.arrival_times.append(time.time())

        # Keep index bounded
        if len(self.tx_index) > 600:
            oldest_key = next(iter(self.tx_index))
            if self.tx_index[oldest_key] not in self.transactions:
                self.tx_index.pop(oldest_key, None)

        await self.ws_hub.broadcast(
            {
                "type": "transaction",
                "data": record,
                "telemetry": self.build_telemetry(),
            }
        )

    def build_telemetry(self) -> dict[str, Any]:
        now = time.time()
        recent_10s = [t for t in self.arrival_times if now - t <= 10.0]
        tps = round(len(recent_10s) / 10.0, 2)

        lats = list(self.latencies_ms)
        if lats:
            arr = np.asarray(lats, dtype=np.float64)
            avg_lat = round(float(arr.mean()), 1)
            p95_lat = round(float(np.percentile(arr, 95)), 1)
            under_1s = round(float((arr < 1000.0).mean() * 100.0), 1)
        else:
            avg_lat = 0.0
            p95_lat = 0.0
            under_1s = 100.0

        tx_list = list(self.transactions)
        high_count = sum(1 for t in tx_list if t["severity"] == "HIGH")
        med_count = sum(1 for t in tx_list if t["severity"] == "MEDIUM")
        flagged_count = sum(1 for t in tx_list if t.get("status") == "flagged")

        return {
            "tps": tps,
            "active_unconfirmed_tx": len(tx_list),
            "avg_latency_ms": avg_lat,
            "p95_latency_ms": p95_lat,
            "under_1s_ratio": under_1s,
            "total_scored": self.consumer.processed_count,
            "high_risk_count": high_count,
            "medium_risk_count": med_count,
            "flagged_count": flagged_count,
            "mode": self.ingestion.mode,
            "live_connected": self.ingestion.status["live_connected"],
            "read_only_telemetry": READ_ONLY_ENFORCED,
            "kafka_transport": self.producer.backend_kind,
            "graph_backend": self.graph_store.backend_kind,
            "drift": self.ml_engine.drift_summary(),
            "model_metrics": self.ml_engine.metrics.get("models", {}),
        }

    def list_transactions(
        self,
        limit: int = 80,
        search: str = "",
        severity: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        q = search.strip().lower()
        sev = severity.upper().strip() if severity else None
        st = status.lower().strip() if status else None

        results: list[dict[str, Any]] = []
        for tx in self.transactions:
            if sev and tx["severity"] != sev:
                continue
            if st and tx.get("status", "open") != st:
                continue
            if q:
                hay = " ".join(
                    [tx["txid"], tx.get("primary_reason_code", "")]
                    + tx.get("input_addresses", [])
                    + tx.get("output_addresses", [])
                ).lower()
                if q not in hay:
                    continue
            results.append(tx)
            if len(results) >= limit:
                break
        return results


def create_app(
    weights_dir: Path | None = None,
    auto_start_stream: bool = True,
    auth_db_path: Path | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    state = SentinelState(
        weights_dir=weights_dir,
        auto_start_stream=auto_start_stream,
        auth_db_path=auth_db_path,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await state.startup()
        try:
            yield
        finally:
            await state.shutdown()

    app = FastAPI(
        title="MempoolSentinel API",
        description="Read-only AI-based Bitcoin mempool surveillance and explainable forensic engine.",
        version="2.4.0",
        lifespan=lifespan,
    )
    app.state.sentinel = state

    origins_env = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    )
    origins = [o.strip() for o in origins_env.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def enforce_read_only_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-MempoolSentinel-Mode"] = "read-only-telemetry"
        response.headers["X-Bitcoin-Network-Write"] = "disabled"
        return response

    async def require_auth(request: Request) -> dict[str, Any]:
        token = extract_request_token(request)
        session = state.auth_store.verify_token(token or "")
        if session is None:
            raise HTTPException(
                status_code=401,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return session

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="MempoolSentinel",
            read_only_telemetry=READ_ONLY_ENFORCED,
            mode=state.ingestion.mode,
            kafka_transport=state.producer.backend_kind,
            graph_backend=state.graph_store.backend_kind,
            models_loaded=state.ml_engine.loaded,
            processed_transactions=state.consumer.processed_count,
            version="2.4.0",
        )

    @app.get("/api/auth/session", response_model=SessionStatusResponse)
    async def auth_session(request: Request) -> SessionStatusResponse:
        """Non-401 session probe used on app bootstrap to avoid browser console errors."""
        token = extract_request_token(request)
        session = state.auth_store.verify_token(token or "")
        demo_hint = state.auth_store.demo_username if state.auth_store.show_demo_hint else None
        if session is None:
            return SessionStatusResponse(
                authenticated=False,
                user=None,
                expires_at=None,
                demo_username=demo_hint,
                read_only_telemetry=READ_ONLY_ENFORCED,
            )
        return SessionStatusResponse(
            authenticated=True,
            user=AuthUser(**session["user"]),
            expires_at=session["expires_at"],
            demo_username=demo_hint,
            read_only_telemetry=READ_ONLY_ENFORCED,
        )

    @app.post("/api/auth/login", response_model=LoginResponse)
    async def auth_login(payload: LoginRequest, request: Request, response: Response) -> LoginResponse:
        client_ip = request.client.host if request.client else "unknown"
        user = await asyncio.to_thread(
            state.auth_store.authenticate,
            payload.username,
            payload.password,
            client_ip,
        )
        token, exp, _jti = state.auth_store.issue_token(user, remember_me=payload.remember_me)
        max_age = (
            state.auth_store.remember_ttl if payload.remember_me else state.auth_store.default_ttl
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=max_age,
            httponly=True,
            samesite="lax",
            secure=state.auth_store.secure_cookie,
            path="/",
        )
        return LoginResponse(
            ok=True,
            user=AuthUser(**user),
            expires_at=exp,
            token_type="bearer",
            access_token=token,
        )

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request, response: Response) -> dict[str, Any]:
        token = extract_request_token(request)
        revoked_jti = state.auth_store.revoke_token(token)
        if revoked_jti:
            await state.ws_hub.disconnect_session(revoked_jti)
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            samesite="lax",
            secure=state.auth_store.secure_cookie,
        )
        return {"ok": True}

    @app.get("/api/auth/me")
    async def auth_me(session: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
        return {
            "user": session["user"],
            "expires_at": session["expires_at"],
            "read_only_telemetry": READ_ONLY_ENFORCED,
        }

    @app.get("/api/telemetry")
    async def get_telemetry(_session: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
        return state.build_telemetry()

    @app.get("/api/transactions/live")
    async def get_live_transactions(
        limit: int = Query(default=80, ge=1, le=300),
        search: str = Query(default=""),
        severity: str | None = Query(default=None),
        status: str | None = Query(default=None),
        _session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        items = state.list_transactions(limit=limit, search=search, severity=severity, status=status)
        return {
            "transactions": items,
            "telemetry": state.build_telemetry(),
            "read_only": READ_ONLY_ENFORCED,
        }

    @app.websocket("/api/transactions/live")
    async def ws_live_transactions(websocket: WebSocket) -> None:
        token = extract_ws_token(websocket)
        session = state.auth_store.verify_token(token or "")
        if session is None:
            await websocket.close(code=1008, reason="Authentication required")
            return
        await state.ws_hub.connect(websocket, session["jti"])
        try:
            await websocket.send_json(
                {
                    "type": "snapshot",
                    "transactions": state.list_transactions(limit=60),
                    "telemetry": state.build_telemetry(),
                }
            )
            while True:
                # Keep socket alive and respond to optional client pings
                try:
                    msg = await asyncio.wait_for(websocket.receive_text(), timeout=20.0)
                    if msg.strip().lower() == "ping":
                        await websocket.send_json({"type": "pong", "telemetry": state.build_telemetry()})
                except asyncio.TimeoutError:
                    await websocket.send_json({"type": "heartbeat", "telemetry": state.build_telemetry()})
        except WebSocketDisconnect:
            pass
        finally:
            await state.ws_hub.disconnect(websocket)

    @app.get("/api/alerts")
    async def get_alerts(
        min_score: float = Query(default=50.0, ge=0.0, le=100.0),
        status: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=300),
        _session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        alerts = [
            tx
            for tx in state.transactions
            if tx["risk_score"] >= min_score and (status is None or tx.get("status", "open") == status)
        ]
        alerts.sort(key=lambda t: (-float(t["risk_score"]), -float(t["timestamp"])))
        return {
            "alerts": alerts[:limit],
            "total": len(alerts),
            "read_only": READ_ONLY_ENFORCED,
            "audit_log": list(state.audit_log)[:25],
        }

    @app.post("/api/alerts/{txid}/action")
    async def record_analyst_action(
        txid: str,
        payload: AnalystActionRequest,
        session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        tx = state.tx_index.get(txid)
        if tx is None:
            raise HTTPException(status_code=404, detail=f"Transaction {txid} not found.")

        status_map = {
            "flag_suspicious": "flagged",
            "dismiss_false_positive": "dismissed",
            "reopen": "open",
        }
        new_status = status_map[payload.action]
        tx["status"] = new_status
        audit_entry = {
            "txid": txid,
            "action": payload.action,
            "status": new_status,
            "note": payload.note.strip(),
            "analyst": session["user"]["username"],
            "recorded_at": round(time.time(), 3),
        }
        tx.setdefault("analyst_notes", []).insert(0, audit_entry)
        state.audit_log.appendleft(audit_entry)

        await state.ws_hub.broadcast(
            {
                "type": "alert_update",
                "data": tx,
                "telemetry": state.build_telemetry(),
            }
        )
        return {"ok": True, "transaction": tx, "audit_entry": audit_entry}

    @app.get("/api/alerts/{txid}/evidence")
    async def export_evidence(
        txid: str,
        _session: dict[str, Any] = Depends(require_auth),
    ) -> JSONResponse:
        tx = state.tx_index.get(txid)
        if tx is None:
            raise HTTPException(status_code=404, detail=f"Transaction {txid} not found.")
        subgraph = state.graph_store.get_ego_subgraph(txid, max_hops=2)
        bundle = {
            "report_type": "MempoolSentinel Forensic Evidence Bundle",
            "generated_at": round(time.time(), 3),
            "read_only_telemetry": READ_ONLY_ENFORCED,
            "advisory_notice": tx.get("advisory_notice"),
            "transaction": {
                "txid": tx["txid"],
                "timestamp": tx["timestamp"],
                "total_value_btc": tx["total_value_btc"],
                "fee_sats": tx["fee_sats"],
                "fee_rate_sat_vb": tx["fee_rate_sat_vb"],
                "vin_count": tx["vin_count"],
                "vout_count": tx["vout_count"],
                "vsize_vb": tx["vsize_vb"],
                "input_addresses": tx["input_addresses"],
                "output_addresses": tx["output_addresses"],
                "source": tx["source"],
            },
            "risk_assessment": {
                "composite_risk_score": tx["risk_score"],
                "severity": tx["severity"],
                "primary_reason_code": tx["primary_reason_code"],
                "reason_codes": tx["reason_codes"],
                "model_scores": tx["model_scores"],
                "explanation": tx["explanation"],
                "shap_contributions": tx["shap_contributions"],
            },
            "features": tx["features"],
            "graph_summary": subgraph["summary"],
            "investigator_status": tx.get("status", "open"),
            "audit_history": tx.get("analyst_notes", []),
        }
        return JSONResponse(
            content=bundle,
            headers={"Content-Disposition": f'attachment; filename="evidence-{txid[:12]}.json"'},
        )

    @app.get("/api/graph/{txid}")
    async def get_graph(
        txid: str,
        hops: int = Query(default=2, ge=1, le=3),
        _session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        subgraph = state.graph_store.get_ego_subgraph(txid, max_hops=hops)
        if not subgraph["nodes"]:
            raise HTTPException(status_code=404, detail=f"No graph neighborhood found for txid {txid}.")
        return subgraph

    @app.post("/api/replay/trigger")
    async def trigger_replay_burst(
        payload: ReplayTriggerRequest | None = None,
        _session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        burst_size = payload.burst_size if payload else 12
        txids = await state.ingestion.trigger_replay_burst(size=burst_size)
        return {
            "ok": True,
            "mode": state.ingestion.mode,
            "burst_count": len(txids),
            "txids": txids,
            "read_only": READ_ONLY_ENFORCED,
        }

    @app.post("/api/mode")
    async def switch_mode(
        payload: ModeSwitchRequest,
        _session: dict[str, Any] = Depends(require_auth),
    ) -> dict[str, Any]:
        mode = state.ingestion.set_mode(payload.mode)
        telemetry = state.build_telemetry()
        await state.ws_hub.broadcast({"type": "telemetry", "telemetry": telemetry})
        return {"ok": True, "mode": mode, "telemetry": telemetry}

    @app.post("/api/bitcoin/broadcast")
    async def block_network_writes(_session: dict[str, Any] = Depends(require_auth)) -> JSONResponse:
        """Explicit guardrail endpoint confirming Bitcoin network writes are forbidden."""
        return JSONResponse(
            status_code=403,
            content={
                "error": "Read-only telemetry enforcement active. MempoolSentinel never broadcasts or modifies Bitcoin transactions.",
            },
        )

    # Optional single-container SPA serving (used on Render and unified Docker deployments)
    serve_frontend = os.getenv("SERVE_FRONTEND", "auto").lower() != "false"
    dist_env = os.getenv("FRONTEND_DIST_DIR")
    resolved_dist = (
        Path(frontend_dist_dir)
        if frontend_dist_dir is not None
        else (Path(dist_env) if dist_env else (PROJECT_ROOT / "frontend" / "dist"))
    ).resolve()
    index_file = resolved_dist / "index.html"

    if serve_frontend and index_file.is_file():
        assets_dir = resolved_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            # Never mask missing API routes with index.html
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            if full_path:
                candidate = (resolved_dist / full_path).resolve()
                if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                    return FileResponse(str(candidate))
            return FileResponse(str(index_file))

    return app


app = create_app()
