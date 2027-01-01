"""PyTorch & PyTorch Geometric model definitions for MempoolSentinel."""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

# Compatibility shim: PyTorch 2.16+ removed `torch.jit.script` while
# torch_geometric 2.8.x still calls it at module import time inside unused
# pooling utilities (`SelectOutput`). We run GraphSAGE eagerly via PyG's
# `SAGEConv`, so a no-op decorator lets the real PyG layer import cleanly.
if not hasattr(torch.jit, "script"):
    torch.jit.script = lambda obj, *args, **kwargs: obj  # type: ignore[attr-defined]

from torch_geometric.nn import SAGEConv


class GraphSAGEAnomalyNet(nn.Module):
    """2-layer inductive GraphSAGE network for structural neighborhood anomaly scoring.

    Uses PyTorch Geometric's `SAGEConv` mean aggregator to learn neighborhood-aware
    transaction representations suitable for focused ego-subgraph inference.
    """

    def __init__(self, in_channels: int, hidden_channels: int = 48, dropout: float = 0.25) -> None:
        super().__init__()
        self.conv1 = SAGEConv(in_channels, hidden_channels, aggr="mean")
        self.conv2 = SAGEConv(hidden_channels, hidden_channels // 2, aggr="mean")
        self.norm1 = nn.LayerNorm(hidden_channels)
        self.dropout = dropout
        self.head = nn.Linear(hidden_channels // 2, 1)

    def encode(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        h = self.conv1(x, edge_index)
        h = self.norm1(h)
        h = F.relu(h)
        h = F.dropout(h, p=self.dropout, training=self.training)
        h = self.conv2(h, edge_index)
        return F.relu(h)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        emb = self.encode(x, edge_index)
        return self.head(emb).squeeze(-1)


class TemporalLSTMNet(nn.Module):
    """LSTM sequence detector modeling inter-arrival bursts, velocity, and fee spikes."""

    def __init__(self, input_dim: int = 4, hidden_dim: int = 32, num_layers: int = 1, dropout: float = 0.1) -> None:
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
        )

    def forward(self, seq: torch.Tensor) -> torch.Tensor:
        # seq shape: [batch, seq_len, input_dim]
        output, _ = self.lstm(seq)
        last_hidden = output[:, -1, :]
        return self.fc(last_hidden).squeeze(-1)
