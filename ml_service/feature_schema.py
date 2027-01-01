"""Elliptic Bitcoin dataset schema compatibility and synthetic dataset generator.

The Elliptic Bitcoin dataset contains 166 numerical node features across 49 time
steps: 94 local transaction features and 72 aggregated 1-hop neighborhood features,
plus labels (1=illicit, 2=licit, unknown). This module provides both:
  1. `load_elliptic_csv_dataset(elliptic_dir)` for real Kaggle Elliptic CSVs.
  2. `generate_synthetic_elliptic_dataset()` preserving the exact schema
     (txId, time_step, 166 columns, edgelist, class labels) and projecting onto
     the 16 live mempool features so offline training works seamlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from graph_service.features import FEATURE_NAMES

ELLIPTIC_LOCAL_FEATURES = 94
ELLIPTIC_AGG_FEATURES = 72
ELLIPTIC_TOTAL_FEATURES = ELLIPTIC_LOCAL_FEATURES + ELLIPTIC_AGG_FEATURES  # 166

TEMPORAL_FEATURES: list[str] = [
    "inter_arrival_sec",
    "burst_intensity",
    "value_velocity_btc_min",
    "transaction_depth",
]
TEMPORAL_FEATURE_INDICES: list[int] = [FEATURE_NAMES.index(name) for name in TEMPORAL_FEATURES]
SEQ_LEN = 8


@dataclass
class EllipticDatasetBundle:
    """Dataset container aligned with both Elliptic 166-col schema and live 16-col view."""

    tx_ids: np.ndarray
    time_steps: np.ndarray
    elliptic_features: np.ndarray  # [N, 166]
    live_features: np.ndarray  # [N, 16]
    temporal_sequences: np.ndarray  # [N, SEQ_LEN, 4]
    edge_index: np.ndarray  # [2, E]
    labels: np.ndarray  # 1=illicit, 0=licit, -1=unknown
    anomaly_type: np.ndarray  # diagnostic tag for synthetic evaluation


def _build_temporal_sequences(live_features: np.ndarray, time_steps: np.ndarray) -> np.ndarray:
    """Assemble rolling causal temporal sequences ordered by time_step."""
    n = live_features.shape[0]
    order = np.argsort(time_steps, kind="stable")
    seq_ordered = np.zeros((n, SEQ_LEN, len(TEMPORAL_FEATURES)), dtype=np.float32)
    temp_mat = live_features[order][:, TEMPORAL_FEATURE_INDICES].astype(np.float32)

    for i in range(n):
        start = max(0, i - SEQ_LEN + 1)
        window = temp_mat[start : i + 1]
        if window.shape[0] < SEQ_LEN:
            pad = np.repeat(window[:1], SEQ_LEN - window.shape[0], axis=0)
            window = np.concatenate([pad, window], axis=0)
        seq_ordered[i] = window

    sequences = np.zeros_like(seq_ordered)
    sequences[order] = seq_ordered
    return sequences


def generate_synthetic_elliptic_dataset(
    n_nodes: int = 2400,
    n_time_steps: int = 49,
    illicit_ratio: float = 0.08,
    seed: int = 42,
) -> EllipticDatasetBundle:
    """Generate a realistic synthetic dataset conforming to the Elliptic Bitcoin schema."""
    rng = np.random.default_rng(seed)
    tx_ids = np.arange(100_000, 100_000 + n_nodes, dtype=np.int64)
    time_steps = np.repeat(np.arange(1, n_time_steps + 1), int(np.ceil(n_nodes / n_time_steps)))[:n_nodes]
    rng.shuffle(time_steps)
    time_steps.sort()

    # Normal baseline distributions aligned with real Bitcoin mempool traffic
    live = np.zeros((n_nodes, len(FEATURE_NAMES)), dtype=np.float32)
    live[:, 0] = np.clip(rng.lognormal(mean=-2.2, sigma=1.25, size=n_nodes), 0.001, 5.0)  # total_value_btc
    live[:, 5] = np.clip(rng.normal(210.0, 80.0, size=n_nodes), 110.0, 720.0)  # vsize_vb
    live[:, 2] = np.clip(rng.lognormal(mean=2.9, sigma=0.68, size=n_nodes), 2.0, 180.0)  # fee_rate_sat_vb
    live[:, 1] = live[:, 2] * live[:, 5]  # fee_sats
    live[:, 3] = np.clip(rng.poisson(1.2, size=n_nodes) + 1, 1, 6)  # vin_count
    live[:, 4] = np.clip(rng.poisson(1.4, size=n_nodes) + 1, 1, 6)  # vout_count
    # Multi-output uniformity is 0.0 for normal 1-2 output transactions
    live[:, 6] = np.where(live[:, 4] >= 3, np.clip(rng.uniform(0.20, 0.62, size=n_nodes), 0.0, 0.70), 0.0)
    total_sats = np.maximum(live[:, 0] * 1e8, 5_000.0)
    live[:, 7] = np.clip(live[:, 1] / total_sats, 1e-5, 0.06)  # fee_to_value_ratio
    live[:, 8] = np.clip(rng.normal(3.6, 1.8, size=n_nodes), 1.0, 9.0)  # address_degree
    live[:, 9] = np.clip(rng.normal(0.24, 0.13, size=n_nodes), 0.06, 0.58)  # neighborhood_density
    live[:, 10] = np.clip(rng.poisson(0.5, size=n_nodes), 0, 3)  # transaction_depth
    live[:, 11] = (live[:, 4] + 0.5) / (live[:, 3] + 0.5)  # fan_out_in_ratio
    live[:, 12] = np.clip(rng.beta(9.0, 1.4, size=n_nodes), 0.55, 1.0)  # unique_neighbor_ratio
    live[:, 13] = np.clip(rng.exponential(4.2, size=n_nodes) + 0.6, 0.6, 60.0)  # inter_arrival_sec
    live[:, 14] = np.clip(rng.gamma(2.0, 0.6, size=n_nodes), 0.3, 3.6)  # burst_intensity
    live[:, 15] = np.clip(rng.lognormal(mean=0.7, sigma=0.95, size=n_nodes), 0.1, 22.0)  # value_velocity

    # Realistic benign edge traffic (exchange batches + urgent consolidations + wallet reuse)
    benign_batch_idx = rng.choice(n_nodes, size=int(n_nodes * 0.065), replace=False)
    live[benign_batch_idx, 4] = rng.integers(5, 11, size=len(benign_batch_idx))
    live[benign_batch_idx, 5] = rng.normal(580.0, 130.0, size=len(benign_batch_idx))
    live[benign_batch_idx, 6] = rng.uniform(0.35, 0.72, size=len(benign_batch_idx))
    live[benign_batch_idx, 8] = rng.uniform(4.5, 9.2, size=len(benign_batch_idx))
    live[benign_batch_idx, 9] = rng.uniform(0.28, 0.62, size=len(benign_batch_idx))
    live[benign_batch_idx, 2] = rng.uniform(45.0, 260.0, size=len(benign_batch_idx))
    live[benign_batch_idx, 1] = live[benign_batch_idx, 2] * live[benign_batch_idx, 5]

    benign_burst_idx = rng.choice(n_nodes, size=int(n_nodes * 0.045), replace=False)
    live[benign_burst_idx, 13] = rng.uniform(0.28, 0.75, size=len(benign_burst_idx))
    live[benign_burst_idx, 14] = rng.uniform(2.5, 4.8, size=len(benign_burst_idx))

    # Benign high-fee urgency spikes (e.g., mempool congestion RBF bumps)
    benign_fee_idx = rng.choice(n_nodes, size=int(n_nodes * 0.04), replace=False)
    live[benign_fee_idx, 2] = rng.uniform(120.0, 320.0, size=len(benign_fee_idx))
    live[benign_fee_idx, 1] = live[benign_fee_idx, 2] * live[benign_fee_idx, 5]

    # Benign repeated-address cases to suppress false positives
    benign_reuse_idx = rng.choice(n_nodes, size=int(n_nodes * 0.04), replace=False)
    live[benign_reuse_idx, 8] = rng.uniform(5.2, 8.8, size=len(benign_reuse_idx))
    live[benign_reuse_idx, 13] = rng.uniform(8.0, 60.0, size=len(benign_reuse_idx))
    live[benign_reuse_idx, 2] = rng.uniform(8.0, 85.0, size=len(benign_reuse_idx))
    live[benign_reuse_idx, 1] = live[benign_reuse_idx, 2] * live[benign_reuse_idx, 5]

    labels = np.zeros(n_nodes, dtype=np.int64)
    anomaly_type = np.full(n_nodes, "normal", dtype=object)

    n_illicit = max(40, int(n_nodes * illicit_ratio))
    illicit_idx = rng.choice(n_nodes, size=n_illicit, replace=False)
    labels[illicit_idx] = 1

    # Split illicit patterns across 4 forensic categories matching XAI reason codes
    chunks = np.array_split(illicit_idx, 4)
    # 0: Graph anomaly (mixing/multi-hop/high degree)
    for i in chunks[0]:
        live[i, 3] = rng.integers(5, 12)
        live[i, 4] = rng.integers(6, 14)
        live[i, 5] = rng.uniform(680, 1550)
        live[i, 6] = rng.uniform(0.88, 1.0)
        live[i, 8] = rng.uniform(9.5, 22.0)
        live[i, 9] = rng.uniform(0.58, 0.96)
        live[i, 10] = rng.integers(2, 7)
        live[i, 11] = (live[i, 4] + 0.5) / (live[i, 3] + 0.5)
        anomaly_type[i] = "graph"

    # 1: Feature anomaly (extreme value / fee rate / ratio outliers)
    for i in chunks[1]:
        live[i, 0] = rng.uniform(2.8, 18.0)
        live[i, 2] = rng.uniform(195.0, 560.0)
        live[i, 5] = rng.uniform(220.0, 720.0)
        live[i, 1] = live[i, 2] * live[i, 5]
        live[i, 7] = rng.uniform(0.015, 0.14)
        anomaly_type[i] = "feature"

    # 2: Temporal anomaly (rapid burst velocity / peel chains)
    for i in chunks[2]:
        live[i, 10] = rng.integers(3, 10)
        live[i, 13] = rng.uniform(0.04, 0.28)
        live[i, 14] = rng.uniform(5.2, 16.5)
        live[i, 15] = rng.uniform(28.0, 95.0)
        live[i, 2] = rng.uniform(45.0, 165.0)
        live[i, 1] = live[i, 2] * live[i, 5]
        anomaly_type[i] = "temporal"

    # 3: Combined signal (multi-view agreement)
    for i in chunks[3]:
        live[i, 0] = rng.uniform(1.8, 14.0)
        live[i, 3] = rng.integers(4, 10)
        live[i, 4] = rng.integers(5, 12)
        live[i, 5] = rng.uniform(520.0, 1250.0)
        live[i, 2] = rng.uniform(140.0, 440.0)
        live[i, 1] = live[i, 2] * live[i, 5]
        live[i, 6] = rng.uniform(0.84, 0.99)
        live[i, 7] = rng.uniform(0.008, 0.09)
        live[i, 8] = rng.uniform(8.5, 20.0)
        live[i, 9] = rng.uniform(0.55, 0.95)
        live[i, 10] = rng.integers(3, 9)
        live[i, 11] = (live[i, 4] + 0.5) / (live[i, 3] + 0.5)
        live[i, 13] = rng.uniform(0.05, 0.30)
        live[i, 14] = rng.uniform(4.8, 15.0)
        live[i, 15] = rng.uniform(24.0, 88.0)
        anomaly_type[i] = "combined"

    # Build sparse directed edge list respecting temporal causality
    src_list: list[int] = []
    dst_list: list[int] = []
    # Background local edges within same/previous time step
    by_step: dict[int, np.ndarray] = {int(ts): np.where(time_steps == ts)[0] for ts in np.unique(time_steps)}
    for ts, members in by_step.items():
        if len(members) >= 2:
            for m in members:
                k = int(rng.integers(1, 3))
                targets = rng.choice(members, size=min(k, len(members)), replace=False)
                for tgt in targets:
                    if m != tgt:
                        src_list.append(int(m))
                        dst_list.append(int(tgt))
        # Cross-step edges (chains)
        if ts > 1 and (ts - 1) in by_step:
            prev_members = by_step[ts - 1]
            for m in members[: max(1, len(members) // 4)]:
                src_list.append(int(rng.choice(prev_members)))
                dst_list.append(int(m))

    # Add denser illicit clusters (mixing & peel chains) so GraphSAGE genuinely learns topology!
    illicit_graph_nodes = np.concatenate([chunks[0], chunks[3]])
    rng.shuffle(illicit_graph_nodes)
    for i in range(0, len(illicit_graph_nodes) - 3, 4):
        group = illicit_graph_nodes[i : i + 4]
        for a in group:
            for b in group:
                if a != b:
                    src_list.append(int(a))
                    dst_list.append(int(b))

    edge_index = np.array([src_list, dst_list], dtype=np.int64)

    # Project into full 166-column Elliptic schema: 94 local + 72 neighbor-aggregated columns
    elliptic_local = np.zeros((n_nodes, ELLIPTIC_LOCAL_FEATURES), dtype=np.float32)
    elliptic_local[:, : len(FEATURE_NAMES)] = live
    # Remaining local slots encode smooth nonlinear combinations + noise
    proj = rng.normal(0.0, 0.35, size=(len(FEATURE_NAMES), ELLIPTIC_LOCAL_FEATURES - len(FEATURE_NAMES))).astype(np.float32)
    elliptic_local[:, len(FEATURE_NAMES) :] = np.tanh(live @ proj) + rng.normal(0.0, 0.12, size=(n_nodes, ELLIPTIC_LOCAL_FEATURES - len(FEATURE_NAMES))).astype(np.float32)

    elliptic_agg = np.zeros((n_nodes, ELLIPTIC_AGG_FEATURES), dtype=np.float32)
    in_neighbors: list[list[int]] = [[] for _ in range(n_nodes)]
    for s, d in zip(src_list, dst_list):
        in_neighbors[d].append(s)
    for node_idx, nbrs in enumerate(in_neighbors):
        if nbrs:
            nbr_mean = elliptic_local[nbrs, :36].mean(axis=0)
            nbr_std = elliptic_local[nbrs, :36].std(axis=0)
            elliptic_agg[node_idx, :36] = nbr_mean
            elliptic_agg[node_idx, 36:] = nbr_std

    elliptic_features = np.concatenate([elliptic_local, elliptic_agg], axis=1)
    temporal_sequences = _build_temporal_sequences(live, time_steps)

    return EllipticDatasetBundle(
        tx_ids=tx_ids,
        time_steps=time_steps,
        elliptic_features=elliptic_features,
        live_features=live,
        temporal_sequences=temporal_sequences,
        edge_index=edge_index,
        labels=labels,
        anomaly_type=anomaly_type,
    )


def load_elliptic_csv_dataset(elliptic_dir: str | Path) -> EllipticDatasetBundle:
    """Load real Kaggle Elliptic Bitcoin Dataset CSVs and align them to the shared schema.

    Expected files inside `elliptic_dir`:
      - elliptic_txs_features.csv (headerless: col 0 = txId, col 1 = time_step, cols 2..167 = 166 features)
      - elliptic_txs_classes.csv (txId, class in {'1', '2', 'unknown'})
      - elliptic_txs_edgelist.csv (txId1, txId2)
    """
    base = Path(elliptic_dir)
    feats_df = pd.read_csv(base / "elliptic_txs_features.csv", header=None)
    classes_df = pd.read_csv(base / "elliptic_txs_classes.csv")
    edges_df = pd.read_csv(base / "elliptic_txs_edgelist.csv")

    tx_ids = feats_df.iloc[:, 0].to_numpy(dtype=np.int64)
    time_steps = feats_df.iloc[:, 1].to_numpy(dtype=np.int64)
    elliptic_features = feats_df.iloc[:, 2 : 2 + ELLIPTIC_TOTAL_FEATURES].to_numpy(dtype=np.float32)

    id_to_idx = {int(tid): i for i, tid in enumerate(tx_ids)}
    label_map = dict(zip(classes_df["txId"].astype(int), classes_df["class"].astype(str)))
    labels = np.array(
        [1 if label_map.get(int(t)) == "1" else 0 if label_map.get(int(t)) == "2" else -1 for t in tx_ids],
        dtype=np.int64,
    )

    src: list[int] = []
    dst: list[int] = []
    for s_id, d_id in zip(edges_df.iloc[:, 0].astype(int), edges_df.iloc[:, 1].astype(int)):
        si = id_to_idx.get(s_id)
        di = id_to_idx.get(d_id)
        if si is not None and di is not None:
            src.append(si)
            dst.append(di)
    edge_index = np.array([src, dst], dtype=np.int64)

    # Deterministic 16-column projection preserving local + neighbor variance cues
    live_features = np.zeros((len(tx_ids), len(FEATURE_NAMES)), dtype=np.float32)
    # Local proxies (standardized in Elliptic)
    live_features[:, :8] = elliptic_features[:, :8]
    # Neighborhood proxies from aggregated block (cols 94..99)
    live_features[:, 8:13] = elliptic_features[:, ELLIPTIC_LOCAL_FEATURES : ELLIPTIC_LOCAL_FEATURES + 5]
    # Temporal proxies from time_step deltas + local dynamic cols
    live_features[:, 13:16] = elliptic_features[:, 8:11]
    temporal_sequences = _build_temporal_sequences(live_features, time_steps)

    return EllipticDatasetBundle(
        tx_ids=tx_ids,
        time_steps=time_steps,
        elliptic_features=elliptic_features,
        live_features=live_features,
        temporal_sequences=temporal_sequences,
        edge_index=edge_index,
        labels=labels,
        anomaly_type=np.full(len(tx_ids), "elliptic", dtype=object),
    )


def elliptic_schema_summary() -> dict[str, Any]:
    return {
        "total_features": ELLIPTIC_TOTAL_FEATURES,
        "local_features": ELLIPTIC_LOCAL_FEATURES,
        "aggregated_features": ELLIPTIC_AGG_FEATURES,
        "live_projection_features": FEATURE_NAMES,
        "temporal_sequence_features": TEMPORAL_FEATURES,
        "sequence_length": SEQ_LEN,
    }
