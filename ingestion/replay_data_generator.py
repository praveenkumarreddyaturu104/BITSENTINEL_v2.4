"""Generate a deterministic, realistic Bitcoin mempool replay JSON dataset.

Produces normal consumer/exchange transactions plus controlled multi-hop forensic
patterns (CoinJoin/mixing clusters, high-velocity peel chains, extreme fee outliers,
and combined structural+feature+temporal anomalies) so offline demos and tests
stream rich multi-hop graphs immediately on startup.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _det_txid(seed_label: str) -> str:
    return hashlib.sha256(seed_label.encode("utf-8")).hexdigest()


def _det_addr(seed_label: str, prefix: str = "bc1q") -> str:
    digest = hashlib.sha256(seed_label.encode("utf-8")).digest()
    body = "".join(BECH32_CHARSET[b % len(BECH32_CHARSET)] for b in digest[:38])
    if prefix == "bc1p":
        return "bc1p" + "".join(BECH32_CHARSET[(b ^ 0x5A) % len(BECH32_CHARSET)] for b in digest[:58])[:58]
    if prefix == "3":
        alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
        return "3" + "".join(alphabet[b % len(alphabet)] for b in digest[:33])
    return f"{prefix}{body}"


def _make_tx(
    txid: str,
    inputs: list[tuple[str, int, str, int]],
    outputs: list[tuple[str, int]],
    fee: int,
    vsize: int,
    timestamp_offset: float,
    scenario: str,
    script_type: str = "v0_p2wpkh",
    label_hint: str = "normal",
    description: str = "",
) -> dict[str, Any]:
    vin = [
        {
            "txid": prev_txid,
            "vout": prev_vout,
            "is_coinbase": False,
            "sequence": 4294967293,
            "prevout": {
                "scriptpubkey_address": addr,
                "scriptpubkey_type": script_type,
                "value": val,
            },
        }
        for prev_txid, prev_vout, addr, val in inputs
    ]
    vout = [
        {
            "scriptpubkey_address": addr,
            "scriptpubkey_type": script_type,
            "value": val,
        }
        for addr, val in outputs
    ]
    return {
        "txid": txid,
        "version": 2,
        "locktime": 0,
        "size": int(vsize * 1.35),
        "weight": vsize * 4,
        "vsize": vsize,
        "fee": fee,
        "timestamp_offset": round(timestamp_offset, 3),
        "scenario": scenario,
        "label_hint": label_hint,
        "description": description,
        "vin": vin,
        "vout": vout,
        "status": {"confirmed": False, "block_height": None, "block_hash": None, "block_time": None},
    }


def generate_replay_dataset(seed: int = 42, count: int = 120) -> list[dict[str, Any]]:
    """Build an ordered, deterministic sequence of realistic mempool transactions."""
    rng = random.Random(seed)
    txs: list[dict[str, Any]] = []
    t = 0.0

    # Shared pools for realistic graph connectivity
    exchange_hot = [_det_addr(f"exchange_hot_{i}", "bc1q") for i in range(6)]
    merchant_addrs = [_det_addr(f"merchant_{i}", "3") for i in range(12)]
    user_addrs = [_det_addr(f"user_{i}", "bc1q") for i in range(40)]
    taproot_addrs = [_det_addr(f"tap_{i}", "bc1p") for i in range(12)]

    # Keep track of spendable outputs to form real multi-hop unconfirmed chains
    recent_utxos: list[tuple[str, int, str, int]] = [
        (_det_txid(f"seed_utxo_{i}"), 0, user_addrs[i % len(user_addrs)], rng.randint(250_000, 12_000_000))
        for i in range(25)
    ]

    # 1. Baseline normal transactions (first batch to warm up graph + temporal window)
    for i in range(18):
        t += rng.uniform(1.8, 4.5)
        inp = recent_utxos[i % len(recent_utxos)]
        spend_val = inp[3]
        fee_rate = rng.uniform(8.0, 24.0)
        vsize = rng.randint(140, 240)
        fee = max(1200, int(fee_rate * vsize))
        pay_val = max(25_000, int((spend_val - fee) * rng.uniform(0.35, 0.85)))
        chg_val = max(10_000, spend_val - fee - pay_val)
        dst = rng.choice(merchant_addrs + user_addrs[:15])
        chg = _det_addr(f"change_norm_{i}", "bc1q")
        txid = _det_txid(f"norm_{i}")
        txs.append(
            _make_tx(
                txid=txid,
                inputs=[inp],
                outputs=[(dst, pay_val), (chg, chg_val)],
                fee=fee,
                vsize=vsize,
                timestamp_offset=t,
                scenario="normal",
                label_hint="normal",
                description="Standard SegWit payment with single change output.",
            )
        )
        recent_utxos.append((txid, 1, chg, chg_val))

    # 2. Mixing / CoinJoin-like multi-input equal-output cluster (Graph anomaly)
    mix_seed_tx = _det_txid("mix_hub_root")
    mix_inputs = [(_det_txid(f"mix_prev_{i}"), i % 2, _det_addr(f"mix_in_{i}"), 5_000_000 + rng.randint(15_000, 80_000)) for i in range(8)]
    mix_denom = 4_950_000
    mix_outputs = [(_det_addr(f"mix_out_{i}", "bc1q"), mix_denom) for i in range(8)]
    mix_outputs.append((_det_addr("mix_change_residual"), 360_000))
    t += 1.4
    txs.append(
        _make_tx(
            txid=mix_seed_tx,
            inputs=mix_inputs,
            outputs=mix_outputs,
            fee=42_000,
            vsize=1180,
            timestamp_offset=t,
            scenario="mixing_cluster",
            label_hint="high",
            description="Multi-party equal-output structure resembling collaborative mixing.",
        )
    )
    # 2-hop downstream fan-out from mixing outputs
    for hop in range(3):
        t += rng.uniform(0.35, 0.9)
        src_addr = mix_outputs[hop][0]
        src_val = mix_outputs[hop][1]
        hop_txid = _det_txid(f"mix_hop_{hop}")
        out_a = _det_addr(f"mix_stage2_a_{hop}")
        out_b = _det_addr(f"mix_stage2_b_{hop}")
        fee = 8_500 + hop * 1200
        txs.append(
            _make_tx(
                txid=hop_txid,
                inputs=[(mix_seed_tx, hop, src_addr, src_val)],
                outputs=[(out_a, 2_450_000), (out_b, src_val - 2_450_000 - fee)],
                fee=fee,
                vsize=260,
                timestamp_offset=t,
                scenario="mixing_cluster",
                label_hint="medium" if hop > 0 else "high",
                description="Secondary unconfirmed hop dispersing equal-denomination output.",
            )
        )

    # 3. High-fee outlier / whale consolidation (Feature anomaly)
    whale_in = [
        (_det_txid(f"whale_prev_{i}"), 0, _det_addr(f"whale_src_{i}", "bc1p"), 185_000_000 + i * 22_000_000)
        for i in range(4)
    ]
    t += 2.1
    whale_txid = _det_txid("whale_fee_outlier_1")
    whale_total = sum(v for _, _, _, v in whale_in)
    whale_fee = 2_450_000  # Extreme urgency fee (~450+ sat/vB)
    txs.append(
        _make_tx(
            txid=whale_txid,
            inputs=whale_in,
            outputs=[
                (_det_addr("whale_vault_1", "bc1p"), int((whale_total - whale_fee) * 0.92)),
                (_det_addr("whale_change_1", "bc1p"), whale_total - whale_fee - int((whale_total - whale_fee) * 0.92)),
            ],
            fee=whale_fee,
            vsize=510,
            timestamp_offset=t,
            scenario="fee_outlier",
            script_type="v1_p2tr",
            label_hint="high",
            description="High-value Taproot transfer with extreme priority fee rate (>400 sat/vB).",
        )
    )

    # 4. Rapid Peel Chain (Temporal burst + depth chain anomaly)
    peel_addr = _det_addr("peel_origin_0")
    peel_prev_tx = _det_txid("peel_seed")
    peel_balance = 68_000_000
    for step in range(9):
        t += rng.uniform(0.08, 0.24)  # Rapid-fire sub-second inter-arrival
        fee = 68_000 + step * 3500
        peel_off = rng.randint(4_200_000, 6_800_000)
        next_bal = peel_balance - peel_off - fee
        next_addr = _det_addr(f"peel_hop_{step + 1}")
        peel_dest = _det_addr(f"peel_cashout_{step}", "3")
        txid = _det_txid(f"peel_tx_{step}")
        txs.append(
            _make_tx(
                txid=txid,
                inputs=[(peel_prev_tx, 0, peel_addr, peel_balance)],
                outputs=[(next_addr, next_bal), (peel_dest, peel_off)],
                fee=fee,
                vsize=192,
                timestamp_offset=t,
                scenario="peel_chain" if step < 6 else "combined_threat",
                label_hint="medium" if step < 4 else "high",
                description=f"Peel chain hop #{step + 1} with sub-second broadcast interval.",
            )
        )
        peel_prev_tx = txid
        peel_addr = next_addr
        peel_balance = next_bal

    # 5. Exchange batch payout (moderate size, normal/benign reference)
    for b in range(2):
        t += rng.uniform(2.0, 3.8)
        ex_in = [(_det_txid(f"ex_prev_{b}_{i}"), 0, exchange_hot[i % len(exchange_hot)], 15_000_000) for i in range(2)]
        ex_out = [(_det_addr(f"ex_user_{b}_{i}"), rng.randint(900_000, 3_200_000)) for i in range(7)]
        total_out = sum(v for _, v in ex_out)
        ex_out.append((exchange_hot[b], 30_000_000 - total_out - 21_000))
        txs.append(
            _make_tx(
                txid=_det_txid(f"ex_batch_{b}"),
                inputs=ex_in,
                outputs=ex_out,
                fee=21_000,
                vsize=590,
                timestamp_offset=t,
                scenario="normal",
                label_hint="normal",
                description="Routine exchange batched withdrawal payout.",
            )
        )

    # 6. Combined Threat Cluster (high degree + extreme fee + rapid burst + fan-out)
    hub_addr = _det_addr("threat_hub_origin")
    hub_inputs = [
        (_det_txid(f"th_prev_{i}"), i % 3, _det_addr(f"th_in_{i}"), 32_000_000 + i * 1_500_000)
        for i in range(6)
    ]
    t += 0.14
    hub_txid = _det_txid("combined_threat_hub")
    hub_total = sum(v for _, _, _, v in hub_inputs)
    hub_fee = 1_850_000
    hub_out_val = (hub_total - hub_fee) // 6
    hub_outputs = [(_det_addr(f"th_spoke_{i}"), hub_out_val) for i in range(5)]
    hub_outputs.append((hub_addr, hub_total - hub_fee - hub_out_val * 5))
    txs.append(
        _make_tx(
            txid=hub_txid,
            inputs=hub_inputs,
            outputs=hub_outputs,
            fee=hub_fee,
            vsize=760,
            timestamp_offset=t,
            scenario="combined_threat",
            label_hint="high",
            description="Coordinated high-value fan-in/fan-out burst with urgent fee premium.",
        )
    )
    for s in range(5):
        t += rng.uniform(0.07, 0.18)
        spoke_txid = _det_txid(f"combined_spoke_{s}")
        spoke_addr = hub_outputs[s][0]
        spoke_val = hub_outputs[s][1]
        txs.append(
            _make_tx(
                txid=spoke_txid,
                inputs=[(hub_txid, s, spoke_addr, spoke_val)],
                outputs=[
                    (_det_addr(f"th_exit_{s}_a", "bc1p"), int(spoke_val * 0.48)),
                    (_det_addr(f"th_exit_{s}_b", "bc1q"), spoke_val - int(spoke_val * 0.48) - 185_000),
                ],
                fee=185_000,
                vsize=220,
                timestamp_offset=t,
                scenario="combined_threat",
                label_hint="high",
                description="Rapid downstream dispersal from combined high-risk hub transaction.",
            )
        )

    # 7. Fill remaining entries up to `count` mostly with realistic normal traffic
    # (~85% baseline normal, sparse anomalies so dashboards aren't noisy).
    idx = 0
    while len(txs) < count:
        t += rng.uniform(1.4, 4.2)
        roll = rng.random()
        if roll < 0.04:
            # Occasional short burst velocity sequence with realistic fees (20-55 sat/vB)
            base_addr = _det_addr(f"burst_src_{idx}")
            prev = _det_txid(f"burst_prev_{idx}")
            bal = rng.randint(15_000_000, 35_000_000)
            for k in range(2):
                t += 0.12
                nxt = _det_addr(f"burst_dst_{idx}_{k}")
                cur_tx = _det_txid(f"burst_tx_{idx}_{k}")
                fee = int(rng.uniform(22.0, 58.0) * 185)
                txs.append(
                    _make_tx(
                        txid=cur_tx,
                        inputs=[(prev, 0, base_addr, bal)],
                        outputs=[(nxt, int((bal - fee) * 0.82)), (_det_addr(f"burst_chg_{idx}_{k}"), (bal - fee) - int((bal - fee) * 0.82))],
                        fee=fee,
                        vsize=185,
                        timestamp_offset=t,
                        scenario="burst_velocity",
                        label_hint="medium",
                        description="Elevated short-window broadcast velocity sequence.",
                    )
                )
                prev, base_addr, bal = cur_tx, nxt, int((bal - fee) * 0.82)
                if len(txs) >= count:
                    break
        elif roll < 0.06:
            # Rare extreme fee sweep outlier
            inp = recent_utxos[idx % len(recent_utxos)]
            val = rng.randint(48_000_000, 125_000_000)
            vsize = 240
            fee = int(rng.uniform(360.0, 540.0) * vsize)
            txs.append(
                _make_tx(
                    txid=_det_txid(f"outlier_fill_{idx}"),
                    inputs=[(inp[0], inp[1], inp[2], val)],
                    outputs=[(_det_addr(f"outlier_out_{idx}", "bc1p"), val - fee)],
                    fee=fee,
                    vsize=vsize,
                    timestamp_offset=t,
                    scenario="fee_outlier",
                    script_type="v1_p2tr",
                    label_hint="medium",
                    description="Elevated fee-rate single-output consolidation.",
                )
            )
        else:
            inp = recent_utxos[rng.randrange(len(recent_utxos))]
            val = rng.randint(150_000, 11_000_000)
            vsize = rng.randint(135, 310)
            fee = int(rng.uniform(7.0, 42.0) * vsize)
            pay = int((val - fee) * rng.uniform(0.35, 0.9))
            chg = max(5_000, val - fee - pay)
            txid = _det_txid(f"bg_norm_{idx}")
            dst = rng.choice(merchant_addrs + user_addrs + taproot_addrs)
            chg_addr = rng.choice(user_addrs)
            txs.append(
                _make_tx(
                    txid=txid,
                    inputs=[(_det_txid(f"bg_prev_{idx}"), 0, inp[2], val)],
                    outputs=[(dst, pay), (chg_addr, chg)],
                    fee=fee,
                    vsize=vsize,
                    timestamp_offset=t,
                    scenario="normal",
                    label_hint="normal",
                    description="Routine peer-to-peer unconfirmed transaction.",
                )
            )
            recent_utxos.append((txid, 1, chg_addr, chg))
        idx += 1

    return txs[:count]


def write_replay_dataset(output_path: str | Path | None = None, seed: int = 42, count: int = 120) -> Path:
    path = Path(output_path) if output_path else Path(__file__).parent / "data" / "replay_mempool.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = generate_replay_dataset(seed=seed, count=count)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    out = write_replay_dataset()
    print(f"Wrote deterministic replay dataset to {out}")
