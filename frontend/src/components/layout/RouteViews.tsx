import React from 'react';
import {
  Activity,
  CheckCircle2,
  Cpu,
  FileCode2,
  Flag,
  History,
  Lock,
  Settings,
  ShieldCheck,
} from 'lucide-react';
import type { AuthUser, MempoolTransaction, Telemetry } from '../../types/mempool';

export const XaiReasonsSummary: React.FC<{
  transactions: MempoolTransaction[];
  onFilterReason: (reason: string) => void;
}> = ({ transactions, onFilterReason }) => {
  const counts = transactions.reduce<Record<string, number>>((acc, tx) => {
    const key = tx.primary_reason_code || 'Normal flow';
    acc[key] = (acc[key] ?? 0) + 1;
    return acc;
  }, {});

  const cards = [
    { code: 'Combined signal', color: 'border-red-500/35 bg-red-500/10 text-red-200' },
    { code: 'Graph anomaly', color: 'border-fuchsia-500/35 bg-fuchsia-500/10 text-fuchsia-200' },
    { code: 'Temporal anomaly', color: 'border-amber-500/35 bg-amber-500/10 text-amber-200' },
    { code: 'Feature anomaly', color: 'border-orange-500/35 bg-orange-500/10 text-orange-200' },
    { code: 'Normal flow', color: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-200' },
  ];

  return (
    <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-3">
      <div className="mb-2 flex items-center gap-2">
        <FileCode2 className="h-4 w-4 text-cyan-400" />
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          XAI Reason Code Distribution
        </h2>
        <span className="ml-auto font-mono text-[10px] text-slate-500">
          Click any code to filter feed
        </span>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
        {cards.map((card) => (
          <button
            key={card.code}
            type="button"
            onClick={() => onFilterReason(card.code === 'Normal flow' ? '' : card.code)}
            className={`flex items-center justify-between rounded-lg border px-3 py-2 text-left transition hover:brightness-110 cursor-pointer ${card.color}`}
          >
            <span className="truncate text-xs font-medium pr-2">{card.code}</span>
            <span className="font-mono text-sm font-bold tabular-nums">
              {counts[card.code] ?? 0}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
};

export const ModelTelemetryView: React.FC<{ telemetry: Telemetry | null }> = ({ telemetry }) => {
  const models = telemetry?.model_metrics ?? {};
  const entries = Object.entries(models);

  return (
    <div className="space-y-3 p-3">
      <div className="app-bg-hex rounded-xl border border-[#1F2937] p-4">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-100">
            Multi-View AI Pipeline Telemetry
          </h2>
          <span className="ml-auto rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] text-cyan-300">
            Weights: 42% GraphSAGE / 30% IForest / 28% LSTM
          </span>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <MetricCard
            label="Avg Pipeline Latency"
            value={telemetry ? `${telemetry.avg_latency_ms.toFixed(1)} ms` : '—'}
            accent="text-emerald-300"
          />
          <MetricCard
            label="P95 Latency"
            value={telemetry ? `${telemetry.p95_latency_ms.toFixed(1)} ms` : '—'}
            accent="text-cyan-300"
          />
          <MetricCard
            label="Under 1s SLA"
            value={telemetry ? `${telemetry.under_1s_ratio.toFixed(1)}%` : '—'}
            accent="text-emerald-300"
          />
          <MetricCard
            label="Total Scored Txs"
            value={telemetry ? String(telemetry.total_scored) : '0'}
            accent="text-slate-100"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {entries.map(([name, m]) => (
          <div
            key={name}
            className="rounded-xl border border-[#1F2937] bg-[#111827] p-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold capitalize text-slate-100">
                {name.replace('_', ' ')}
              </h3>
              <span className="font-mono text-[11px] text-cyan-300">
                AUC {m.roc_auc.toFixed(4)}
              </span>
            </div>
            <div className="mt-3 grid grid-cols-4 gap-2 text-center">
              <MiniMetric label="Precision" value={m.precision.toFixed(3)} />
              <MiniMetric label="Recall" value={m.recall.toFixed(3)} />
              <MiniMetric label="F1" value={m.f1.toFixed(3)} />
              <MiniMetric label="FPR" value={m.false_positive_rate.toFixed(4)} />
            </div>
          </div>
        ))}
        {entries.length === 0 && (
          <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-6 text-xs text-slate-400">
            Waiting for model evaluation metrics from `/api/telemetry`…
          </div>
        )}
      </div>

      <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
          <Activity className="h-4 w-4 text-amber-400" />
          Rolling Risk Score Drift Monitor
        </div>
        <div className="mt-3 grid grid-cols-3 gap-3">
          <MetricCard
            label="Mean Risk"
            value={telemetry?.drift ? telemetry.drift.mean_risk.toFixed(2) : '—'}
            accent="text-cyan-300"
          />
          <MetricCard
            label="Std Deviation"
            value={telemetry?.drift ? telemetry.drift.std_risk.toFixed(2) : '—'}
            accent="text-amber-300"
          />
          <MetricCard
            label="Window Samples"
            value={telemetry?.drift ? String(telemetry.drift.samples) : '0'}
            accent="text-slate-100"
          />
        </div>
      </div>
    </div>
  );
};

export const CaseHistoryView: React.FC<{
  transactions: MempoolTransaction[];
  onSelectTx: (tx: MempoolTransaction) => void;
}> = ({ transactions, onSelectTx }) => {
  const reviewed = transactions.filter(
    (tx) => tx.status === 'flagged' || tx.status === 'dismissed' || (tx.analyst_notes?.length ?? 0) > 0
  );

  return (
    <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-4 h-full overflow-y-auto">
      <div className="mb-3 flex items-center gap-2">
        <History className="h-4 w-4 text-cyan-400" />
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-100">
          Case History &amp; Investigator Decisions
        </h2>
        <span className="ml-auto font-mono text-xs text-slate-400">
          {reviewed.length} reviewed
        </span>
      </div>

      {reviewed.length === 0 ? (
        <div className="rounded-lg border border-dashed border-[#334155] bg-[#0B111E] p-8 text-center text-xs text-slate-400">
          No transactions have been flagged or dismissed yet. Use <span className="text-red-300">Flag Suspicious</span> or{' '}
          <span className="text-amber-300">Dismiss False Positive</span> in the XAI panel to populate the HITL audit trail.
        </div>
      ) : (
        <div className="space-y-2">
          {reviewed.map((tx) => (
            <button
              key={tx.txid}
              type="button"
              onClick={() => onSelectTx(tx)}
              className="flex w-full items-center justify-between gap-3 rounded-lg border border-[#1F2937] bg-[#0B111E] px-3 py-2.5 text-left transition hover:border-cyan-500/40 cursor-pointer"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  {tx.status === 'flagged' ? (
                    <Flag className="h-3.5 w-3.5 text-red-400 shrink-0" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                  )}
                  <span className="truncate font-mono text-xs font-semibold text-slate-100">
                    {tx.txid.slice(0, 14)}…{tx.txid.slice(-10)}
                  </span>
                </div>
                <p className="mt-1 truncate text-[11px] text-slate-400">
                  {tx.analyst_notes?.[0]?.note || tx.primary_reason_code}
                  {tx.analyst_notes?.[0]?.analyst ? ` • by ${tx.analyst_notes[0].analyst}` : ''}
                </p>
              </div>
              <div className="shrink-0 text-right">
                <span
                  className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                    tx.status === 'flagged'
                      ? 'border-red-500/40 bg-red-500/15 text-red-300'
                      : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  }`}
                >
                  {tx.status}
                </span>
                <div className="mt-1 font-mono text-xs font-semibold text-slate-200">
                  {tx.risk_score.toFixed(1)}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export const AuditSettingsView: React.FC<{
  user: AuthUser;
  sessionExpiresAt: number | null;
  telemetry: Telemetry | null;
  transactions: MempoolTransaction[];
}> = ({ user, sessionExpiresAt, telemetry, transactions }) => {
  const auditEntries = transactions
    .flatMap((tx) => tx.analyst_notes ?? [])
    .sort((a, b) => b.recorded_at - a.recorded_at)
    .slice(0, 25);

  return (
    <div className="space-y-3 p-3">
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <Settings className="h-4 w-4 text-cyan-400" />
            Risk Thresholds &amp; Runtime Profile
          </div>
          <div className="mt-3 space-y-2 text-xs">
            <ConfigRow label="Low Risk Band" value="0.0 – 49.9" accent="text-cyan-300" />
            <ConfigRow label="Medium Risk Band" value="50.0 – 71.9" accent="text-amber-300" />
            <ConfigRow label="High Risk Band" value="72.0 – 100.0" accent="text-red-300" />
            <ConfigRow label="Event Bus Transport" value={telemetry?.kafka_transport ?? 'init'} />
            <ConfigRow label="Graph Store Backend" value={telemetry?.graph_backend ?? 'init'} />
            <ConfigRow label="Streaming Mode" value={telemetry?.mode ?? 'replay'} />
          </div>
        </div>

        <div className="app-bg-hex rounded-xl border border-[#1F2937] p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            Session &amp; Governance
          </div>
          <div className="mt-3 space-y-2 text-xs">
            <ConfigRow label="Authenticated User" value={user.username} accent="text-cyan-300" />
            <ConfigRow label="Display Name" value={user.display_name} />
            <ConfigRow label="Role" value={user.role} />
            <ConfigRow
              label="Session Expires"
              value={
                sessionExpiresAt
                  ? new Date(sessionExpiresAt * 1000).toLocaleString()
                  : 'Active'
              }
            />
            <ConfigRow
              label="Read-Only Enforcement"
              value={telemetry?.read_only_telemetry ? 'ENABLED (403 on write)' : 'DISABLED'}
              accent="text-emerald-300"
            />
            <ConfigRow label="Application Version" value="v4.2.0" accent="text-cyan-300" />
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-[#1F2937] bg-[#111827] p-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
          <Lock className="h-4 w-4 text-amber-400" />
          Recent Analyst Action Audit Trail
        </div>
        {auditEntries.length === 0 ? (
          <p className="mt-3 text-xs text-slate-400">
            No analyst triage actions recorded in this session yet.
          </p>
        ) : (
          <div className="mt-3 divide-y divide-[#1F2937] rounded-lg border border-[#1F2937] bg-[#0B111E]">
            {auditEntries.map((entry, idx) => (
              <div
                key={`${entry.txid}-${entry.recorded_at}-${idx}`}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[11px] font-mono"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className={entry.status === 'flagged' ? 'text-red-300' : 'text-emerald-300'}>
                    {entry.action}
                  </span>
                  <span className="text-slate-400 truncate">
                    {entry.txid.slice(0, 12)}…{entry.txid.slice(-8)}
                  </span>
                  {entry.analyst && <span className="text-cyan-300">({entry.analyst})</span>}
                </div>
                <span className="text-slate-500">
                  {new Date(entry.recorded_at * 1000).toLocaleTimeString([], { hour12: false })}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

const MetricCard: React.FC<{ label: string; value: string; accent: string }> = ({
  label,
  value,
  accent,
}) => (
  <div className="rounded-lg border border-[#1F2937] bg-[#0B111E] p-3">
    <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
    <div className={`mt-1 font-mono text-lg font-bold ${accent}`}>{value}</div>
  </div>
);

const MiniMetric: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="rounded-md border border-[#1F2937] bg-[#0B111E] py-2">
    <div className="text-[9px] uppercase tracking-wider text-slate-500">{label}</div>
    <div className="mt-0.5 font-mono text-xs font-semibold text-slate-100">{value}</div>
  </div>
);

const ConfigRow: React.FC<{ label: string; value: string; accent?: string }> = ({
  label,
  value,
  accent = 'text-slate-200',
}) => (
  <div className="flex items-center justify-between gap-2 rounded-md border border-[#1F2937]/70 bg-[#0B111E] px-3 py-1.5">
    <span className="text-slate-400">{label}</span>
    <span className={`font-mono font-medium ${accent}`}>{value}</span>
  </div>
);
