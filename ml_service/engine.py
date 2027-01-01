"""Multi-view ensemble inference engine combining GraphSAGE, Isolation Forest, LSTM & SHAP XAI."""

from __future__ import annotations

import json
import logging
from collections import deque
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch

from graph_service.features import FEATURE_NAMES, ParsedTransaction

from .feature_schema import SEQ_LEN, TEMPORAL_FEATURE_INDICES, TEMPORAL_FEATURES
from .models import GraphSAGEAnomalyNet, TemporalLSTMNet
from .train_models import DEFAULT_WEIGHTS_DIR, train_all
from .xai import ADVISORY_NOTICE, XAIExplainer

logger = logging.getLogger(__name__)


class RiskEngine:
    """Loads pre-trained multi-view weights on startup and produces calibrated 0–100 risk + XAI."""

    def __init__(self, weights_dir: str | Path = DEFAULT_WEIGHTS_DIR, auto_train: bool = True) -> None:
        self.weights_dir = Path(weights_dir)
        self.auto_train = auto_train

        self.gnn: GraphSAGEAnomalyNet | None = None
        self.lstm: TemporalLSTMNet | None = None
        self.iso_forest: Any = None
        self.scaler: Any = None
        self.temp_scaler: Any = None
        self.explainer: XAIExplainer | None = None
        self.feature_stats: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {}
        self._temporal_buffer: deque[np.ndarray] = deque(maxlen=SEQ_LEN)
        self._score_history: deque[float] = deque(maxlen=500)
        self.loaded: bool = False

    def load(self) -> None:
        required = [
            "graphsage.pt",
            "lstm.pt",
            "isolation_forest.joblib",
            "scaler.joblib",
            "temporal_scaler.joblib",
            "shap_background.npy",
            "feature_stats.json",
        ]
        missing = [f for f in required if not (self.weights_dir / f).exists()]
        if missing:
            if not self.auto_train:
                raise FileNotFoundError(f"Missing model weights in {self.weights_dir}: {missing}")
            logger.info("Weights missing (%s); running offline Elliptic-schema training...", missing)
            train_all(weights_dir=self.weights_dir)

        self.feature_stats = json.loads((self.weights_dir / "feature_stats.json").read_text(encoding="utf-8"))
        metrics_path = self.weights_dir / "metrics.json"
        if metrics_path.exists():
            self.metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

        self.scaler = joblib.load(self.weights_dir / "scaler.joblib")
        self.temp_scaler = joblib.load(self.weights_dir / "temporal_scaler.joblib")
        self.iso_forest = joblib.load(self.weights_dir / "isolation_forest.joblib")

        self.gnn = GraphSAGEAnomalyNet(in_channels=len(FEATURE_NAMES), hidden_channels=48, dropout=0.25)
        self.gnn.load_state_dict(torch.load(self.weights_dir / "graphsage.pt", map_location="cpu", weights_only=True))
        self.gnn.eval()

        self.lstm = TemporalLSTMNet(input_dim=len(TEMPORAL_FEATURES), hidden_dim=32, num_layers=1)
        self.lstm.load_state_dict(torch.load(self.weights_dir / "lstm.pt", map_location="cpu", weights_only=True))
        self.lstm.eval()

        background = np.load(self.weights_dir / "shap_background.npy")
        self.explainer = XAIExplainer(
            iso_forest=self.iso_forest,
            background_scaled=background,
            feature_means=np.array(self.feature_stats["means"], dtype=np.float64),
            feature_stds=np.array(self.feature_stats["stds"], dtype=np.float64),
            feature_names=FEATURE_NAMES,
        )
        self.loaded = True
        logger.info("RiskEngine loaded weights from %s (explainer=%s).", self.weights_dir, self.explainer.explainer_kind)

    def _scale_live(self, raw_vec: np.ndarray) -> np.ndarray:
        return np.clip(self.scaler.transform(raw_vec.reshape(1, -1))[0], -8.0, 8.0).astype(np.float32)

    def score_transaction(
        self,
        parsed: ParsedTransaction,
        neighbor_feature_matrix: list[list[float]],
        edge_pairs: list[tuple[int, int]],
    ) -> dict[str, Any]:
        """Run GraphSAGE, Isolation Forest, and LSTM inference with SHAP + rule-based XAI."""
        if not self.loaded:
            self.load()

        assert self.gnn is not None and self.lstm is not None and self.explainer is not None

        raw_vec = np.asarray(parsed.feature_vector, dtype=np.float32)
        scaled_vec = self._scale_live(raw_vec)

        # ---- 1. GraphSAGE structural neighborhood score + input gradient salience ----
        nbr_mat = np.asarray(neighbor_feature_matrix, dtype=np.float32)
        if nbr_mat.ndim != 2 or nbr_mat.shape[1] != len(FEATURE_NAMES):
            nbr_mat = raw_vec.reshape(1, -1)
        nbr_scaled = np.clip(self.scaler.transform(nbr_mat), -8.0, 8.0).astype(np.float32)
        x_tensor = torch.tensor(nbr_scaled, dtype=torch.float32, requires_grad=True)
        if not edge_pairs:
            edge_pairs = [(0, 0)]
        edge_tensor = torch.tensor(edge_pairs, dtype=torch.long).t().contiguous()

        temperature = float(self.feature_stats.get("temperature", 0.8))

        self.gnn.zero_grad(set_to_none=True)
        gnn_logit = self.gnn(x_tensor, edge_tensor)[0]
        gnn_prob = float(torch.sigmoid(gnn_logit / temperature).item())
        gnn_logit.backward()
        graph_grad = x_tensor.grad[0].detach().abs().numpy() if x_tensor.grad is not None else np.zeros_like(raw_vec)
        graph_score = round(float(np.clip(gnn_prob * 100.0, 0.0, 100.0)), 1)

        # ---- 2. Isolation Forest tabular outlier score ----
        iso_dec = float(self.iso_forest.decision_function(scaled_vec.reshape(1, -1))[0])
        iso_low = float(self.feature_stats.get("iso_dec_low", -0.22))
        iso_high = float(self.feature_stats.get("iso_dec_high", 0.14))
        iso_prob = float(np.clip((iso_high - iso_dec) / max(1e-6, iso_high - iso_low), 0.0, 1.0))
        iso_score = round(iso_prob * 100.0, 1)

        # ---- 3. Temporal LSTM sequence anomaly score ----
        temp_step = raw_vec[TEMPORAL_FEATURE_INDICES].astype(np.float32)
        temp_scaled_step = np.clip(self.temp_scaler.transform(temp_step.reshape(1, -1))[0], -8.0, 8.0)
        # Clear stale burst carry-over when traffic is calm (inter_arrival >= 1.5s)
        # so an unrelated past burst never bleeds into a quiet subsequent transaction.
        if parsed.features["inter_arrival_sec"] >= 1.5 and parsed.features["transaction_depth"] <= 1:
            self._temporal_buffer.clear()
        self._temporal_buffer.append(temp_scaled_step)
        seq_list = list(self._temporal_buffer)
        while len(seq_list) < SEQ_LEN:
            seq_list.insert(0, seq_list[0])
        seq_tensor = torch.tensor(np.stack(seq_list, axis=0)[None, :, :], dtype=torch.float32)
        with torch.no_grad():
            lstm_prob = float(torch.sigmoid(self.lstm(seq_tensor)[0] / temperature).item())
        lstm_score = round(lstm_prob * 100.0, 1)

        # ---- 4. Ensemble Fusion (calibrated weights + conservative consensus boost) ----
        weights = self.feature_stats.get("fusion_weights", {"graphsage": 0.42, "isolation_forest": 0.30, "lstm": 0.28})
        thresholds = self.feature_stats.get("thresholds", {"medium": 50.0, "high": 72.0, "detector_flag": 62.0})
        base_score = (
            weights["graphsage"] * graph_score
            + weights["isolation_forest"] * iso_score
            + weights["lstm"] * lstm_score
        )
        flag_cut = float(thresholds.get("detector_flag", 62.0))
        high_detectors = sum(1 for s in (graph_score, iso_score, lstm_score) if s >= flag_cut)
        consensus_boost = 5.0 if high_detectors == 3 else 3.0 if high_detectors == 2 else 0.0
        composite_score = round(float(np.clip(base_score + consensus_boost, 0.0, 100.0)), 1)

        med_cut = float(thresholds.get("medium", 50.0))
        high_cut = float(thresholds.get("high", 72.0))
        severity = "HIGH" if composite_score >= high_cut else "MEDIUM" if composite_score >= med_cut else "LOW"
        self._score_history.append(composite_score)

        # ---- 5. SHAP + Rule-Based XAI ----
        temporal_salience = {
            "inter_arrival_sec": max(0.0, (0.6 - parsed.features["inter_arrival_sec"]) * 0.14),
            "burst_intensity": max(0.0, (parsed.features["burst_intensity"] - 3.0) * 0.045),
            "value_velocity_btc_min": max(0.0, (parsed.features["value_velocity_btc_min"] - 15.0) * 0.004),
        }
        shap_items = self.explainer.compute_shap_contributions(
            raw_vector=raw_vec,
            scaled_vector=scaled_vec,
            graph_grad=graph_grad,
            temporal_salience=temporal_salience,
            top_k=8,
        )
        primary_code, reason_codes = self.explainer.map_reason_codes(
            graph_score=graph_score,
            iso_score=iso_score,
            lstm_score=lstm_score,
            composite_score=composite_score,
        )
        model_scores = {
            "graphsage": graph_score,
            "isolation_forest": iso_score,
            "lstm": lstm_score,
        }
        explanation = self.explainer.build_plain_language_explanation(
            features=parsed.features,
            primary_reason=primary_code,
            model_scores=model_scores,
            shap_items=shap_items,
            composite_score=composite_score,
        )

        return {
            "risk_score": composite_score,
            "severity": severity,
            "model_scores": model_scores,
            "primary_reason_code": primary_code,
            "reason_codes": reason_codes,
            "shap_contributions": shap_items,
            "explanation": explanation,
            "explainer": self.explainer.explainer_kind,
            "advisory_notice": ADVISORY_NOTICE,
        }

    def drift_summary(self) -> dict[str, Any]:
        if not self._score_history:
            return {"mean_risk": 0.0, "std_risk": 0.0, "samples": 0}
        arr = np.asarray(self._score_history, dtype=np.float64)
        return {
            "mean_risk": round(float(arr.mean()), 2),
            "std_risk": round(float(arr.std()), 2),
            "samples": int(arr.size),
        }
