import React from 'react';
import {
  Activity,
  Cpu,
  Database,
  Play,
  Radio,
  Search,
  ShieldCheck,
  Zap,
  AlertTriangle,
  LogOut,
  UserCheck,
} from 'lucide-react';
import type { AuthUser, StreamMode, Telemetry } from '../types/mempool';

interface TopTelemetryBarProps {
  telemetry: Telemetry | null;
  wsConnected: boolean;
  searchQuery: string;
  onSearchChange: (val: string) => void;
  onModeSwitch: (mode: StreamMode) => void;
  onTriggerBurst: () => void;
  burstLoading: boolean;
  modeLoading: boolean;
  user: AuthUser;
  sessionExpiresAt: number | null;
  onLogout: () => void;
  logoutPending: boolean;
}

export const TopTelemetryBar: React.FC<TopTelemetryBarProps> = ({
  telemetry,
  wsConnected,
  searchQuery,
  onSearchChange,
  onModeSwitch,
  onTriggerBurst,
  burstLoading,
  modeLoading,
  user,
  sessionExpiresAt,
  onLogout,
  logoutPending,
}) => {
  const mode: StreamMode = telemetry?.mode ?? 'replay';
  const avgLat = telemetry?.avg_latency_ms ?? 0;
  const under1s = avgLat < 1000;
  const expiryLabel = sessionExpiresAt
    ? new Date(sessionExpiresAt * 1000).toLocaleString([], {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'active';

  return (
    <header className="shrink-0 border-b border-[#1F2937] bg-[#0B111E]/95 backdrop-blur-md px-3 py-2">
      <div className="flex flex-wrap xl:flex-nowrap items-center justify-between gap-2">
        {/* Branding */}
        <div className="flex items-center gap-2.5 min-w-0 shrink-0">
          <div className="relative flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 shadow-[0_0_20px_rgba(6,182,212,0.18)]">
            <svg viewBox="0 0 24 24" className="h-4 w-4 text-cyan-400" fill="none" stroke="currentColor" strokeWidth="1.9">
              <path d="M12 2L4 6v6c0 5.1 3.4 9.5 8 10.5 4.6-1 8-5.4 8-10.5V6l-8-4z" />
              <circle cx="12" cy="11" r="2.2" fill="currentColor" stroke="none" />
              <path d="M8.5 14.5l2-2M15.5 14.5l-2-2M12 6.5v2.3" strokeLinecap="round" />
            </svg>
            <span
              className={`absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full border-2 border-[#0B111E] ${
                wsConnected ? 'bg-cyan-400' : 'bg-amber-400'
              }`}
            />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <h1
                className="text-sm font-bold tracking-tight text-slate-100 whitespace-nowrap"
                style={{ fontFamily: 'var(--font-display)' }}
              >
                Mempool<span className="text-cyan-400">Sentinel</span>
              </h1>
              <span className="inline-flex items-center gap-1 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 text-[9px] font-medium uppercase tracking-wider text-cyan-300 whitespace-nowrap">
                <ShieldCheck className="h-2.5 w-2.5" />
                <span className="hidden 2xl:inline">Read-Only Mempool Telemetry</span>
                <span className="2xl:hidden">Read-Only</span>
              </span>
            </div>
            <p className="hidden 2xl:block text-[10px] text-slate-400 truncate">
              AI-Based Bitcoin Mempool Surveillance &amp; Explainable Forensic Engine
            </p>
          </div>
        </div>

        {/* Live KPI Strip */}
        <div className="flex items-center gap-1.5 shrink-0">
          <KpiChip
            icon={<Activity className="h-3.5 w-3.5 text-cyan-400" />}
            label="TPS"
            value={telemetry ? `${telemetry.tps.toFixed(1)}` : '0.0'}
            accent="text-cyan-300"
          />
          <KpiChip
            icon={<Database className="h-3.5 w-3.5 text-slate-300" />}
            label="Unconf."
            value={telemetry ? `${telemetry.active_unconfirmed_tx}` : '0'}
            accent="text-slate-100"
          />
          <KpiChip
            icon={<Cpu className="h-3.5 w-3.5 text-emerald-400" />}
            label="Latency"
            value={telemetry ? `${avgLat.toFixed(0)}ms` : '—'}
            accent={under1s ? 'text-emerald-300' : 'text-amber-300'}
            badge={under1s ? '<1s' : '>1s'}
          />
          <KpiChip
            icon={<AlertTriangle className="h-3.5 w-3.5 text-red-400" />}
            label="High Risk"
            value={telemetry ? `${telemetry.high_risk_count}` : '0'}
            accent="text-red-300"
            pulse={(telemetry?.high_risk_count ?? 0) > 0}
          />
        </div>

        {/* Controls */}
        <div className="flex items-center gap-1.5 shrink-0">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3 w-3 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Filter txid / addr…"
              className="w-32 2xl:w-44 rounded-md border border-[#1F2937] bg-[#111827] py-1 pl-7 pr-2 text-[11px] text-slate-200 placeholder-slate-500 focus:border-cyan-500/60 focus:outline-none focus:ring-1 focus:ring-cyan-500/30 font-mono"
            />
          </div>

          <div
            className="inline-flex rounded-md border border-[#1F2937] bg-[#111827] p-0.5 shrink-0"
            role="group"
            aria-label="System streaming mode"
          >
            <button
              type="button"
              disabled={modeLoading}
              onClick={() => onModeSwitch('live')}
              className={`inline-flex items-center gap-1 rounded px-1.5 py-1 text-[10px] font-medium transition cursor-pointer whitespace-nowrap ${
                mode === 'live'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <Radio className="h-3 w-3" />
              Live Mempool
            </button>
            <button
              type="button"
              disabled={modeLoading}
              onClick={() => onModeSwitch('replay')}
              className={`inline-flex items-center gap-1 rounded px-1.5 py-1 text-[10px] font-medium transition cursor-pointer whitespace-nowrap ${
                mode === 'replay'
                  ? 'bg-amber-500/15 text-amber-300 border border-amber-500/40'
                  : 'text-slate-400 hover:text-slate-200 border border-transparent'
              }`}
            >
              <Play className="h-3 w-3" />
              Deterministic Replay
            </button>
          </div>

          <button
            type="button"
            onClick={onTriggerBurst}
            disabled={burstLoading}
            className="inline-flex items-center gap-1 rounded-md border border-cyan-400/50 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 shadow-[0_0_16px_rgba(6,182,212,0.18)] transition hover:bg-cyan-500/25 hover:text-white disabled:opacity-60 cursor-pointer whitespace-nowrap"
          >
            <Zap className={`h-3 w-3 text-cyan-300 ${burstLoading ? 'animate-pulse' : ''}`} />
            {burstLoading ? 'Injecting…' : 'Trigger Replay Burst'}
          </button>

          {/* Session Badge & Logout */}
          <div
            className="flex items-center gap-1 rounded-md border border-[#1F2937] bg-[#111827] pl-2 pr-1 py-0.5 shrink-0"
            title={`${user.display_name} (${user.role}) • Session expires ${expiryLabel}`}
          >
            <UserCheck className="h-3 w-3 text-cyan-400 shrink-0" />
            <span
              className="font-mono text-[10.5px] font-medium text-slate-200 whitespace-nowrap max-w-[84px] truncate"
              data-testid="session-username"
            >
              {user.username}
            </span>
            <span className="mx-0.5 h-3.5 w-px bg-[#1F2937]" />
            <button
              type="button"
              onClick={onLogout}
              disabled={logoutPending}
              data-testid="logout-button"
              title="Sign out and revoke session"
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium text-slate-400 transition hover:bg-red-500/15 hover:text-red-300 disabled:opacity-50 cursor-pointer whitespace-nowrap"
            >
              <LogOut className="h-3 w-3" />
              <span className="hidden sm:inline">{logoutPending ? '…' : 'Logout'}</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
};

interface KpiChipProps {
  icon: React.ReactNode;
  label: string;
  value: string;
  accent: string;
  badge?: string;
  pulse?: boolean;
}

const KpiChip: React.FC<KpiChipProps> = ({ icon, label, value, accent, badge, pulse }) => (
  <div className="flex items-center gap-1.5 rounded-md border border-[#1F2937] bg-[#111827] px-2 py-1">
    <div className="shrink-0">{icon}</div>
    <div className="leading-none">
      <div className="text-[8.5px] uppercase tracking-wider text-slate-500 whitespace-nowrap">{label}</div>
      <div className="mt-0.5 flex items-center gap-1">
        <span className={`font-mono text-[11px] font-semibold whitespace-nowrap ${accent}`}>{value}</span>
        {badge && (
          <span className="rounded bg-emerald-500/15 px-1 py-0 text-[8.5px] font-semibold text-emerald-300 border border-emerald-500/30 whitespace-nowrap">
            {badge}
          </span>
        )}
        {pulse && <span className="h-1.5 w-1.5 rounded-full bg-red-500 alert-pulse-badge" />}
      </div>
    </div>
  </div>
);
