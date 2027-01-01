import { PanelLeftClose, PanelLeftOpen, ShieldCheck } from 'lucide-react';
import type { StreamTelemetry } from '../../types/navigation';

interface SidebarHeaderProps {
  isCollapsed: boolean;
  onToggleCollapse: () => void;
  telemetry: StreamTelemetry;
}

const STATUS_STYLES: Record<
  StreamTelemetry['status'],
  { dot: string; text: string; label: string; bg: string }
> = {
  connected: {
    dot: 'bg-emerald-400 animate-pulse',
    text: 'text-emerald-300',
    label: 'ZMQ / Kafka Live',
    bg: 'bg-emerald-950/50 border-emerald-800/60',
  },
  replaying: {
    dot: 'bg-amber-400',
    text: 'text-amber-300',
    label: 'Replay Mode',
    bg: 'bg-amber-950/50 border-amber-800/60',
  },
  degraded: {
    dot: 'bg-amber-400 animate-pulse',
    text: 'text-amber-300',
    label: 'Back-Pressure Active',
    bg: 'bg-amber-950/50 border-amber-800/60',
  },
  disconnected: {
    dot: 'bg-rose-500',
    text: 'text-rose-300',
    label: 'Stream Offline',
    bg: 'bg-rose-950/50 border-rose-800/60',
  },
};

export function SidebarHeader({
  isCollapsed,
  onToggleCollapse,
  telemetry,
}: SidebarHeaderProps) {
  const statusMeta = STATUS_STYLES[telemetry.status];

  return (
    <div className="flex flex-col gap-2.5 border-b border-slate-800/90 px-3 py-3.5">
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex min-w-0 items-center gap-2">
          <img
            src="/assets/logo.png"
            alt="BitSentinel logo"
            className="h-9 w-9 shrink-0 rounded-full object-contain drop-shadow-[0_0_10px_rgba(245,158,11,0.28)]"
          />

          {!isCollapsed && (
            <div className="min-w-0 flex-1">
              <div className="truncate text-[13px] font-semibold tracking-tight text-slate-100 leading-tight">
                BitSentinel
              </div>
              <div className="mt-1 flex items-center gap-1.5 min-w-0">
                <span className="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded border border-slate-700 bg-slate-800/90 px-1 py-0.5 text-[8.5px] font-medium tracking-wider text-slate-300 uppercase leading-none">
                  <ShieldCheck className="h-2.5 w-2.5 text-cyan-400" />
                  Read-Only
                </span>
                <span className="truncate font-mono text-[9.5px] font-semibold text-cyan-300 leading-none">
                  v4.2.0
                </span>
              </div>
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onToggleCollapse}
          aria-label={isCollapsed ? 'Expand navigation sidebar' : 'Collapse navigation sidebar'}
          aria-expanded={!isCollapsed}
          title={isCollapsed ? 'Expand sidebar (Ctrl+B)' : 'Collapse sidebar (Ctrl+B)'}
          className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-800 hover:text-slate-100 focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:outline-none lg:flex"
        >
          {isCollapsed ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </button>
      </div>

      {isCollapsed ? (
        <div
          className="flex justify-center"
          title={`${statusMeta.label} • ${telemetry.txPerSecond.toFixed(1)} tx/s`}
        >
          <span
            className={`h-2.5 w-2.5 rounded-full ${statusMeta.dot}`}
            aria-label={statusMeta.label}
          />
        </div>
      ) : (
        <div
          role="status"
          aria-live="polite"
          className={`flex items-center justify-between rounded-md border px-2.5 py-1.5 text-xs ${statusMeta.bg}`}
        >
          <div className="flex items-center gap-2 truncate">
            <span className={`h-2 w-2 shrink-0 rounded-full ${statusMeta.dot}`} />
            <span className={`truncate font-medium ${statusMeta.text}`}>
              {statusMeta.label}
            </span>
          </div>
          <span className="shrink-0 font-mono text-[11px] text-slate-300 tabular-nums">
            {telemetry.status === 'disconnected'
              ? '0.0 tx/s'
              : `${telemetry.txPerSecond.toFixed(1)} tx/s`}
          </span>
        </div>
      )}
    </div>
  );
}
