import React, { useState } from 'react';
import {
  BrainCircuit,
  Copy,
  Check,
  Download,
  Flag,
  ShieldAlert,
  Sparkles,
  Timer,
  XCircle,
  Info,
} from 'lucide-react';
import type { MempoolTransaction } from '../types/mempool';
import { evidenceDownloadUrl } from '../api/client';

interface XaiDrawerProps {
  transaction: MempoolTransaction | null;
  onAction: (action: 'flag_suspicious' | 'dismiss_false_positive' | 'reopen', note: string) => void;
  actionPending: boolean;
}

export const XaiDrawer: React.FC<XaiDrawerProps> = ({
  transaction,
  onAction,
  actionPending,
}) => {
  const [copied, setCopied] = useState(false);

  if (!transaction) {
    return (
      <aside className="flex h-full min-h-0 flex-col items-center justify-center rounded-xl border border-[#1F2937] bg-[#111827] p-6 text-center text-xs text-slate-500">
        <BrainCircuit className="mb-2 h-7 w-7 text-slate-600" />
        <p>Select any transaction to inspect multi-view AI scores, SHAP attributions, and investigator workflow.</p>
      </aside>
    );
  }

  const sevColor =
    transaction.severity === 'HIGH'
      ? { text: 'text-red-300', border: 'border-red-500/40', bg: 'bg-red-500/15', stroke: '#EF4444' }
      : transaction.severity === 'MEDIUM'
      ? { text: 'text-amber-300', border: 'border-amber-500/40', bg: 'bg-amber-500/15', stroke: '#F59E0B' }
      : { text: 'text-cyan-300', border: 'border-cyan-500/35', bg: 'bg-cyan-500/10', stroke: '#06B6D4' };

  const copyTxid = async () => {
    try {
      await navigator.clipboard.writeText(transaction.txid);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      // ignore clipboard errors
    }
  };

  const shapItems = transaction.shap_contributions ?? [];
  const maxAbsShap = Math.max(
    1,
    ...shapItems.map((item) => Math.abs(item.contribution))
  );

  const series = transaction.temporal_series?.length
    ? transaction.temporal_series
    : [0.8, 1.0, 0.9, 1.1, 0.9, 1.0];

  return (
    <aside className="flex h-full min-h-0 flex-col rounded-xl border border-[#1F2937] bg-[#111827] overflow-hidden">
      {/* Header */}
      <div className="shrink-0 flex items-center justify-between border-b border-[#1F2937] bg-[#0D1422] px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <BrainCircuit className="h-3.5 w-3.5 text-cyan-400" />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            XAI &amp; Investigator Panel
          </h2>
        </div>
        <span
          className={`rounded border px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider ${
            transaction.status === 'flagged'
              ? 'border-red-500/40 bg-red-500/15 text-red-300'
              : transaction.status === 'dismissed'
              ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
              : 'border-slate-700 bg-slate-800 text-slate-300'
          }`}
        >
          {transaction.status}
        </span>
      </div>

      {/* Scrollable Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-2.5 space-y-2">
        {/* Tx Summary & Composite Risk */}
        <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="text-[8.5px] uppercase tracking-wider text-slate-500">Transaction ID</div>
              <div className="mt-0.5 flex items-center gap-1">
                <span
                  className="font-mono text-[10.5px] font-semibold text-slate-100 truncate"
                  data-testid="xai-selected-txid"
                >
                  {transaction.txid.slice(0, 10)}…{transaction.txid.slice(-8)}
                </span>
                <button
                  type="button"
                  onClick={copyTxid}
                  className="text-slate-400 hover:text-cyan-300 cursor-pointer shrink-0"
                  title="Copy full txid"
                >
                  {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                </button>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                <span
                  className={`inline-flex items-center gap-1 rounded border px-1.5 py-0 text-[8.5px] font-semibold ${sevColor.border} ${sevColor.bg} ${sevColor.text}`}
                >
                  {transaction.severity === 'HIGH' && (
                    <span className="h-1.5 w-1.5 rounded-full bg-red-500 alert-pulse-badge" />
                  )}
                  {transaction.severity} RISK
                </span>
                <span className="rounded border border-slate-700 bg-slate-800/80 px-1.5 py-0 text-[8.5px] font-mono text-slate-300">
                  {transaction.latency_ms.toFixed(0)} ms
                </span>
              </div>
            </div>

            {/* Composite Score Ring */}
            <div className="relative h-12 w-12 shrink-0">
              <svg viewBox="0 0 44 44" className="h-full w-full -rotate-90">
                <circle cx="22" cy="22" r="18" fill="none" stroke="#1F2937" strokeWidth="4" />
                <circle
                  cx="22"
                  cy="22"
                  r="18"
                  fill="none"
                  stroke={sevColor.stroke}
                  strokeWidth="4"
                  strokeLinecap="round"
                  strokeDasharray={`${(transaction.risk_score / 100) * 113.1} 113.1`}
                />
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center leading-none">
                <span className={`font-mono text-xs font-bold ${sevColor.text}`}>
                  {Math.round(transaction.risk_score)}
                </span>
                <span className="text-[7.5px] text-slate-500">/100</span>
              </div>
            </div>
          </div>

          <div className="mt-2 grid grid-cols-4 gap-1 border-t border-[#1F2937] pt-1.5 text-[9.5px]">
            <MiniStat label="Value" value={`${transaction.total_value_btc.toFixed(2)} BTC`} />
            <MiniStat label="Fee Rate" value={`${transaction.fee_rate_sat_vb.toFixed(0)} s/vB`} />
            <MiniStat label="In/Out" value={`${transaction.vin_count}/${transaction.vout_count}`} />
            <MiniStat label="vSize" value={`${transaction.vsize_vb} vB`} />
          </div>
        </div>

        {/* Plain-Language Explanation */}
        <div className={`rounded-lg border-l-2 border ${sevColor.border} bg-[#0B111E] p-2.5`}>
          <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-wider text-slate-300">
            <Sparkles className="h-3 w-3 text-cyan-400" />
            Plain-Language Rationale
          </div>
          <p className="mt-1 text-[10.5px] leading-snug text-slate-200" data-testid="xai-explanation">
            {transaction.explanation}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {transaction.reason_codes.map((rc) => (
              <span
                key={rc.code}
                title={rc.detail}
                className={`rounded border px-1.5 py-0 text-[8.5px] font-medium ${sevColor.border} ${sevColor.bg} ${sevColor.text}`}
              >
                {rc.code}
              </span>
            ))}
          </div>
          <div className="mt-1.5 flex items-start gap-1 text-[8.5px] leading-tight text-slate-400">
            <Info className="mt-0.5 h-2.5 w-2.5 shrink-0 text-slate-500" />
            <span>{transaction.advisory_notice}</span>
          </div>
        </div>

        {/* Individual Model Breakdown */}
        <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-2.5">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[9.5px] font-semibold uppercase tracking-wider text-slate-300">
              Multi-View AI Breakdown
            </span>
            <span className="font-mono text-[8.5px] text-slate-500">42 / 30 / 28%</span>
          </div>
          <div className="space-y-1.5">
            <ModelBar
              name="GraphSAGE"
              role="Graph"
              score={transaction.model_scores.graphsage}
            />
            <ModelBar
              name="Isolation Forest"
              role="Feature"
              score={transaction.model_scores.isolation_forest}
            />
            <ModelBar
              name="LSTM"
              role="Temporal"
              score={transaction.model_scores.lstm}
            />
          </div>
        </div>

        {/* SHAP Feature Contribution Chart */}
        <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-2.5">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[9.5px] font-semibold uppercase tracking-wider text-slate-300">
              SHAP Feature Contributions
            </span>
            <div className="flex items-center gap-1.5 text-[8.5px]">
              <span className="text-cyan-400">← Normal</span>
              <span className="text-red-400">Risk →</span>
            </div>
          </div>
          <div className="space-y-1">
            {shapItems.map((item) => {
              const pct = Math.min(100, (Math.abs(item.contribution) / maxAbsShap) * 100);
              const isRisk = item.contribution >= 0;
              return (
                <div key={item.feature} className="space-y-0.5">
                  <div className="flex items-center justify-between text-[9.5px]">
                    <span className="text-slate-300 truncate pr-2" title={`${item.label} (z=${item.z_score})`}>
                      {item.label}
                    </span>
                    <span className={`font-mono text-[9.5px] shrink-0 ${isRisk ? 'text-red-300' : 'text-cyan-300'}`}>
                      {isRisk ? '+' : ''}
                      {item.contribution.toFixed(1)}
                    </span>
                  </div>
                  <div className="relative flex h-1.5 w-full items-center rounded-sm bg-[#111827]">
                    <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-700" />
                    {isRisk ? (
                      <div
                        className="absolute left-1/2 h-full rounded-r-sm bg-gradient-to-r from-amber-500/80 to-red-500"
                        style={{ width: `${pct * 0.49}%` }}
                      />
                    ) : (
                      <div
                        className="absolute right-1/2 h-full rounded-l-sm bg-gradient-to-l from-cyan-500/70 to-sky-400"
                        style={{ width: `${pct * 0.49}%` }}
                      />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Temporal Burst Sparkline */}
        <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-3">
          <div className="mb-1.5 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
              <Timer className="h-3.5 w-3.5 text-amber-400" />
              Temporal Burst Intensity
            </span>
            <span className="font-mono text-[10px] text-slate-400">
              {(transaction.features.inter_arrival_sec ?? 0).toFixed(2)}s Δt
            </span>
          </div>
          <BurstSparkline
            values={series}
            highAlert={transaction.model_scores.lstm >= 62}
          />
          <div className="mt-1 flex items-center justify-between text-[9px] font-mono text-slate-500">
            <span>Burst idx: {(transaction.features.burst_intensity ?? 0).toFixed(2)}</span>
            <span>Velocity: {(transaction.features.value_velocity_btc_min ?? 0).toFixed(2)} BTC/m</span>
          </div>
        </div>

        {/* Audit Trail */}
        {transaction.analyst_notes && transaction.analyst_notes.length > 0 && (
          <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-2.5">
            <div className="text-[9px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
              Investigator Audit Log
            </div>
            <div className="space-y-1">
              {transaction.analyst_notes.slice(0, 3).map((entry, idx) => (
                <div key={idx} className="flex items-center justify-between text-[10px] text-slate-300 font-mono">
                  <span className={entry.status === 'flagged' ? 'text-red-300' : 'text-emerald-300'}>
                    {entry.action}
                  </span>
                  <span className="text-slate-500">
                    {new Date(entry.recorded_at * 1000).toLocaleTimeString([], { hour12: false })}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Analyst Action Footer */}
      <div className="shrink-0 border-t border-[#1F2937] bg-[#0D1422] p-2.5 space-y-1.5">
        <button
          type="button"
          disabled={actionPending}
          onClick={() => onAction('flag_suspicious', 'Escalated for human review.')}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-red-500/50 bg-red-500/15 px-2.5 py-1.5 text-[10.5px] font-semibold text-red-200 transition hover:bg-red-500/25 disabled:opacity-50 cursor-pointer whitespace-nowrap"
        >
          <Flag className="h-3 w-3 shrink-0" />
          Flag Suspicious
        </button>
        <div className="grid grid-cols-2 gap-1.5">
          <button
            type="button"
            disabled={actionPending}
            onClick={() => onAction('dismiss_false_positive', 'Marked as benign / false positive.')}
            className="inline-flex items-center justify-center gap-1 rounded-md border border-[#334155] bg-[#111827] px-2 py-1.5 text-[10px] font-semibold text-slate-200 transition hover:border-amber-500/40 hover:text-amber-200 disabled:opacity-50 cursor-pointer whitespace-nowrap"
          >
            <XCircle className="h-3 w-3 shrink-0" />
            Dismiss False Positive
          </button>
          <a
            href={evidenceDownloadUrl(transaction.txid)}
            download={`evidence-${transaction.txid.slice(0, 12)}.json`}
            className="inline-flex items-center justify-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/10 px-2 py-1.5 text-[10px] font-semibold text-cyan-200 transition hover:bg-cyan-500/20 whitespace-nowrap"
          >
            <Download className="h-3 w-3 shrink-0" />
            Export Evidence JSON
          </a>
        </div>
        {transaction.severity === 'HIGH' && transaction.status === 'open' && (
          <div className="flex items-center justify-center gap-1 text-[9px] text-amber-300/90">
            <ShieldAlert className="h-3 w-3" />
            Pending analyst triage decision
          </div>
        )}
      </div>
    </aside>
  );
};

const MiniStat: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="min-w-0">
    <div className="text-[8.5px] uppercase tracking-wider text-slate-500">{label}</div>
    <div className="font-mono text-[10px] font-medium text-slate-200 truncate">{value}</div>
  </div>
);

const ModelBar: React.FC<{ name: string; role: string; score: number }> = ({ name, role, score }) => {
  const color =
    score >= 72
      ? 'bg-gradient-to-r from-amber-500 to-red-500'
      : score >= 50
      ? 'bg-gradient-to-r from-cyan-500 to-amber-500'
      : 'bg-cyan-500';
  const textColor = score >= 72 ? 'text-red-300' : score >= 50 ? 'text-amber-300' : 'text-cyan-300';

  return (
    <div>
      <div className="flex items-center justify-between text-[10px]">
        <div>
          <span className="font-semibold text-slate-100">{name}</span>
          <span className="ml-1.5 text-[9px] text-slate-500">{role}</span>
        </div>
        <span className={`font-mono font-semibold ${textColor}`}>{score.toFixed(1)}</span>
      </div>
      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[#111827]">
        <div
          className={`h-full rounded-full transition-all duration-300 ${color}`}
          style={{ width: `${Math.max(3, Math.min(100, score))}%` }}
        />
      </div>
    </div>
  );
};

const BurstSparkline: React.FC<{ values: number[]; highAlert: boolean }> = ({ values, highAlert }) => {
  const w = 280;
  const h = 54;
  const pad = 4;
  const maxVal = Math.max(2.0, ...values);
  const minVal = 0;

  const pts = values.map((v, i) => {
    const x = pad + (i / Math.max(1, values.length - 1)) * (w - pad * 2);
    const norm = (v - minVal) / Math.max(0.01, maxVal - minVal);
    const y = h - pad - norm * (h - pad * 2);
    return [x, y] as const;
  });

  const linePath = pts.map(([x, y], i) => `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L ${pts[pts.length - 1][0].toFixed(1)} ${h - pad} L ${pts[0][0].toFixed(1)} ${h - pad} Z`;
  const stroke = highAlert ? '#EF4444' : '#06B6D4';
  const gradId = highAlert ? 'burstGradRed' : 'burstGradCyan';

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-14 w-full overflow-visible">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={stroke} stopOpacity="0.38" />
          <stop offset="100%" stopColor={stroke} stopOpacity="0.02" />
        </linearGradient>
      </defs>
      <path d={areaPath} fill={`url(#${gradId})`} />
      <path d={linePath} fill="none" stroke={stroke} strokeWidth="1.8" strokeLinejoin="round" />
      <circle
        cx={pts[pts.length - 1][0]}
        cy={pts[pts.length - 1][1]}
        r="3"
        fill={stroke}
      />
    </svg>
  );
};
