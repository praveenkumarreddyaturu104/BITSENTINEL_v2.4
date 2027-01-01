"""Pytest suite covering ingestion, graph features, ML/XAI engine, and FastAPI endpoints."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.main import create_app
from graph_service.features import FEATURE_NAMES, FeatureExtractor
from graph_service.neo4j_store import GraphStore
from ingestion.replay_data_generator import generate_replay_dataset
from ml_service.engine import RiskEngine
from ml_service.feature_schema import ELLIPTIC_TOTAL_FEATURES, generate_synthetic_elliptic_dataset
from ml_service.xai import XAIExplainer


@pytest.fixture(scope="session")
def trained_weights_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Reuse pre-trained repo weights if present, otherwise train into tmp dir."""
    repo_weights = PROJECT_ROOT / "ml_service" / "weights"
    if (repo_weights / "graphsage.pt").exists() and (repo_weights / "isolation_forest.joblib").exists():
        return repo_weights
    from ml_service.train_models import train_all

    out = tmp_path_factory.mktemp("weights")
    train_all(weights_dir=out, epochs_gnn=25, epochs_lstm=10)
    return out


def test_replay_dataset_schema_and_determinism() -> None:
    ds_a = generate_replay_dataset(seed=42, count=50)
    ds_b = generate_replay_dataset(seed=42, count=50)
    assert len(ds_a) == 50
    assert ds_a == ds_b
    scenarios = {tx["scenario"] for tx in ds_a}
    assert {"normal", "mixing_cluster", "fee_outlier", "peel_chain", "combined_threat"}.issubset(scenarios)
    for tx in ds_a:
        assert len(tx["txid"]) == 64
        assert tx["status"]["confirmed"] is False
        assert tx["fee"] > 0
        assert tx["vsize"] > 0


def test_elliptic_schema_generator() -> None:
    bundle = generate_synthetic_elliptic_dataset(n_nodes=400, n_time_steps=12, seed=7)
    assert bundle.elliptic_features.shape == (400, ELLIPTIC_TOTAL_FEATURES)
    assert bundle.live_features.shape == (400, len(FEATURE_NAMES))
    assert bundle.temporal_sequences.shape[0] == 400
    assert bundle.edge_index.shape[0] == 2
    assert set(np.unique(bundle.labels)).issubset({0, 1})
    assert bundle.labels.sum() > 10


def test_feature_extractor_and_graph_store_multihop() -> None:
    txs = generate_replay_dataset(seed=42, count=30)
    extractor = FeatureExtractor()
    store = GraphStore(mode="false")

    parsed_list = []
    for raw in txs:
        raw = dict(raw)
        raw["timestamp"] = 1_735_570_000.0 + float(raw["timestamp_offset"])
        stats = store.preview_graph_stats(raw)
        parsed = extractor.extract(raw, stats)
        assert len(parsed.feature_vector) == len(FEATURE_NAMES)
        assert all(np.isfinite(v) for v in parsed.feature_vector)
        asyncio.run(store.upsert_transaction(parsed, risk_score=75.0 if raw["scenario"] != "normal" else 15.0, severity="HIGH" if raw["scenario"] != "normal" else "LOW"))
        parsed_list.append(parsed)

    # Pick mixing hub transaction which has multi-hop downstream links
    mix_tx = next(p for p in parsed_list if p.scenario == "mixing_cluster")
    sub = store.get_ego_subgraph(mix_tx.txid, max_hops=2)
    assert sub["summary"]["node_count"] >= 8
    assert sub["summary"]["edge_count"] >= 8
    assert sub["summary"]["anomalous_edges"] > 0
    assert any(n["data"]["is_focus"] for n in sub["nodes"])


def test_xai_reason_code_mapping() -> None:
    explainer = XAIExplainer(
        iso_forest=None,
        background_scaled=np.zeros((1, len(FEATURE_NAMES))),
        feature_means=np.zeros(len(FEATURE_NAMES)),
        feature_stds=np.ones(len(FEATURE_NAMES)),
    )
    primary, codes = explainer.map_reason_codes(graph_score=80, iso_score=25, lstm_score=20, composite_score=55)
    assert primary == "Graph anomaly"
    assert any(c["code"] == "Graph anomaly" for c in codes)

    primary, codes = explainer.map_reason_codes(graph_score=20, iso_score=78, lstm_score=22, composite_score=51)
    assert primary == "Feature anomaly"

    primary, codes = explainer.map_reason_codes(graph_score=20, iso_score=22, lstm_score=82, composite_score=52)
    assert primary == "Temporal anomaly"

    primary, codes = explainer.map_reason_codes(graph_score=84, iso_score=75, lstm_score=72, composite_score=88)
    assert primary == "Combined signal"
    assert len(codes) >= 3

    primary, _ = explainer.map_reason_codes(graph_score=10, iso_score=15, lstm_score=12, composite_score=12)
    assert primary == "Normal flow"


def test_risk_engine_loads_and_scores(trained_weights_dir: Path) -> None:
    engine = RiskEngine(weights_dir=trained_weights_dir, auto_train=False)
    engine.load()
    assert engine.loaded is True

    extractor = FeatureExtractor()
    raw_txs = generate_replay_dataset(seed=42, count=25)
    normal_raw = dict(raw_txs[0], timestamp=1_735_570_001.0)
    threat_raw = dict(next(t for t in raw_txs if t["scenario"] == "mixing_cluster"), timestamp=1_735_570_002.0)

    normal_parsed = extractor.extract(normal_raw, {"address_degree": 2.0, "neighborhood_density": 0.12, "transaction_depth": 0})
    threat_parsed = extractor.extract(threat_raw, {"address_degree": 15.0, "neighborhood_density": 0.85, "transaction_depth": 4})

    normal_res = engine.score_transaction(normal_parsed, [normal_parsed.feature_vector], [(0, 0)])
    threat_res = engine.score_transaction(threat_parsed, [threat_parsed.feature_vector, normal_parsed.feature_vector], [(1, 0), (0, 1)])

    assert 0.0 <= normal_res["risk_score"] <= 100.0
    assert 0.0 <= threat_res["risk_score"] <= 100.0
    assert threat_res["risk_score"] > normal_res["risk_score"]
    assert len(threat_res["shap_contributions"]) == 8
    assert threat_res["primary_reason_code"] in {
        "Graph anomaly",
        "Feature anomaly",
        "Temporal anomaly",
        "Combined signal",
    }
    assert "advisory" in threat_res["advisory_notice"].lower()


def test_fastapi_rest_websocket_and_read_only_enforcement(
    trained_weights_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KAFKA_ENABLED", "false")
    monkeypatch.setenv("NEO4J_ENABLED", "false")
    monkeypatch.setenv("REPLAY_INTERVAL_SECONDS", "0.5")
    monkeypatch.setenv("AUTH_DEMO_USERNAME", "analyst")
    monkeypatch.setenv("AUTH_DEMO_PASSWORD", "UnitTest!2026")

    auth_db = tmp_path / "auth_test.db"
    app = create_app(weights_dir=trained_weights_dir, auto_start_stream=True, auth_db_path=auth_db)
    with TestClient(app) as client:
        import time
        from starlette.websockets import WebSocketDisconnect

        # Public health check stays open
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.headers["X-MempoolSentinel-Mode"] == "read-only-telemetry"
        assert health.headers["X-Bitcoin-Network-Write"] == "disabled"
        hdata = health.json()
        assert hdata["read_only_telemetry"] is True
        assert hdata["models_loaded"] is True
        assert hdata["version"] == "2.4.0"

        # Non-401 session probe works cleanly before login
        probe = client.get("/api/auth/session")
        assert probe.status_code == 200
        assert probe.json()["authenticated"] is False
        assert probe.json()["demo_username"] == "analyst"

        # Protected REST routes and WS require authentication
        for path in [
            "/api/auth/me",
            "/api/telemetry",
            "/api/transactions/live",
            "/api/alerts",
            "/api/graph/deadbeef",
            "/api/alerts/deadbeef/evidence",
        ]:
            assert client.get(path).status_code == 401
        for path, body in [
            ("/api/alerts/deadbeef/action", {"action": "flag_suspicious"}),
            ("/api/replay/trigger", {"burst_size": 2}),
            ("/api/mode", {"mode": "replay"}),
            ("/api/bitcoin/broadcast", {}),
        ]:
            assert client.post(path, json=body).status_code == 401

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/api/transactions/live"):
                pass
        assert exc_info.value.code == 1008

        # Invalid password rejected
        bad = client.post("/api/auth/login", json={"username": "analyst", "password": "wrong"})
        assert bad.status_code == 401

        # Valid login sets HttpOnly cookie and returns bearer token
        login_res = client.post(
            "/api/auth/login",
            json={"username": "analyst", "password": "UnitTest!2026", "remember_me": True},
        )
        assert login_res.status_code == 200
        ldata = login_res.json()
        assert ldata["user"]["username"] == "analyst"
        assert "ms_session" in login_res.headers.get("set-cookie", "")
        assert "httponly" in login_res.headers.get("set-cookie", "").lower()
        bearer_token = ldata["access_token"]

        # Session probe and /api/auth/me now confirm authenticated state
        probe_auth = client.get("/api/auth/session")
        assert probe_auth.status_code == 200
        assert probe_auth.json()["authenticated"] is True
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["username"] == "analyst"

        # Allow seeded batch to drain through pipeline
        for _ in range(40):
            r = client.get("/api/transactions/live?limit=50")
            if r.status_code == 200 and len(r.json()["transactions"]) >= 12:
                break
            time.sleep(0.15)

        # Confirm explicit Bitcoin network write blocking when authenticated
        blocked = client.post("/api/bitcoin/broadcast")
        assert blocked.status_code == 403

        live = client.get("/api/transactions/live?limit=50")
        assert live.status_code == 200
        txs = live.json()["transactions"]
        assert len(txs) >= 12
        sample_tx = txs[0]
        assert sample_tx["latency_ms"] < 1000.0

        # Graph endpoint
        graph_resp = client.get(f"/api/graph/{sample_tx['txid']}?hops=2")
        assert graph_resp.status_code == 200
        gdata = graph_resp.json()
        assert gdata["summary"]["node_count"] >= 2
        assert any(n["data"]["is_focus"] for n in gdata["nodes"])

        # Analyst action + evidence export (with analyst attribution)
        act = client.post(
            f"/api/alerts/{sample_tx['txid']}/action",
            json={"action": "flag_suspicious", "note": "Unit test escalation"},
        )
        assert act.status_code == 200
        assert act.json()["transaction"]["status"] == "flagged"
        assert act.json()["audit_entry"]["analyst"] == "analyst"

        ev = client.get(f"/api/alerts/{sample_tx['txid']}/evidence")
        assert ev.status_code == 200
        ev_json = ev.json()
        assert ev_json["investigator_status"] == "flagged"
        assert ev_json["read_only_telemetry"] is True
        assert "risk_assessment" in ev_json

        # Alerts endpoint
        alerts = client.get("/api/alerts?min_score=0")
        assert alerts.status_code == 200
        assert alerts.json()["total"] >= 1

        # Replay burst trigger
        burst = client.post("/api/replay/trigger", json={"burst_size": 4})
        assert burst.status_code == 200
        assert burst.json()["burst_count"] == 4

        # Mode toggle
        mode_res = client.post("/api/mode", json={"mode": "replay"})
        assert mode_res.status_code == 200
        assert mode_res.json()["mode"] == "replay"

        # Authenticated WebSocket snapshot handshake (via HttpOnly cookie)
        with client.websocket_connect("/api/transactions/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"
            assert isinstance(msg["transactions"], list)
            assert "telemetry" in msg

        # Logout revokes session server-side (blocks both cookie and previously issued bearer token)
        out = client.post("/api/auth/logout")
        assert out.status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert (
            client.get(
                "/api/transactions/live",
                headers={"Authorization": f"Bearer {bearer_token}"},
            ).status_code
            == 401
        )


def test_auth_rate_limiting_and_password_hashing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.auth import AuthStore, MAX_FAILED_ATTEMPTS, hash_password, verify_password

    hashed = hash_password("StrongPass!99", iterations=10_000)
    assert verify_password("StrongPass!99", hashed) is True
    assert verify_password("WrongPass!99", hashed) is False

    monkeypatch.setenv("AUTH_DEMO_USERNAME", "analyst")
    monkeypatch.setenv("AUTH_DEMO_PASSWORD", "Correct!2026")
    store = AuthStore(db_path=tmp_path / "rl.db")

    from fastapi import HTTPException

    for _ in range(MAX_FAILED_ATTEMPTS):
        with pytest.raises(HTTPException) as exc:
            store.authenticate("analyst", "nope", client_ip="10.0.0.1")
        assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc_rl:
        store.authenticate("analyst", "Correct!2026", client_ip="10.0.0.1")
    assert exc_rl.value.status_code == 429

    # Different client IP unaffected
    user = store.authenticate("analyst", "Correct!2026", client_ip="10.0.0.2")
    assert user["username"] == "analyst"


def test_spa_static_serving_and_api_404_guard(
    trained_weights_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KAFKA_ENABLED", "false")
    monkeypatch.setenv("NEO4J_ENABLED", "false")
    monkeypatch.setenv("SERVE_FRONTEND", "true")

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>MempoolSentinel SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app = create_app(
        weights_dir=trained_weights_dir,
        auto_start_stream=False,
        auth_db_path=tmp_path / "spa_auth.db",
        frontend_dist_dir=dist_dir,
    )
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "MempoolSentinel SPA" in root.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text

        # Unknown client route falls back to index.html
        spa_route = client.get("/dashboard/alerts")
        assert spa_route.status_code == 200
        assert "MempoolSentinel SPA" in spa_route.text

        # Unknown /api route stays JSON 404 (never masked by index.html)
        missing_api = client.get("/api/does-not-exist")
        assert missing_api.status_code == 404
        assert "MempoolSentinel SPA" not in missing_api.text

        # Traversal attempt never escapes dist directory
        traversal = client.get("/%2e%2e/backend/auth.py")
        assert "pbkdf2_sha256" not in traversal.text
