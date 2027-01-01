"""SHAP + rule-based XAI explanation layer mapping detector signals to reason codes."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from graph_service.features import FEATURE_META, FEATURE_NAMES

logger = logging.getLogger(__name__)

try:
    import shap  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional if environment lacks shap
    shap = None  # type: ignore[assignment]

REASON_CODE_DESCRIPTIONS: dict[str, str] = {
    "Graph anomaly": "Graph anomaly: unusual multi-hop relationship pattern",
    "Feature anomaly": "Feature anomaly: transaction profile differs sharply from normal traffic",
    "Temporal anomaly": "Temporal anomaly: abnormal transaction burst or frequency",
    "Combined signal": "Combined signal: structural, feature and temporal anomalies",
    "Normal flow": "Normal flow: transaction profile aligns with baseline mempool traffic",
}

ADVISORY_NOTICE = (
    "Advisory intelligence only — anomaly scores do not prove malicious intent "
    "and are intended for human investigator review."
)


class XAIExplainer:
    """Computes SHAP feature attributions and investigator-facing reason codes."""

    def __init__(
        self,
        iso_forest: Any,
        background_scaled: np.ndarray,
        feature_means: np.ndarray,
        feature_stds: np.ndarray,
        feature_names: list[str] | None = None,
    ) -> None:
        self.iso_forest = iso_forest
        self.feature_names = feature_names or FEATURE_NAMES
        self.feature_means = np.asarray(feature_means, dtype=np.float64)
        self.feature_stds = np.maximum(np.asarray(feature_stds, dtype=np.float64), 1e-6)
        self.background = np.asarray(background_scaled, dtype=np.float64)
        # Keep a compact 8-sample representative background so real SHAP
        # decision_function explanations execute well under 100ms per transaction.
        if self.background.shape[0] > 8:
            idx = np.linspace(0, self.background.shape[0] - 1, num=8, dtype=int)
            self.background = self.background[idx]

        self._shap_explainer: Any = None
        self.explainer_kind: str = "zscore_surrogate"
        if shap is not None and iso_forest is not None and self.background.shape[0] >= 5:
            try:
                self._shap_explainer = shap.Explainer(
                    model=self.iso_forest.decision_function,
                    masker=self.background,
                )
                self.explainer_kind = "shap_permutation_decision_function"
            except Exception as exc:
                logger.warning("Falling back from shap.Explainer (%s).", exc)
                self._shap_explainer = None

    def compute_shap_contributions(
        self,
        raw_vector: np.ndarray,
        scaled_vector: np.ndarray,
        graph_grad: np.ndarray | None = None,
        temporal_salience: dict[str, float] | None = None,
        top_k: int = 8,
    ) -> list[dict[str, Any]]:
        """Return top-k signed feature contributions.

        Sign convention for forensic readability:
          - Positive (+): increases anomaly risk relative to baseline.
          - Negative (-): pulls score toward normal baseline traffic.
        """
        n_feat = len(self.feature_names)
        iso_shap = np.zeros(n_feat, dtype=np.float64)

        if self._shap_explainer is not None:
            try:
                # Modern SHAP API: evaluate IsolationForest.decision_function.
                # Lower decision_function => MORE anomalous, so negate to make + = risk driver.
                try:
                    sv = self._shap_explainer(scaled_vector.reshape(1, -1), max_evals=96)
                except TypeError:
                    sv = self._shap_explainer(scaled_vector.reshape(1, -1))
                vals = np.asarray(sv.values[0], dtype=np.float64)
                iso_shap = -vals
            except Exception as exc:
                logger.debug("SHAP evaluation fallback triggered: %s", exc)
                iso_shap = np.abs(scaled_vector) * 0.08 * np.sign(np.abs(scaled_vector) - 0.8)
        else:
            # Standardized deviation surrogate when SHAP unavailable
            iso_shap = (np.abs(scaled_vector) - 0.75) * 0.06

        # Blend gentle GraphSAGE input-gradient salience and LSTM temporal salience
        combined = iso_shap.copy()
        if graph_grad is not None and graph_grad.shape[0] == n_feat:
            norm_g = graph_grad / (np.max(np.abs(graph_grad)) + 1e-6)
            combined += 0.28 * norm_g * np.maximum(0.0, np.abs(scaled_vector) - 0.4) * np.max(np.abs(iso_shap) + 0.05)

        if temporal_salience:
            for fname, weight in temporal_salience.items():
                if fname in self.feature_names:
                    idx = self.feature_names.index(fname)
                    combined[idx] += float(weight)

        # Normalize contributions into crisp percentage-like risk points (-100..+100 scale, typically -25..+35)
        max_abs = float(np.max(np.abs(combined)))
        scale = 28.0 / max_abs if max_abs > 1e-6 else 1.0

        entries: list[dict[str, Any]] = []
        for idx, name in enumerate(self.feature_names):
            meta = FEATURE_META.get(name, {"label": name, "view": "feature"})
            z_score = float((raw_vector[idx] - self.feature_means[idx]) / self.feature_stds[idx])
            contrib = float(combined[idx] * scale)
            entries.append(
                {
                    "feature": name,
                    "label": meta["label"],
                    "view": meta["view"],
                    "value": round(float(raw_vector[idx]), 4),
                    "baseline_mean": round(float(self.feature_means[idx]), 4),
                    "z_score": round(z_score, 2),
                    "contribution": round(contrib, 2),
                    "direction": "risk" if contrib >= 0 else "normal",
                }
            )

        entries.sort(key=lambda item: abs(item["contribution"]), reverse=True)
        return entries[:top_k]

    def map_reason_codes(
        self,
        graph_score: float,
        iso_score: float,
        lstm_score: float,
        composite_score: float,
    ) -> tuple[str, list[dict[str, str]]]:
        """Map multi-view detector scores into investigator-facing reason codes."""
        g_flag = graph_score >= 62.0
        f_flag = iso_score >= 62.0
        t_flag = lstm_score >= 62.0
        active_count = sum([g_flag, f_flag, t_flag])

        codes: list[dict[str, str]] = []
        if active_count >= 2 or (composite_score >= 76.0 and sum([graph_score >= 52, iso_score >= 52, lstm_score >= 52]) >= 2):
            codes.append({"code": "Combined signal", "detail": REASON_CODE_DESCRIPTIONS["Combined signal"]})
        if g_flag:
            codes.append({"code": "Graph anomaly", "detail": REASON_CODE_DESCRIPTIONS["Graph anomaly"]})
        if f_flag:
            codes.append({"code": "Feature anomaly", "detail": REASON_CODE_DESCRIPTIONS["Feature anomaly"]})
        if t_flag:
            codes.append({"code": "Temporal anomaly", "detail": REASON_CODE_DESCRIPTIONS["Temporal anomaly"]})

        if not codes:
            if composite_score >= 50.0:
                # Surface the dominant single view even at moderate score
                dominant = max(
                    [("Graph anomaly", graph_score), ("Feature anomaly", iso_score), ("Temporal anomaly", lstm_score)],
                    key=lambda x: x[1],
                )[0]
                codes.append({"code": dominant, "detail": REASON_CODE_DESCRIPTIONS[dominant]})
            else:
                codes.append({"code": "Normal flow", "detail": REASON_CODE_DESCRIPTIONS["Normal flow"]})

        return codes[0]["code"], codes

    def build_plain_language_explanation(
        self,
        features: dict[str, float],
        primary_reason: str,
        model_scores: dict[str, float],
        shap_items: list[dict[str, Any]],
        composite_score: float,
    ) -> str:
        """Produce a concise, evidence-grounded explanation sentence for human analysts."""
        top_risk = [item for item in shap_items if item["contribution"] > 0][:3]
        if composite_score < 50.0:
            return (
                f"Low composite risk ({composite_score:.1f}/100). Fee rate ({features['fee_rate_sat_vb']:.1f} sat/vB), "
                f"neighborhood degree ({features['address_degree']:.1f}), and inter-arrival timing "
                f"({features['inter_arrival_sec']:.2f}s) remain within expected mempool baseline bounds."
            )

        evidence_bits: list[str] = []
        if features["output_entropy"] >= 0.60 and features["vout_count"] >= 4:
            evidence_bits.append(
                f"{int(features['vout_count'])} near-equal outputs (uniformity {features['output_entropy']:.2f}) suggesting collaborative mixing or structured fan-out"
            )
        if features["address_degree"] >= 8.0 or features["transaction_depth"] >= 3.0:
            evidence_bits.append(
                f"elevated graph connectivity (degree {features['address_degree']:.1f}, unconfirmed depth {int(features['transaction_depth'])})"
            )
        if features["fee_rate_sat_vb"] >= 140.0:
            evidence_bits.append(
                f"urgent fee rate of {features['fee_rate_sat_vb']:.1f} sat/vB ({features['total_value_btc']:.3f} BTC)"
            )
        if features["inter_arrival_sec"] <= 0.45 or features["burst_intensity"] >= 4.2:
            evidence_bits.append(
                f"rapid broadcast velocity ({features['inter_arrival_sec']:.2f}s inter-arrival, burst index {features['burst_intensity']:.1f})"
            )

        if not evidence_bits and top_risk:
            evidence_bits = [f"{it['label']}={it['value']} (z={it['z_score']:+.1f})" for it in top_risk]

        drivers = "; ".join(evidence_bits[:3])
        return (
            f"{primary_reason} ({composite_score:.1f}/100 — GraphSAGE {model_scores['graphsage']:.0f}, "
            f"Isolation Forest {model_scores['isolation_forest']:.0f}, LSTM {model_scores['lstm']:.0f}). "
            f"Key drivers: {drivers}."
        )
