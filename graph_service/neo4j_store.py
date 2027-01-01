"""Neo4j 5 graph persistence with embedded NetworkX adapter for offline demos."""

from __future__ import annotations

import logging
import os
from typing import Any

import networkx as nx

from .features import ParsedTransaction

logger = logging.getLogger(__name__)

try:
    from neo4j import AsyncGraphDatabase  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - optional at unit-test time
    AsyncGraphDatabase = None  # type: ignore[assignment]


class GraphStore:
    """Stores Transaction/Address nodes & relationships in Neo4j (or embedded NetworkX)."""

    def __init__(
        self,
        uri: str | None = None,
        user: str | None = None,
        password: str | None = None,
        mode: str | None = None,
    ) -> None:
        self.uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
        self.user = user or os.getenv("NEO4J_USER", "neo4j")
        self.password = password or os.getenv("NEO4J_PASSWORD", "mempoolsentinel")
        self.mode = (mode or os.getenv("NEO4J_ENABLED", "auto")).lower()
        self._driver: Any = None
        self.backend_kind: str = "embedded_networkx"

        # Fast local shadow graph for sub-millisecond GNN ego-subgraph sampling & fallback queries
        self.graph: nx.DiGraph = nx.DiGraph()
        self.tx_risk: dict[str, dict[str, Any]] = {}
        self._tx_depth_cache: dict[str, int] = {}

    async def start(self) -> str:
        if self.mode == "false" or AsyncGraphDatabase is None:
            self.backend_kind = "embedded_networkx"
            return self.backend_kind

        try:
            driver = AsyncGraphDatabase.driver(self.uri, auth=(self.user, self.password))
            await driver.verify_connectivity()
            async with driver.session() as session:
                await session.run("CREATE CONSTRAINT tx_id_unique IF NOT EXISTS FOR (t:Transaction) REQUIRE t.txid IS UNIQUE")
                await session.run("CREATE CONSTRAINT addr_id_unique IF NOT EXISTS FOR (a:Address) REQUIRE a.address IS UNIQUE")
            self._driver = driver
            self.backend_kind = "neo4j"
            logger.info("Connected to Neo4j at %s.", self.uri)
        except Exception as exc:
            if self.mode == "true":
                raise
            self._driver = None
            self.backend_kind = "embedded_networkx"
            logger.warning("Neo4j %s unavailable (%s); using embedded NetworkX graph store.", self.uri, exc)
        return self.backend_kind

    async def close(self) -> None:
        if self._driver is not None:
            await self._driver.close()
            self._driver = None

    def preview_graph_stats(self, raw_tx: dict[str, Any]) -> dict[str, float]:
        """Compute current graph neighborhood metrics before scoring the transaction."""
        vin_list = raw_tx.get("vin") or []
        vout_list = raw_tx.get("vout") or []

        addresses: set[str] = set()
        parent_txids: list[str] = []
        for inp in vin_list:
            prev = inp.get("prevout") or {}
            if prev.get("scriptpubkey_address"):
                addresses.add(prev["scriptpubkey_address"])
            if inp.get("txid"):
                parent_txids.append(inp["txid"])
        for out in vout_list:
            if out.get("scriptpubkey_address"):
                addresses.add(out["scriptpubkey_address"])

        degrees: list[int] = []
        for addr in addresses:
            node_id = f"addr:{addr}"
            if node_id in self.graph:
                # Cap historical address reuse contribution so long-running demos and
                # hot exchange wallets don't falsely saturate structural risk scores.
                raw_deg = self.graph.degree(node_id)
                capped_deg = min(raw_deg, 5) + int(max(0, raw_deg - 5) ** 0.35)
                degrees.append(min(10, capped_deg + 1))
            else:
                degrees.append(1)

        # Estimate transaction depth from unconfirmed ancestors already seen
        max_parent_depth = 0
        existing_parents = 0
        for ptx in parent_txids:
            if ptx in self._tx_depth_cache:
                existing_parents += 1
                max_parent_depth = max(max_parent_depth, self._tx_depth_cache[ptx] + 1)

        # Structural hub/cluster metrics based on transaction topology (prevents
        # 1-in/2-out normal payments from hitting 0.9 density after address reuse).
        io_count = len(vin_list) + len(vout_list)
        reused_addrs = sum(1 for addr in addresses if f"addr:{addr}" in self.graph)
        reuse_ratio = reused_addrs / float(max(1, len(addresses)))
        fan_complexity = min(1.0, max(0.0, (io_count - 3) / 11.0))
        density = min(0.98, round(0.08 + 0.62 * fan_complexity + 0.14 * min(1.0, reuse_ratio * 0.6) + 0.14 * min(1.0, max_parent_depth / 5.0), 4))

        avg_degree = (sum(degrees) / len(degrees)) if degrees else float(io_count)
        blended_degree = 0.6 * avg_degree + 0.4 * min(18.0, float(io_count))

        return {
            "address_degree": round(blended_degree, 3),
            "neighborhood_density": round(density, 4),
            "transaction_depth": float(min(12, max(max_parent_depth, existing_parents))),
        }

    async def upsert_transaction(
        self,
        parsed: ParsedTransaction,
        risk_score: float = 0.0,
        severity: str = "LOW",
        reason_code: str = "Normal flow",
    ) -> None:
        tx_nid = f"tx:{parsed.txid}"
        depth = int(parsed.features.get("transaction_depth", 0))
        self._tx_depth_cache[parsed.txid] = depth

        self.graph.add_node(
            tx_nid,
            kind="transaction",
            txid=parsed.txid,
            label=f"{parsed.txid[:6]}…{parsed.txid[-4:]}",
            value_btc=parsed.total_value_btc,
            fee_sats=parsed.fee_sats,
            fee_rate=parsed.fee_rate_sat_vb,
            vin_count=parsed.vin_count,
            vout_count=parsed.vout_count,
            risk_score=round(risk_score, 1),
            severity=severity,
            reason_code=reason_code,
            timestamp=parsed.timestamp,
        )
        self.tx_risk[parsed.txid] = {
            "risk_score": round(risk_score, 1),
            "severity": severity,
            "reason_code": reason_code,
        }

        for inp in parsed.inputs_detail:
            addr = inp["address"]
            addr_nid = f"addr:{addr}"
            if addr_nid not in self.graph:
                self.graph.add_node(
                    addr_nid,
                    kind="address",
                    address=addr,
                    label=f"{addr[:6]}…{addr[-4:]}",
                    risk_score=round(risk_score * 0.6, 1),
                    severity=severity if risk_score >= 45 else "LOW",
                )
            else:
                prev_r = float(self.graph.nodes[addr_nid].get("risk_score", 0.0))
                new_r = max(prev_r, round(risk_score * 0.8, 1))
                self.graph.nodes[addr_nid]["risk_score"] = new_r
                self.graph.nodes[addr_nid]["severity"] = (
                    "HIGH" if new_r >= 72 else "MEDIUM" if new_r >= 50 else "LOW"
                )
            self.graph.add_edge(
                addr_nid,
                tx_nid,
                rel="INPUT_OF",
                value_btc=round(inp["value_sats"] / 1e8, 6),
                anomalous=risk_score >= 62,
            )
            prev_txid = inp.get("prev_txid")
            if isinstance(prev_txid, str) and f"tx:{prev_txid}" in self.graph:
                self.graph.add_edge(
                    f"tx:{prev_txid}",
                    tx_nid,
                    rel="SPENDS",
                    value_btc=round(inp["value_sats"] / 1e8, 6),
                    anomalous=risk_score >= 62,
                )

        for out in parsed.outputs_detail:
            addr = out["address"]
            addr_nid = f"addr:{addr}"
            if addr_nid not in self.graph:
                self.graph.add_node(
                    addr_nid,
                    kind="address",
                    address=addr,
                    label=f"{addr[:6]}…{addr[-4:]}",
                    risk_score=round(risk_score * 0.75, 1),
                    severity=severity if risk_score >= 50 else "LOW",
                )
            else:
                prev_r = float(self.graph.nodes[addr_nid].get("risk_score", 0.0))
                new_r = max(prev_r, round(risk_score * 0.85, 1))
                self.graph.nodes[addr_nid]["risk_score"] = new_r
                self.graph.nodes[addr_nid]["severity"] = (
                    "HIGH" if new_r >= 72 else "MEDIUM" if new_r >= 50 else "LOW"
                )
            self.graph.add_edge(
                tx_nid,
                addr_nid,
                rel="OUTPUT_TO",
                value_btc=round(out["value_sats"] / 1e8, 6),
                anomalous=risk_score >= 62,
            )

        # Keep shadow graph bounded for sustained streaming memory stability
        if self.graph.number_of_nodes() > 2500:
            oldest_txs = sorted(
                (
                    (nid, data.get("timestamp", 0.0))
                    for nid, data in self.graph.nodes(data=True)
                    if data.get("kind") == "transaction"
                ),
                key=lambda x: x[1],
            )[:250]
            for nid, _ in oldest_txs:
                self.graph.remove_node(nid)
            isolates = list(nx.isolates(self.graph))
            self.graph.remove_nodes_from(isolates)

        if self._driver is not None and self.backend_kind == "neo4j":
            await self._upsert_neo4j(parsed, risk_score, severity, reason_code)

    async def _upsert_neo4j(
        self,
        parsed: ParsedTransaction,
        risk_score: float,
        severity: str,
        reason_code: str,
    ) -> None:
        query = """
        MERGE (t:Transaction {txid: $txid})
        SET t.value_btc = $value_btc,
            t.fee_sats = $fee_sats,
            t.fee_rate = $fee_rate,
            t.vin_count = $vin_count,
            t.vout_count = $vout_count,
            t.risk_score = $risk_score,
            t.severity = $severity,
            t.reason_code = $reason_code,
            t.timestamp = $timestamp
        WITH t
        UNWIND $inputs AS inp
          MERGE (ia:Address {address: inp.address})
          MERGE (ia)-[r1:INPUT_OF]->(t)
          SET r1.value_sats = inp.value_sats
        WITH t
        UNWIND $outputs AS out
          MERGE (oa:Address {address: out.address})
          MERGE (t)-[r2:OUTPUT_TO]->(oa)
          SET r2.value_sats = out.value_sats
        """
        try:
            async with self._driver.session() as session:
                await session.run(
                    query,
                    txid=parsed.txid,
                    value_btc=parsed.total_value_btc,
                    fee_sats=parsed.fee_sats,
                    fee_rate=parsed.fee_rate_sat_vb,
                    vin_count=parsed.vin_count,
                    vout_count=parsed.vout_count,
                    risk_score=float(risk_score),
                    severity=severity,
                    reason_code=reason_code,
                    timestamp=parsed.timestamp,
                    inputs=parsed.inputs_detail,
                    outputs=parsed.outputs_detail,
                )
        except Exception as exc:
            logger.warning("Neo4j write failed for %s: %s", parsed.txid, exc)

    def get_ego_subgraph(self, txid: str, max_hops: int = 2, max_nodes: int = 65) -> dict[str, Any]:
        """Extract a multi-hop Cytoscape.js-ready subgraph centered on `txid`."""
        target_nid = f"tx:{txid}"
        if target_nid not in self.graph:
            return {"focus_txid": txid, "hops": max_hops, "nodes": [], "edges": [], "summary": {"node_count": 0, "edge_count": 0, "anomalous_edges": 0}}

        undirected = self.graph.to_undirected(as_view=True)
        lengths = nx.single_source_shortest_path_length(undirected, target_nid, cutoff=max(1, min(max_hops, 3)))
        # Prioritize closer hops and higher-risk nodes if capping graph size
        ordered_nodes = sorted(
            lengths.items(),
            key=lambda item: (item[1], -float(self.graph.nodes[item[0]].get("risk_score", 0.0))),
        )[:max_nodes]
        selected_ids = {nid for nid, _ in ordered_nodes}
        hop_map = {nid: hop for nid, hop in ordered_nodes}

        nodes: list[dict[str, Any]] = []
        for nid in selected_ids:
            attrs = dict(self.graph.nodes[nid])
            kind = attrs.get("kind", "address")
            risk = float(attrs.get("risk_score", 0.0))
            severity = attrs.get("severity", "LOW")
            nodes.append(
                {
                    "data": {
                        "id": nid,
                        "label": attrs.get("label", nid[:10]),
                        "type": kind,
                        "is_focus": nid == target_nid,
                        "hop": hop_map.get(nid, 0),
                        "risk_score": round(risk, 1),
                        "severity": severity,
                        "txid": attrs.get("txid"),
                        "address": attrs.get("address"),
                        "value_btc": attrs.get("value_btc"),
                        "fee_rate": attrs.get("fee_rate"),
                        "reason_code": attrs.get("reason_code"),
                        "degree": int(self.graph.degree(nid)),
                    }
                }
            )

        edges: list[dict[str, Any]] = []
        anomalous_edges = 0
        for idx, (u, v, eattrs) in enumerate(self.graph.edges(data=True)):
            if u in selected_ids and v in selected_ids:
                is_anom = bool(eattrs.get("anomalous", False))
                if is_anom:
                    anomalous_edges += 1
                edges.append(
                    {
                        "data": {
                            "id": f"e:{idx}:{u[:12]}:{v[:12]}",
                            "source": u,
                            "target": v,
                            "rel": eattrs.get("rel", "FLOW"),
                            "value_btc": eattrs.get("value_btc", 0.0),
                            "anomalous": is_anom,
                            "label": f"{eattrs.get('value_btc', 0.0):.3f} BTC" if eattrs.get("rel") != "SPENDS" else "SPENDS",
                        }
                    }
                )

        return {
            "focus_txid": txid,
            "hops": max_hops,
            "nodes": nodes,
            "edges": edges,
            "summary": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "anomalous_edges": anomalous_edges,
                "backend": self.backend_kind,
            },
        }

    def get_local_neighborhood_vectors(self, txid: str, feature_map: dict[str, list[float]], fallback_vec: list[float]) -> tuple[list[list[float]], list[tuple[int, int]]]:
        """Build a compact directed edge_index + node feature matrix for PyG GraphSAGE inference."""
        tx_nid = f"tx:{txid}"
        neighbor_txids: list[str] = [txid]
        # Gather 1-hop/2-hop related transactions via shared addresses or SPENDS links
        if tx_nid in self.graph:
            undirected = self.graph.to_undirected(as_view=True)
            lengths = nx.single_source_shortest_path_length(undirected, tx_nid, cutoff=2)
            for nid in lengths:
                if nid.startswith("tx:") and nid != tx_nid:
                    other = nid[3:]
                    if other in feature_map:
                        neighbor_txids.append(other)
                if len(neighbor_txids) >= 16:
                    break

        node_feats: list[list[float]] = [feature_map.get(tid, fallback_vec) for tid in neighbor_txids]
        edges: list[tuple[int, int]] = []
        if len(neighbor_txids) == 1:
            edges.append((0, 0))
        else:
            for i in range(1, len(neighbor_txids)):
                edges.append((i, 0))
                edges.append((0, i))
            # Also add peer edges if two neighbors share a graph edge
            id_to_idx = {f"tx:{tid}": i for i, tid in enumerate(neighbor_txids)}
            for i in range(1, len(neighbor_txids)):
                u = f"tx:{neighbor_txids[i]}"
                for j in range(i + 1, len(neighbor_txids)):
                    v = f"tx:{neighbor_txids[j]}"
                    if self.graph.has_edge(u, v) or self.graph.has_edge(v, u):
                        edges.append((id_to_idx[u], id_to_idx[v]))
                        edges.append((id_to_idx[v], id_to_idx[u]))
        return node_feats, edges
