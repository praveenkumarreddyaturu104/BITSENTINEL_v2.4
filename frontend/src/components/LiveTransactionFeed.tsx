import React, { useMemo, useState } from 'react';
import { Flag, CheckCircle2, Radio, Filter } from 'lucide-react';
import type { MempoolTransaction } from '../types/mempool';

type FeedTab = 'all' | 'alerts' | 'flagged' | 'dismissed';

interface LiveTransactionFeedProps {
  transactions: MempoolTransaction[];
  selectedTxid: string | null;
  onSelect: (tx: MempoolTransaction) => void;
  searchQuery: string;
  wsConnected: boolean;
}

function severityStyles(severity: string) {
  if (severity === 'HIGH') {
    return {
      pill: 'bg-red-500/15 text-red-300 border-red-500/40',
      bar: 'bg-gradient-to-r from-amber-500 to-red-500',
      dot: 'bg-red-500 alert-pulse-badge',
    };
  }
  if (severity === 'MEDIUM') {
    return {
      pill: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
      bar: 'bg-gradient-to-r from-cyan-500 to-amber-500',
      dot: 'bg-amber-400',
    };
  }
  return {
    pill: 'bg-cyan-500/10 text-cyan-300 border-cyan-500/30',
    bar: 'bg-cyan-500',
    dot: 'bg-cyan-400',
  };
}

function reasonTagColor(code: string): string {
  switch (code) {
    case 'Combined signal':
      return 'border-red-500/35 bg-red-500/10 text-red-200';
    case 'Graph anomaly':
      return 'border-fuchsia-500/35 bg-fuchsia-500/10 text-fuchsia-200';
    case 'Temporal anomaly':
      return 'border-amber-500/35 bg-amber-500/10 text-amber-200';
    case 'Feature anomaly':
      return 'border-orange-500/35 bg-orange-500/10 text-orange-200';
    default:
      return 'border-slate-700 bg-slate-800/70 text-slate-300';
  }
}

function formatTime(epochSec: number): string {
  const d = new Date(epochSec * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
}

export const LiveTransactionFeed: React.FC<LiveTransactionFeedProps> = ({
  transactions,
  selectedTxid,
  onSelect,
  searchQuery,
  wsConnected,
}) => {
  const [tab, setTab] = useState<FeedTab>('all');

  const counts = useMemo(
    () => ({
      all: transactions.length,
      alerts: transactions.filter((t) => t.severity === 'HIGH' || t.severity === 'MEDIUM').length,
      flagged: transactions.filter((t) => t.status === 'flagged').length,
      dismissed: transactions.filter((t) => t.status === 'dismissed').length,
    }),
    [transactions]
  );

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return transactions.filter((tx) => {
      if (tab === 'alerts' && tx.severity === 'LOW') return false;
      if (tab === 'flagged' && tx.status !== 'flagged') return false;
      if (tab === 'dismissed' && tx.status !== 'dismissed') return false;
      if (q) {
        const hay = [
          tx.txid,
          tx.primary_reason_code,
          ...tx.input_addresses,
          ...tx.output_addresses,
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [transactions, tab, searchQuery]);

  return (
    <aside className="flex h-full min-h-0 flex-col rounded-xl border border-[#1F2937] bg-[#111827] overflow-hidden">
      {/* Header */}
      <div className="shrink-0 border-b border-[#1F2937] px-3 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-cyan-400" />
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Live Tx &amp; Alert Feed
            </h2>
          </div>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wider border ${
              wsConnected
                ? 'border-cyan-500/30 bg-cyan-500/10 text-cyan-300'
                : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
            }`}
          >
            <Radio className={`h-2.5 w-2.5 ${wsConnected ? 'animate-pulse' : ''}`} />
            {wsConnected ? 'Live Stream' : 'Syncing'}
          </span>
        </div>

        {/* Filter Tabs */}
        <div className="mt-2 grid grid-cols-4 gap-1 rounded-lg bg-[#090D16] p-0.5 border border-[#1F2937]">
          {([
            ['all', 'All', counts.all],
            ['alerts', 'Alerts', counts.alerts],
            ['flagged', 'Flagged', counts.flagged],
            ['dismissed', 'Dismiss', counts.dismissed],
          ] as Array<[FeedTab, string, number]>).map(([key, label, count]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`rounded-md px-1.5 py-1 text-[10px] font-medium transition cursor-pointer flex items-center justify-center gap-1 ${
                tab === key
                  ? 'bg-[#1F2937] text-cyan-300 shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <span>{label}</span>
              <span className="font-mono text-[9px] opacity-75">{count}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Table Column Labels */}
      <div className="shrink-0 grid grid-cols-12 items-center border-b border-[#1F2937]/80 bg-[#0D1422] px-3 py-1.5 text-[9px] font-semibold uppercase tracking-wider text-slate-500">
        <span className="col-span-7">Tx / Reason Code</span>
        <span className="col-span-5 text-right">Risk Score</span>
      </div>

      {/* Scrollable Feed Rows */}
      <div className="min-h-0 flex-1 overflow-y-auto divide-y divide-[#1F2937]/70">
        {filtered.length === 0 ? (
          <div className="flex h-40 flex-col items-center justify-center px-4 text-center text-xs text-slate-500">
            <p>No transactions match the current filter.</p>
          </div>
        ) : (
          filtered.map((tx) => {
            const st = severityStyles(tx.severity);
            const isSelected = tx.txid === selectedTxid;
            return (
              <button
                key={tx.txid}
                type="button"
                onClick={() => onSelect(tx)}
                className={`w-full text-left px-3 py-2.5 transition cursor-pointer border-l-2 ${
                  isSelected
                    ? 'border-l-cyan-400 bg-cyan-500/10'
                    : 'border-l-transparent hover:bg-[#172133]'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className={`h-2 w-2 shrink-0 rounded-full ${st.dot}`} />
                      <span className="font-mono text-[11px] font-medium text-slate-100 truncate">
                        {tx.txid.slice(0, 8)}…{tx.txid.slice(-6)}
                      </span>
                      {tx.status === 'flagged' && (
                        <Flag className="h-3 w-3 shrink-0 text-red-400" aria-label="Flagged suspicious" />
                      )}
                      {tx.status === 'dismissed' && (
                        <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-400" aria-label="Dismissed" />
                      )}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[9.5px] text-slate-400 font-mono whitespace-nowrap overflow-hidden">
                      <span className="shrink-0">{tx.total_value_btc.toFixed(3)} BTC</span>
                      <span className="text-slate-600">•</span>
                      <span className="shrink-0">{tx.fee_rate_sat_vb.toFixed(0)} sat/vB</span>
                      <span className="text-slate-600">•</span>
                      <span className="truncate">{formatTime(tx.timestamp)}</span>
                    </div>
                  </div>

                  <div className="shrink-0 flex flex-col items-end gap-1">
                    <span
                      className={`inline-flex items-center rounded border px-1.5 py-0 text-[9px] font-semibold tracking-wider ${st.pill}`}
                    >
                      {tx.severity}
                    </span>
                    <span className="font-mono text-xs font-bold text-slate-100">
                      {tx.risk_score.toFixed(1)}
                    </span>
                  </div>
                </div>

                {/* Progress Bar + Reason Tag */}
                <div className="mt-2 flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#090D16]">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${st.bar}`}
                      style={{ width: `${Math.max(4, Math.min(100, tx.risk_score))}%` }}
                    />
                  </div>
                  <span
                    className={`shrink-0 rounded border px-1.5 py-0.5 text-[9px] font-medium whitespace-nowrap ${reasonTagColor(
                      tx.primary_reason_code
                    )}`}
                  >
                    {tx.primary_reason_code}
                  </span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
};
