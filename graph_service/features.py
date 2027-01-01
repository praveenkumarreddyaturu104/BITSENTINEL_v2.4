"""Bitcoin mempool transaction, graph, and temporal feature engineering."""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any

SATOSHIS_PER_BTC = 100_000_000.0

FEATURE_NAMES: list[str] = [
    # Transaction view (8)
    "total_value_btc",
    "fee_sats",
    "fee_rate_sat_vb",
    "vin_count",
    "vout_count",
    "vsize_vb",
    "output_entropy",
    "fee_to_value_ratio",
    # Graph view (5)
    "address_degree",
    "neighborhood_density",
    "transaction_depth",
    "fan_out_in_ratio",
    "unique_neighbor_ratio",
    # Temporal view (3)
    "inter_arrival_sec",
    "burst_intensity",
    "value_velocity_btc_min",
]

FEATURE_META: dict[str, dict[str, str]] = {
    "total_value_btc": {"label": "Total Value (BTC)", "view": "feature"},
    "fee_sats": {"label": "Fee (sats)", "view": "feature"},
    "fee_rate_sat_vb": {"label": "Fee Rate (sat/vB)", "view": "feature"},
    "vin_count": {"label": "Input Count", "view": "feature"},
    "vout_count": {"label": "Output Count", "view": "feature"},
    "vsize_vb": {"label": "Virtual Size (vB)", "view": "feature"},
    "output_entropy": {"label": "Output Entropy", "view": "graph"},
    "fee_to_value_ratio": {"label": "Fee / Value Ratio", "view": "feature"},
    "address_degree": {"label": "Address Degree", "view": "graph"},
    "neighborhood_density": {"label": "Neighborhood Density", "view": "graph"},
    "transaction_depth": {"label": "Unconfirmed Depth", "view": "graph"},
    "fan_out_in_ratio": {"label": "Fan-Out / Fan-In Ratio", "view": "graph"},
    "unique_neighbor_ratio": {"label": "Unique Neighbor Ratio", "view": "graph"},
    "inter_arrival_sec": {"label": "Inter-Arrival (s)", "view": "temporal"},
    "burst_intensity": {"label": "Burst Intensity", "view": "temporal"},
    "value_velocity_btc_min": {"label": "Value Velocity (BTC/m)", "view": "temporal"},
}


@dataclass
class ParsedTransaction:
    txid: str
    timestamp: float
    total_value_btc: float
    fee_sats: int
    fee_rate_sat_vb: float
    vin_count: int
    vout_count: int
    vsize_vb: int
    input_addresses: list[str]
    output_addresses: list[str]
    parent_txids: list[str]
    inputs_detail: list[dict[str, Any]]
    outputs_detail: list[dict[str, Any]]
    features: dict[str, float]
    feature_vector: list[float]
    temporal_series: list[float] = field(default_factory=list)
    scenario: str = "live"
    description: str = ""
    source: str = "mempool"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _multi_output_uniformity(values: list[int]) -> float:
    """Measure CoinJoin-like equal-output uniformity for multi-party transactions.

    Standard 1- and 2-output Bitcoin payments (payment + change) naturally exhibit
    high 2-bin Shannon entropy (~0.90-1.00), so uniformity is only scored when a
    transaction has >= 3 outputs.
    """
    positive = [v for v in values if v > 0]
    n = len(positive)
    if n <= 2:
        return 0.0
    total = float(sum(positive))
    if total <= 0.0:
        return 0.0
    entropy = 0.0
    for val in positive:
        p = val / total
        entropy -= p * math.log2(p)
    max_entropy = math.log2(n)
    norm_ent = float(entropy / max_entropy) if max_entropy > 0 else 0.0
    # Scale smoothly from n=3 (0.55) to n>=6 (1.0) so small batches stay moderate
    multiplicity_scale = min(1.0, 0.35 + (n - 2) * 0.2)
    return float(norm_ent * multiplicity_scale)


class FeatureExtractor:
    """Stateful extractor producing transaction, graph, and temporal features per tx."""

    def __init__(self, temporal_window_sec: float = 15.0, sparkline_points: int = 16) -> None:
        self.temporal_window_sec = temporal_window_sec
        self.sparkline_points = sparkline_points
        self._recent_events: deque[tuple[float, float]] = deque(maxlen=512)
        self._last_tx_time: float | None = None
        self._address_last_seen: dict[str, float] = {}
        self._burst_history: deque[float] = deque([0.8, 1.0, 0.9, 1.1, 0.7, 1.2, 1.0, 0.9], maxlen=sparkline_points)

    def extract(self, raw_tx: dict[str, Any], graph_stats: dict[str, float]) -> ParsedTransaction:
        txid = str(raw_tx["txid"])
        ts = float(raw_tx.get("timestamp") or time.time())
        vin_list = raw_tx.get("vin") or []
        vout_list = raw_tx.get("vout") or []

        inputs_detail: list[dict[str, Any]] = []
        input_addresses: list[str] = []
        parent_txids: list[str] = []
        total_in_sats = 0

        for inp in vin_list:
            prev = inp.get("prevout") or {}
            addr = prev.get("scriptpubkey_address") or f"in_{str(inp.get('txid', 'coinbase'))[:10]}"
            val = int(prev.get("value") or 0)
            prev_txid = inp.get("txid")
            if isinstance(prev_txid, str) and len(prev_txid) >= 8:
                parent_txids.append(prev_txid)
            input_addresses.append(addr)
            total_in_sats += val
            inputs_detail.append({"address": addr, "value_sats": val, "prev_txid": prev_txid})

        outputs_detail: list[dict[str, Any]] = []
        output_addresses: list[str] = []
        output_values: list[int] = []
        total_out_sats = 0

        for out in vout_list:
            addr = out.get("scriptpubkey_address") or f"out_{txid[:10]}_{len(outputs_detail)}"
            val = int(out.get("value") or 0)
            output_addresses.append(addr)
            output_values.append(val)
            total_out_sats += val
            outputs_detail.append({"address": addr, "value_sats": val})

        fee_sats = int(raw_tx.get("fee") or max(0, total_in_sats - total_out_sats))
        vsize_vb = max(1, int(raw_tx.get("vsize") or max(1, int(raw_tx.get("weight", 400)) // 4)))
        fee_rate = round(fee_sats / float(vsize_vb), 3)

        total_sats = max(total_out_sats, total_in_sats - fee_sats, 1)
        total_value_btc = total_sats / SATOSHIS_PER_BTC
        vin_count = max(1, len(vin_list)) if vin_list else 1
        vout_count = max(1, len(vout_list)) if vout_list else 1

        # Multi-output equal-denomination mixing indicator (0.0 for normal 1-2 output txs)
        output_entropy = _multi_output_uniformity(output_values)
        fee_to_value_ratio = min(0.5, float(fee_sats) / float(total_sats))

        # Graph view metrics from Neo4j / embedded store
        address_degree = float(graph_stats.get("address_degree", float(vin_count + vout_count)))
        neighborhood_density = float(graph_stats.get("neighborhood_density", 0.15))
        transaction_depth = float(graph_stats.get("transaction_depth", 0.0))
        fan_out_in_ratio = (vout_count + 0.5) / (vin_count + 0.5)

        all_addrs = input_addresses + output_addresses
        unique_addrs = set(all_addrs)
        unique_neighbor_ratio = len(unique_addrs) / float(max(1, len(all_addrs)))

        # Temporal view metrics
        inter_arrivals: list[float] = []
        for addr in unique_addrs:
            prev_seen = self._address_last_seen.get(addr)
            if prev_seen is not None and ts >= prev_seen:
                inter_arrivals.append(ts - prev_seen)
            self._address_last_seen[addr] = ts

        if inter_arrivals:
            inter_arrival_sec = max(0.02, min(inter_arrivals))
        elif self._last_tx_time is not None and ts >= self._last_tx_time:
            inter_arrival_sec = max(0.02, ts - self._last_tx_time)
        else:
            inter_arrival_sec = 2.4
        self._last_tx_time = ts

        # Trim rolling window
        self._recent_events.append((ts, total_value_btc))
        cutoff = ts - self.temporal_window_sec
        while self._recent_events and self._recent_events[0][0] < cutoff:
            self._recent_events.popleft()

        window_count = len(self._recent_events)
        window_btc = sum(v for _, v in self._recent_events)
        # Calibrated against typical replay + live traffic so routine 1-2 tx/sec
        # arrivals sit near 0.7-1.6 while genuine sub-second bursts spike sharply.
        short_spike = 1.0 / max(0.12, inter_arrival_sec)
        rate_ratio = window_count / 12.0
        burst_intensity = round(min(22.0, rate_ratio * 0.9 + max(0.0, short_spike - 0.85) * 0.85), 3)
        # Express rolling throughput as BTC/min equivalent scaled from the 15s window
        value_velocity = round(min(120.0, window_btc * (15.0 / max(1.0, self.temporal_window_sec))), 4)

        self._burst_history.append(round(burst_intensity, 2))

        features: dict[str, float] = {
            "total_value_btc": round(total_value_btc, 6),
            "fee_sats": float(fee_sats),
            "fee_rate_sat_vb": round(fee_rate, 3),
            "vin_count": float(vin_count),
            "vout_count": float(vout_count),
            "vsize_vb": float(vsize_vb),
            "output_entropy": round(output_entropy, 4),
            "fee_to_value_ratio": round(fee_to_value_ratio, 6),
            "address_degree": round(address_degree, 3),
            "neighborhood_density": round(neighborhood_density, 4),
            "transaction_depth": round(transaction_depth, 2),
            "fan_out_in_ratio": round(fan_out_in_ratio, 4),
            "unique_neighbor_ratio": round(unique_neighbor_ratio, 4),
            "inter_arrival_sec": round(min(inter_arrival_sec, 60.0), 4),
            "burst_intensity": round(burst_intensity, 4),
            "value_velocity_btc_min": round(value_velocity, 4),
        }
        feature_vector = [features[name] for name in FEATURE_NAMES]

        return ParsedTransaction(
            txid=txid,
            timestamp=ts,
            total_value_btc=round(total_value_btc, 6),
            fee_sats=fee_sats,
            fee_rate_sat_vb=round(fee_rate, 2),
            vin_count=vin_count,
            vout_count=vout_count,
            vsize_vb=vsize_vb,
            input_addresses=input_addresses,
            output_addresses=output_addresses,
            parent_txids=parent_txids,
            inputs_detail=inputs_detail,
            outputs_detail=outputs_detail,
            features=features,
            feature_vector=feature_vector,
            temporal_series=list(self._burst_history),
            scenario=str(raw_tx.get("scenario") or "live"),
            description=str(raw_tx.get("description") or ""),
            source=str(raw_tx.get("source") or "mempool"),
        )
