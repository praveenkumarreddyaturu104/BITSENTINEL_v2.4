# MempoolSentinel `v4.2`

![Version](https://img.shields.io/badge/version-v4.2.0-06B6D4)
![Telemetry](https://img.shields.io/badge/Bitcoin-Read--Only%20Telemetry-0F172A)
![Backend](https://img.shields.io/badge/Backend-FastAPI%20%7C%20WebSocket-06B6D4)
![Frontend](https://img.shields.io/badge/Frontend-React%2019%20%7C%20Cytoscape.js-06B6D4)
![ML](https://img.shields.io/badge/ML-GraphSAGE%20%7C%20IForest%20%7C%20LSTM%20%7C%20SHAP-F59E0B)
![Deploy](https://img.shields.io/badge/Deploy-Docker%20%7C%20Render-06B6D4)

**Version 4.2 (`v4.2.0`) — AI-Based Bitcoin Mempool Surveillance & Explainable Forensic Engine**

MempoolSentinel is a personal portfolio project delivering real-time, **external, read-only** pre-confirmation surveillance of the Bitcoin mempool. Rather than waiting for transactions to confirm in a block, it observes unconfirmed traffic as it enters the mempool, constructs an evolving transaction-address graph, scores anomalies using a three-view AI ensemble (**GraphSAGE + Isolation Forest + LSTM**), and translates every alert into investigator-facing **SHAP + rule-based reason codes** inside an authenticated dark-mode forensic command center.

> **Read-Only Telemetry & Advisory Notice:** MempoolSentinel never modifies Bitcoin consensus, mining, or transaction validation, and never broadcasts transactions (`POST /api/bitcoin/broadcast` is explicitly blocked with `403 Forbidden`). Risk scores are advisory intelligence designed to prioritize human investigator review — not definitive proof of malicious intent or identity attribution.

---

## Architecture

```mermaid
flowchart LR
    MP["Mempool.space WS/API\nor Deterministic Replay JSON"] --> ING["/ingestion\nAsync Listener & Replay Producer"]
    ING --> KF["Apache Kafka\n(KRaft Broker: raw.mempool.tx\nor in-memory fallback)"]
    KF --> GS["/graph_service\nFeature Parser & Consumer"]
    GS --> NEO["Neo4j 5\n(Tx / Address Multi-Hop Graph\nor embedded NetworkX)"]
    GS --> ML["/ml_service\nGraphSAGE + Isolation Forest + LSTM\nEnsemble Fusion & SHAP XAI"]
    ML --> BE["/backend\nFastAPI REST, WebSocket & Auth"]
    NEO --> BE
    BE --> FE["/frontend\nReact + Vite + Tailwind + Cytoscape.js"]
```

### Module Structure

```text
BITSENTINEL_v2.4/
├── ingestion/
│   ├── listener.py               # Mempool.space WS/API listener + Deterministic Replay Mode
│   ├── kafka_producer.py         # AIOKafkaProducer with in-process fallback queue
│   ├── replay_data_generator.py  # Generates curated offline mempool JSON scenarios
│   └── data/replay_mempool.json  # Deterministic 120-tx replay dataset
├── graph_service/
│   ├── features.py               # 16 transaction, graph & temporal engineered features
│   ├── neo4j_store.py            # Neo4j 5 Cypher store + embedded NetworkX adapter
│   └── consumer.py               # Kafka consumer wiring parse → score → graph → broadcast
├── ml_service/
│   ├── feature_schema.py         # Elliptic Bitcoin 166-feature schema & synthetic generator
│   ├── models.py                 # PyG GraphSAGE (SAGEConv) + PyTorch LSTM definitions
│   ├── train_models.py           # Temporal-split training script (--elliptic-dir supported)
│   ├── xai.py                    # SHAP decision_function explainer + reason-code mapping
│   ├── engine.py                 # Ensemble fusion (0–100 score + consensus boost)
│   └── weights/                  # feature_stats.json, metrics.json (.pt/.joblib/.npy built locally/Docker)
├── backend/
│   ├── auth.py                   # SQLite user store, PBKDF2-SHA256 hashing, signed session tokens & rate limits
│   ├── main.py                   # FastAPI REST/WS server, auth guards, read-only headers & optional SPA serving
│   ├── schemas.py                # Pydantic request/response contracts (v2.4.0)
│   ├── Dockerfile                # Backend container image (CPU-only PyTorch)
│   └── tests/                    # Automated pytest suite (8 tests)
├── frontend/
│   ├── public/assets/            # Branded BitSentinel logo, favicon & cyber-forensic backgrounds
│   │   ├── logo.png
│   │   ├── favicon.png
│   │   ├── bg-login.jpg
│   │   ├── bg-dashboard.jpg
│   │   └── bg-hex.jpg
│   ├── src/
│   │   ├── App.tsx               # SidebarProvider, hash routing, session bootstrap, WS & v4.2.0 footer
│   │   ├── api/client.ts         # Cookie-authenticated REST/WS helpers & 401 redirect handler
│   │   ├── config/navigationConfig.ts # 8-route investigator sidebar taxonomy
│   │   ├── context/SidebarContext.tsx # Collapse persistence (Ctrl/Cmd+B), mobile drawer & ingestion source
│   │   ├── types/
│   │   │   ├── mempool.ts        # TypeScript contracts for auth, telemetry, graph & XAI payloads
│   │   │   └── navigation.ts     # Sidebar route, telemetry & investigator profile types
│   │   └── components/
│   │       ├── layout/           # Collapsible forensic Sidebar, Header, NavGroup, Footer & RouteViews
│   │       ├── LoginPage.tsx         # Branded sign-in screen with flowing wave bg & public /api/health strip
│   │       ├── TopTelemetryBar.tsx   # Branded logo, TPS, unconfirmed count, latency (<1s), mode toggle & Logout
│   │       ├── LiveTransactionFeed.tsx # Real-time alert table with risk bars & XAI tags
│   │       ├── GraphExplorer.tsx     # Cytoscape.js multi-hop graph (Dagre / CoSE layouts)
│   │       └── XaiDrawer.tsx         # Rationale, model breakdown, SHAP bars, sparkline, analyst actions
│   ├── Dockerfile
│   └── nginx.conf
├── Dockerfile                    # Single-container multi-stage build (Render & unified Docker)
├── .dockerignore
├── render.yaml                   # Render Blueprint (Free-tier Docker web service)
├── docker-compose.yml            # Kafka (KRaft), Neo4j 5, Backend, Frontend
├── .env.example                  # Environment variable template (streaming, DB, auth)
├── requirements.docker.txt       # Container Python dependencies
├── requirements.txt              # Pinned local development dependencies
└── start.sh                      # One-command launcher (Docker or local offline mode)
```

---

## Multi-View AI & Explainability Pipeline

### Feature Engineering (16 Live Features, 3 Views)
| View | Engineered Features |
| --- | --- |
| **Transaction** | `total_value_btc`, `fee_sats`, `fee_rate_sat_vb`, `vin_count`, `vout_count`, `vsize_vb`, `output_entropy`, `fee_to_value_ratio` |
| **Graph** | `address_degree`, `neighborhood_density`, `transaction_depth`, `fan_out_in_ratio`, `unique_neighbor_ratio` |
| **Temporal** | `inter_arrival_sec`, `burst_intensity`, `value_velocity_btc_min` |

### Ensemble Models & Weights
- **GraphSAGE (`PyTorch Geometric` `SAGEConv`, weight `0.42`)**: 2-layer inductive neighborhood aggregator detecting mixing clusters, unusual fan-in/fan-out shapes, and multi-hop structural deviations.
- **Isolation Forest (`scikit-learn`, weight `0.30`)**: Unsupervised isolation model flagging rare combinations of value, fee rate, virtual size, and connectivity.
- **LSTM (`PyTorch`, weight `0.28`)**: Sequence model operating over causal 8-step windows of `inter_arrival_sec`, `burst_intensity`, `value_velocity_btc_min`, and `transaction_depth` (fee rate intentionally excluded so isolated fee spikes do not poison neighboring calm transactions).
- **Fusion & Consensus Boost**: Produces a calibrated `0–100` composite risk score (`LOW < 50`, `MEDIUM 50–71`, `HIGH ≥ 72`) using temperature-scaled neural logits (`T = 0.8`), multi-output uniformity (`vout ≥ 3`), reuse-capped address degrees, and a conservative consensus bonus when multiple independent views exceed `62`.

### XAI Reason Codes (`SHAP` + Rule-Based Mapping)
SHAP attributes the Isolation Forest `decision_function` against a compact baseline background (`8` samples, `max_evals=96` to keep per-transaction scoring under `1s`) and maps evidence to investigator-facing reason codes:
- **`Graph anomaly`**: Unusual multi-hop relationship pattern
- **`Feature anomaly`**: Transaction profile differs sharply from normal traffic
- **`Temporal anomaly`**: Abnormal transaction burst or frequency
- **`Combined signal`**: Structural, feature, and temporal anomalies agreeing

### Elliptic Dataset Compatibility & Baseline Metrics
`ml_service/train_models.py` follows the **Elliptic Bitcoin Dataset** schema (166 node features across 49 time steps: 94 local + 72 neighbor-aggregated) with a strict temporal split (`cutoff_time_step = 35`, `1,715` train nodes, `685` test nodes, `4,412` edges).

> Metrics below from `ml_service/weights/metrics.json` are evaluated on the **synthetic Elliptic-schema dataset** (not real-world Bitcoin mainnet performance). Train on Kaggle Elliptic CSVs directly with:
> `python ml_service/train_models.py --elliptic-dir /path/to/elliptic_bitcoin_dataset`

| Model | Precision | Recall | F1 | ROC-AUC | FPR |
| --- | :---: | :---: | :---: | :---: | :---: |
| GraphSAGE | `0.9836` | `1.0000` | `0.9917` | `1.0000` | `0.0016` |
| Isolation Forest | `0.9400` | `0.7833` | `0.8545` | `0.9963` | `0.0048` |
| LSTM | `1.0000` | `0.6500` | `0.7879` | `0.8258` | `0.0000` |
| Ensemble | `0.9836` | `1.0000` | `0.9917` | `1.0000` | `0.0016` |

---

## Authentication & Security

On first startup, `backend/auth.py` initializes a local SQLite user store (`backend/data/auth.db`, gitignored) using Python standard-library primitives only:
- **Password hashing:** Salted `PBKDF2-SHA256` (`310,000` iterations) with constant-time `hmac.compare_digest` verification and dummy-hash timing equalization on unknown usernames.
- **Sessions:** HMAC-SHA256 signed tokens sent via `HttpOnly; SameSite=lax` cookie (`ms_session`) and optional `Authorization: Bearer <token>` header; `POST /api/auth/logout` revokes the token `jti` server-side and immediately disconnects matching WebSocket streams.
- **Rate limiting:** `8` consecutive failed login attempts per `(client_ip, username)` within 5 minutes return `429 Too Many Requests` with `Retry-After`.
- **Environment variables** (see [`.env.example`](.env.example)):
  - `AUTH_DEMO_USERNAME` (default `analyst`)
  - `AUTH_DEMO_PASSWORD` (default `Sentinel!2026` locally — **always override** via `.env` or Render env vars before exposing publicly)
  - `AUTH_DEMO_DISPLAY_NAME` (default `Lead Analyst`)
  - `AUTH_SHOW_DEMO_HINT` (default `true`; exposes username hint only, never password)
  - `AUTH_SECRET_KEY` (auto-generated and persisted in `auth.db` if omitted; generated automatically by Render)
  - `AUTH_SECURE_COOKIE` (`false` for local HTTP, `true` behind HTTPS / Render)
  - `AUTH_SESSION_TTL_SECONDS` (`28800` / 8h) & `AUTH_REMEMBER_TTL_SECONDS` (`604800` / 7d)

---

## REST & WebSocket API Reference

| Method & Path | Auth | Purpose |
| --- | :---: | --- |
| `GET /api/health` | Public | Service status, version (`4.2.0`), transport (`kafka` / `memory`), graph store (`neo4j` / `embedded_networkx`), read-only flag |
| `GET /api/auth/session` | Public | Non-`401` session probe used on app bootstrap |
| `POST /api/auth/login` | Public | Verify credentials, set `HttpOnly` `ms_session` cookie & return bearer token |
| `POST /api/auth/logout` | Public | Revoke active session `jti` server-side and close matching WebSocket streams |
| `GET /api/auth/me` | Required | Return current authenticated user and token expiration |
| `GET /api/telemetry` | Required | Live TPS, active unconfirmed count, avg/p95 latency, drift summary, evaluation metrics |
| `GET /api/transactions/live` | Required | Filtered list of scored transactions (`limit`, `search`, `severity`, `status`) |
| `WS /api/transactions/live` | Required | Real-time push stream (`snapshot`, `transaction`, `alert_update`, `heartbeat`); closes `1008` if unauthorized |
| `GET /api/alerts` | Required | Prioritized medium/high alerts with analyst audit log |
| `POST /api/alerts/{txid}/action` | Required | Record decision (`flag_suspicious`, `dismiss_false_positive`, `reopen`) attributed to the signed-in analyst |
| `GET /api/alerts/{txid}/evidence` | Required | Download structured forensic Evidence JSON bundle |
| `GET /api/graph/{txid}?hops=2` | Required | Multi-hop Transaction/Address subgraph in Cytoscape.js element format |
| `POST /api/replay/trigger` | Required | Inject a Deterministic Replay Burst into the scoring pipeline |
| `POST /api/mode` | Required | Switch telemetry mode between `live` (Mempool.space WS/API) and `replay` |
| `POST /api/bitcoin/broadcast` | Required | Explicitly blocked (`403 Forbidden`) to verify read-only telemetry enforcement |

---

## Quick Start

```bash
git clone https://github.com/praveenkumarreddyaturu104/BITSENTINEL_v2.4.git
cd BITSENTINEL_v2.4
```

### Option 1: Docker Compose (Full Kafka + Neo4j Stack)

```bash
docker compose up --build -d
```

- **Forensic Dashboard:** `http://localhost:5173`
- **FastAPI Docs:** `http://localhost:8000/docs`
- **Neo4j Browser:** `http://localhost:7474` (`neo4j` / `mempoolsentinel`)

### Option 2: Automated Launcher

```bash
./start.sh            # auto-selects Docker if installed, else local offline replay mode
./start.sh --local    # runs locally without Docker (in-memory bus + embedded NetworkX graph)
```

### Option 3: Manual Local Development

```bash
# 1. Backend environment & ML weights
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.docker.txt pytest pytest-asyncio
python -m ingestion.replay_data_generator
python ml_service/train_models.py

# 2. Run automated test suite (8 tests: pipeline, ML, XAI, auth, rate limit & SPA guards)
pytest backend/tests -v

# 3. Start FastAPI backend (also serves frontend/dist directly when built)
uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 4. In a second terminal, build/run the dashboard
cd frontend
npm install
npm run build
npm run dev
```

### Option 4: Deploy on Render (Blueprint / Single Docker Container)

`render.yaml` and the root multi-stage `Dockerfile` package the compiled React dashboard and FastAPI REST/WebSocket backend into **one same-origin container** (CPU-only PyTorch, single-worker `uvicorn --proxy-headers`, in-memory event bus, embedded NetworkX graph, and `HttpOnly; Secure` session cookies).

1. Push `main` and tag `v4.2` to GitHub.
2. In Render, click **New + → Blueprint**, select this repository, and approve `render.yaml` (service `bitsentinel-mempool`, free tier).
3. Set `AUTH_DEMO_PASSWORD` when prompted (Render auto-generates `AUTH_SECRET_KEY`).
4. Health check monitors `GET /api/health` (`version: "4.2.0"`). Once live, sign in at `https://<your-service>.onrender.com` as `analyst`.

> **Note:** On Render's Free tier, `auth.db` lives on ephemeral storage and automatically re-seeds from `AUTH_DEMO_USERNAME` / `AUTH_DEMO_PASSWORD` on redeploy. Uncomment the `disk:` block in `render.yaml` on a paid plan to persist runtime user changes.

---

## Dashboard Highlights

- **Dark-Mode Cyber-Forensic Command Center**: Deep obsidian surface (`#090D16`), slate cards (`#111827`), `1px` borders (`#1F2937`), electric cyan normal flow (`#06B6D4`), amber medium alerts (`#F59E0B`), and pulsing crimson high-risk alerts (`#EF4444`).
- **Investigator Sign-In Page**: Split forensic auth screen displaying live public engine health (`REPLAY` / `LIVE`, model status, graph backend, scored tx count), password visibility toggle, 7-day persistent session toggle, inline error/expiry banners, and `v2.4.0` version badge.
- **Top Telemetry Bar**: Live TPS, Active Unconfirmed Tx count, Avg Latency (`<1s` badge), `Live Mempool` vs. `Deterministic Replay` toggle, search filter, `"Trigger Replay Burst"` button, and signed-in analyst pill with `Logout`.
- **Interactive Multi-Hop Graph Explorer**: Cytoscape.js graph with distinct Transaction & Address icons, dashed crimson anomalous edges, `Dagre` / `CoSE` layout switcher, `1H` / `2H` / `3H` hop selector, zoom/pan/fit controls, and node pivot inspector.
- **Explainable Investigator Drawer**: Composite `0–100` risk ring, plain-language rationale, GraphSAGE / Isolation Forest / LSTM score bars, diverging SHAP feature contribution chart, temporal burst sparkline, and `Flag Suspicious` / `Dismiss False Positive` / `Export Evidence JSON` actions.
- **Version Visibility**: `v4.2.0` is reported by `GET /api/health`, the browser title (`MempoolSentinel v4.2`), the Login Page header/footer, the Sidebar header, Audit Settings, and the dashboard footer.

---

## Version History

- **`v4.2.0`**: Final branded release — integrated BitSentinel coin logo & favicon, flowing mempool-wave Login Page background, circuit-trace dashboard backdrop, cropped hex-network accent cards, collapsible forensic navigation sidebar (`Ctrl/Cmd + B`, mobile slide-over drawer, 8 hash-synced routes, ingestion switcher, `RouteViews`), and updated `v4.2.0` metadata across API/UI.
- **`v2.4.0`**: Standalone **MempoolSentinel** release — FastAPI + PBKDF2/`HttpOnly` auth & Login Page, calibrated GraphSAGE + Isolation Forest + LSTM + SHAP pipeline (`T = 0.80`), React 19 + Cytoscape.js Cyber-Forensic dashboard, Kafka/Neo4j + offline local fallbacks, and single-container Render deployment (`Dockerfile`, `.dockerignore`, `render.yaml`).
- **`v2.3` (archived locally)**: Preserved on branch `backup/v2.3-pre-upgrade` and tag `v2.3-backup-pre-upgrade`.
