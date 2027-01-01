"""Offline training pipeline for GraphSAGE, Isolation Forest, and LSTM.

Compatible with the Elliptic Bitcoin Dataset schema:
  - Default mode: generates a realistic synthetic Elliptic-schema graph (166 cols,
    49 time steps, multi-hop illicit clusters, temporal bursts, fee outliers).
  - Real data mode: pass `--elliptic-dir /path/to/elliptic_bitcoin_dataset`.

Saves real model weights, scalers, SHAP background samples, baseline stats,
and temporal hold-out evaluation metrics to `ml_service/weights/`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
import torch.nn as nn
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.preprocessing import StandardScaler
from torch.utils.data import DataLoader, TensorDataset

# Allow invoking as `python ml_service/train_models.py` from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from graph_service.features import FEATURE_NAMES
from ml_service.feature_schema import (
    TEMPORAL_FEATURE_INDICES,
    elliptic_schema_summary,
    generate_synthetic_elliptic_dataset,
    load_elliptic_csv_dataset,
)
from ml_service.models import GraphSAGEAnomalyNet, TemporalLSTMNet

DEFAULT_WEIGHTS_DIR = Path(__file__).resolve().parent / "weights"


def _compute_metrics(y_true: np.ndarray, probs: np.ndarray, threshold: float = 0.5) -> dict[str, float]:
    preds = (probs >= threshold).astype(np.int64)
    tn, fp, fn, tp = confusion_matrix(y_true, preds, labels=[0, 1]).ravel()
    fpr = float(fp / max(1, fp + tn))
    try:
        auc = float(roc_auc_score(y_true, probs))
    except ValueError:
        auc = 0.5
    return {
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, preds, zero_division=0)), 4),
        "roc_auc": round(auc, 4),
        "false_positive_rate": round(fpr, 4),
        "tp": int(tp),
        "fp": int(fp),
        "tn": int(tn),
        "fn": int(fn),
    }


def train_all(
    weights_dir: str | Path = DEFAULT_WEIGHTS_DIR,
    elliptic_dir: str | Path | None = None,
    seed: int = 42,
    epochs_gnn: int = 55,
    epochs_lstm: int = 24,
) -> dict[str, Any]:
    """Train GraphSAGE, Isolation Forest, and LSTM using temporal split evaluation."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    out_dir = Path(weights_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if elliptic_dir:
        print(f"Loading Elliptic CSV dataset from {elliptic_dir}...")
        bundle = load_elliptic_csv_dataset(elliptic_dir)
        data_source = "elliptic_csv"
    else:
        print("Generating synthetic Elliptic-schema Bitcoin dataset (166 cols, 49 time steps)...")
        bundle = generate_synthetic_elliptic_dataset(seed=seed)
        data_source = "synthetic_elliptic_schema"

    known_mask = bundle.labels >= 0
    # Strict temporal split (Elliptic convention: first ~70% time steps train, remaining test)
    cutoff_step = int(np.percentile(bundle.time_steps[known_mask], 70))
    train_mask = known_mask & (bundle.time_steps <= cutoff_step)
    test_mask = known_mask & (bundle.time_steps > cutoff_step)

    X_live = bundle.live_features.astype(np.float32)
    y_all = bundle.labels.astype(np.float32)

    scaler = StandardScaler()
    X_scaled = np.zeros_like(X_live, dtype=np.float32)
    X_scaled[train_mask] = scaler.fit_transform(X_live[train_mask])
    X_scaled[~train_mask] = scaler.transform(X_live[~train_mask])
    X_scaled = np.clip(X_scaled, -8.0, 8.0)

    # ---- 1. Isolation Forest (trained mostly on licit baseline for unsupervised outlier detection) ----
    normal_train = X_scaled[train_mask & (bundle.labels == 0)]
    iso_forest = IsolationForest(
        n_estimators=100,
        contamination=0.06,
        max_samples="auto",
        random_state=seed,
    )
    iso_forest.fit(normal_train)

    iso_dec_normal = iso_forest.decision_function(normal_train)
    iso_dec_train = iso_forest.decision_function(X_scaled[train_mask])
    iso_dec_test = iso_forest.decision_function(X_scaled[test_mask])
    iso_low = float(np.percentile(iso_dec_train, 1))
    iso_high = float(np.percentile(iso_dec_normal, 90))

    def _iso_to_prob(dec: np.ndarray) -> np.ndarray:
        # Lower decision_function => more anomalous
        norm = (iso_high - dec) / max(1e-6, iso_high - iso_low)
        return np.clip(norm, 0.0, 1.0)

    iso_test_probs = _iso_to_prob(iso_dec_test)
    iso_metrics = _compute_metrics(bundle.labels[test_mask], iso_test_probs, threshold=0.55)

    # ---- 2. GraphSAGE (PyTorch Geometric 2-layer SAGEConv, calibrated regularization) ----
    gnn = GraphSAGEAnomalyNet(in_channels=len(FEATURE_NAMES), hidden_channels=48, dropout=0.35)
    pos_count = max(1.0, float((y_all[train_mask] == 1).sum()))
    neg_count = max(1.0, float((y_all[train_mask] == 0).sum()))
    # Conservative pos_weight prevents alert fatigue on routine mempool traffic
    pos_weight = torch.tensor([min(1.5, max(1.0, (neg_count / pos_count) * 0.14))], dtype=torch.float32)
    criterion_gnn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    opt_gnn = torch.optim.Adam(gnn.parameters(), lr=0.01, weight_decay=2.5e-3)

    x_tensor = torch.tensor(X_scaled, dtype=torch.float32)
    edge_tensor = torch.tensor(bundle.edge_index, dtype=torch.long)
    # Mild label smoothing keeps output probabilities smooth & well-calibrated
    y_smooth = np.where(y_all == 1.0, 0.90, 0.03).astype(np.float32)
    y_tensor = torch.tensor(y_smooth, dtype=torch.float32)
    tr_idx = torch.tensor(np.where(train_mask)[0], dtype=torch.long)
    te_idx = torch.tensor(np.where(test_mask)[0], dtype=torch.long)

    gnn.train()
    for _epoch in range(epochs_gnn):
        opt_gnn.zero_grad()
        logits = gnn(x_tensor, edge_tensor)
        loss = criterion_gnn(logits[tr_idx], y_tensor[tr_idx])
        loss.backward()
        opt_gnn.step()

    gnn.eval()
    temperature = 0.8
    with torch.no_grad():
        gnn_test_probs = torch.sigmoid(gnn(x_tensor, edge_tensor)[te_idx] / temperature).numpy()
    gnn_metrics = _compute_metrics(bundle.labels[test_mask], gnn_test_probs, threshold=0.60)

    # ---- 3. Temporal LSTM (PyTorch sequence model) ----
    temp_scaler = StandardScaler()
    seq_raw = bundle.temporal_sequences.astype(np.float32)
    n_seq, seq_len, n_tf = seq_raw.shape
    temp_scaler.fit(seq_raw[train_mask].reshape(-1, n_tf))
    seq_scaled = np.clip(
        temp_scaler.transform(seq_raw.reshape(-1, n_tf)).reshape(n_seq, seq_len, n_tf),
        -8.0,
        8.0,
    ).astype(np.float32)

    lstm = TemporalLSTMNet(input_dim=n_tf, hidden_dim=32, num_layers=1)
    criterion_lstm = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    opt_lstm = torch.optim.Adam(lstm.parameters(), lr=0.007, weight_decay=1e-3)

    train_ds = TensorDataset(
        torch.tensor(seq_scaled[train_mask], dtype=torch.float32),
        torch.tensor(y_smooth[train_mask], dtype=torch.float32),
    )
    train_loader = DataLoader(train_ds, batch_size=64, shuffle=True)

    lstm.train()
    for _epoch in range(epochs_lstm):
        for bx, by in train_loader:
            opt_lstm.zero_grad()
            logits = lstm(bx)
            loss = criterion_lstm(logits, by)
            loss.backward()
            opt_lstm.step()

    lstm.eval()
    with torch.no_grad():
        lstm_test_probs = torch.sigmoid(lstm(torch.tensor(seq_scaled[test_mask], dtype=torch.float32)) / temperature).numpy()
    lstm_metrics = _compute_metrics(bundle.labels[test_mask], lstm_test_probs, threshold=0.55)

    # ---- 4. Ensemble Fusion Evaluation ----
    fused_probs = np.clip(0.42 * gnn_test_probs + 0.30 * iso_test_probs + 0.28 * lstm_test_probs, 0.0, 1.0)
    ensemble_metrics = _compute_metrics(bundle.labels[test_mask], fused_probs, threshold=0.50)

    # ---- Persist all artifacts ----
    torch.save(gnn.state_dict(), out_dir / "graphsage.pt")
    torch.save(lstm.state_dict(), out_dir / "lstm.pt")
    joblib.dump(iso_forest, out_dir / "isolation_forest.joblib")
    joblib.dump(scaler, out_dir / "scaler.joblib")
    joblib.dump(temp_scaler, out_dir / "temporal_scaler.joblib")

    # Compact SHAP background sampled from normal training transactions
    bg_rng = np.random.default_rng(seed)
    bg_count = min(32, normal_train.shape[0])
    bg_idx = bg_rng.choice(normal_train.shape[0], size=bg_count, replace=False)
    np.save(out_dir / "shap_background.npy", normal_train[bg_idx].astype(np.float32))

    feature_stats = {
        "feature_names": FEATURE_NAMES,
        "temporal_feature_indices": TEMPORAL_FEATURE_INDICES,
        "means": [round(float(m), 6) for m in scaler.mean_],
        "stds": [round(float(s), 6) for s in scaler.scale_],
        "iso_dec_low": round(iso_low, 6),
        "iso_dec_high": round(iso_high, 6),
        "temperature": temperature,
        "fusion_weights": {"graphsage": 0.42, "isolation_forest": 0.30, "lstm": 0.28},
        "thresholds": {"medium": 50.0, "high": 72.0, "detector_flag": 62.0},
    }
    (out_dir / "feature_stats.json").write_text(json.dumps(feature_stats, indent=2), encoding="utf-8")

    metrics_report: dict[str, Any] = {
        "data_source": data_source,
        "schema": elliptic_schema_summary(),
        "split": {
            "method": "temporal_time_step_split",
            "cutoff_time_step": cutoff_step,
            "train_nodes": int(train_mask.sum()),
            "test_nodes": int(test_mask.sum()),
            "total_edges": int(bundle.edge_index.shape[1]),
        },
        "models": {
            "graphsage": gnn_metrics,
            "isolation_forest": iso_metrics,
            "lstm": lstm_metrics,
            "ensemble": ensemble_metrics,
        },
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics_report, indent=2), encoding="utf-8")
    print(json.dumps(metrics_report["models"], indent=2))
    print(f"Saved model weights and metrics to {out_dir}")
    return metrics_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Train MempoolSentinel multi-view AI models.")
    parser.add_argument("--elliptic-dir", type=str, default=None, help="Optional path to Kaggle Elliptic CSV directory.")
    parser.add_argument("--weights-dir", type=str, default=str(DEFAULT_WEIGHTS_DIR), help="Output directory for artifacts.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    train_all(weights_dir=args.weights_dir, elliptic_dir=args.elliptic_dir, seed=args.seed)


if __name__ == "__main__":
    main()
