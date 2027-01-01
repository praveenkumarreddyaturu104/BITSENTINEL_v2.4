import { Database, AlertTriangle, UserCheck } from 'lucide-react';
import type { DataSourceMode, InvestigatorProfile } from '../../types/navigation';

interface SidebarFooterProps {
  isCollapsed: boolean;
  dataSource: DataSourceMode;
  onChangeDataSource: (source: DataSourceMode) => void;
  investigator: InvestigatorProfile;
}

const SOURCE_OPTIONS: { value: DataSourceMode; label: string }[] = [
  { value: 'zmq-kafka', label: 'Bitcoin Core ZMQ + Kafka' },
  { value: 'public-api', label: 'Public Mempool API' },
  { value: 'deterministic-replay', label: 'Deterministic Replay (Demo)' },
];

export function SidebarFooter({
  isCollapsed,
  dataSource,
  onChangeDataSource,
  investigator,
}: SidebarFooterProps) {
  return (
    <div className="mt-auto flex flex-col gap-3 border-t border-slate-800/90 bg-[#090D16] p-3.5">
      {isCollapsed ? (
        <button
          type="button"
          onClick={() => {
            const idx = SOURCE_OPTIONS.findIndex((o) => o.value === dataSource);
            const next = SOURCE_OPTIONS[(idx + 1) % SOURCE_OPTIONS.length];
            onChangeDataSource(next.value);
          }}
          title={`Ingestion Source: ${
            SOURCE_OPTIONS.find((o) => o.value === dataSource)?.label
          } (Click to cycle)`}
          className="flex h-9 w-full items-center justify-center rounded-lg border border-slate-800 bg-slate-900/80 text-slate-300 transition-colors hover:border-slate-700 hover:text-cyan-300 focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:outline-none"
        >
          <Database className="h-4 w-4" />
        </button>
      ) : (
        <div className="flex flex-col gap-1.5">
          <label
            htmlFor="mempool-source-select"
            className="flex items-center gap-1.5 text-[11px] font-medium text-slate-400"
          >
            <Database className="h-3 w-3 text-cyan-400" />
            <span>Ingestion Pipeline</span>
          </label>
          <select
            id="mempool-source-select"
            value={dataSource}
            onChange={(e) => onChangeDataSource(e.target.value as DataSourceMode)}
            className="w-full rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-slate-700 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500 focus:outline-none"
          >
            {SOURCE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      )}

      <div
        className={`flex items-center ${
          isCollapsed ? 'justify-center' : 'gap-2.5 rounded-lg border border-slate-800/80 bg-slate-900/50 p-2'
        }`}
        title={isCollapsed ? `${investigator.name} (${investigator.role})` : undefined}
      >
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-slate-700 bg-slate-800 text-xs font-semibold text-cyan-300">
          <UserCheck className="h-4 w-4" />
        </div>
        {!isCollapsed && (
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-medium text-slate-200">
              {investigator.name}
            </p>
            <p className="truncate text-[11px] text-slate-400">
              {investigator.role} • {investigator.nodeId}
            </p>
          </div>
        )}
      </div>

      {!isCollapsed && (
        <div className="flex items-start gap-2 rounded-md border border-amber-500/20 bg-amber-950/20 px-2.5 py-2 text-[11px] leading-snug text-amber-200/80">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
          <span>
            Advisory intelligence only. High anomaly scores require human verification.
          </span>
        </div>
      )}
    </div>
  );
}
