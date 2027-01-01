import { Menu, X } from 'lucide-react';
import { useSidebar } from '../../context/SidebarContext';
import { NAVIGATION_GROUPS } from '../../config/navigationConfig';
import { SidebarHeader } from './SidebarHeader';
import { SidebarNavGroup } from './SidebarNavGroup';
import { SidebarFooter } from './SidebarFooter';
import type { InvestigatorProfile, NavRouteId, StreamTelemetry } from '../../types/navigation';

interface SidebarProps {
  telemetry: StreamTelemetry;
  highRiskAlertCount: number;
  investigator: InvestigatorProfile;
  onNavigate?: (route: NavRouteId) => void;
}

export function Sidebar({
  telemetry,
  highRiskAlertCount,
  investigator,
  onNavigate,
}: SidebarProps) {
  const {
    isCollapsed,
    toggleCollapse,
    isMobileOpen,
    setMobileOpen,
    activeRoute,
    setActiveRoute,
    dataSource,
    setDataSource,
  } = useSidebar();

  const handleRouteSelect = (route: NavRouteId) => {
    setActiveRoute(route);
    setMobileOpen(false);
    onNavigate?.(route);
  };

  const sidebarContent = (forceExpanded = false) => {
    const collapsedState = forceExpanded ? false : isCollapsed;

    return (
      <div className="flex h-full flex-col bg-[#0B0F19] text-slate-100 select-none">
        <SidebarHeader
          isCollapsed={collapsedState}
          onToggleCollapse={toggleCollapse}
          telemetry={{ ...telemetry, source: dataSource }}
        />

        <nav
          aria-label="Primary forensic navigation"
          className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4 scrollbar-thin scrollbar-thumb-slate-800"
        >
          {NAVIGATION_GROUPS.map((group) => (
            <SidebarNavGroup
              key={group.id}
              group={group}
              activeRoute={activeRoute}
              isCollapsed={collapsedState}
              alertCount={highRiskAlertCount}
              onSelectRoute={handleRouteSelect}
            />
          ))}
        </nav>

        <SidebarFooter
          isCollapsed={collapsedState}
          dataSource={dataSource}
          onChangeDataSource={setDataSource}
          investigator={investigator}
        />
      </div>
    );
  };

  return (
    <>
      <div className="flex items-center justify-between border-b border-slate-800 bg-[#0B0F19] px-4 py-3 lg:hidden">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          aria-label="Open navigation drawer"
          aria-expanded={isMobileOpen}
          className="inline-flex items-center gap-2 rounded-md border border-slate-800 bg-slate-900 px-3 py-1.5 text-sm font-medium text-slate-200 hover:bg-slate-800 focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:outline-none"
        >
          <Menu className="h-4 w-4 text-cyan-400" />
          <img src="/assets/logo.png" alt="" className="h-5 w-5 rounded-full object-contain" aria-hidden="true" />
          <span>BitSentinel</span>
        </button>

        {highRiskAlertCount > 0 && (
          <button
            type="button"
            onClick={() => handleRouteSelect('high-risk-alerts')}
            className="rounded-full border border-rose-500/40 bg-rose-500/15 px-2.5 py-0.5 font-mono text-xs font-semibold text-rose-300 tabular-nums"
          >
            {highRiskAlertCount} High Risk
          </button>
        )}
      </div>

      {isMobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation drawer"
        >
          <div
            className="fixed inset-0 bg-slate-950/80 backdrop-blur-xs transition-opacity"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />

          <div className="relative flex w-72 max-w-[85vw] flex-col border-r border-slate-800 shadow-2xl">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation drawer"
              className="absolute top-3.5 right-3 z-10 flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-800 hover:text-slate-100"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebarContent(true)}
          </div>
        </div>
      )}

      <aside
        aria-label="Desktop forensic sidebar"
        className={`hidden shrink-0 border-r border-slate-800/90 transition-[width] duration-200 ease-out lg:block ${
          isCollapsed ? 'w-[68px]' : 'w-64'
        }`}
      >
        {sidebarContent(false)}
      </aside>
    </>
  );
}
