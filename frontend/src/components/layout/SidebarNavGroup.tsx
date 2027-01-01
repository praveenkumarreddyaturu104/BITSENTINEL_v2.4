import type { NavGroup, NavRouteId } from '../../types/navigation';

interface SidebarNavGroupProps {
  group: NavGroup;
  activeRoute: NavRouteId;
  isCollapsed: boolean;
  alertCount: number;
  onSelectRoute: (route: NavRouteId) => void;
}

export function SidebarNavGroup({
  group,
  activeRoute,
  isCollapsed,
  alertCount,
  onSelectRoute,
}: SidebarNavGroupProps) {
  return (
    <div className="flex flex-col gap-1" role="group" aria-labelledby={`nav-group-${group.id}`}>
      {!isCollapsed ? (
        <h2
          id={`nav-group-${group.id}`}
          className="px-3 pb-1 text-[11px] font-semibold tracking-wider text-slate-500 uppercase select-none"
        >
          {group.title}
        </h2>
      ) : (
        <div className="mx-auto my-1 h-px w-6 bg-slate-800" aria-hidden="true" />
      )}

      <ul className="flex flex-col gap-0.5">
        {group.items.map((item) => {
          const Icon = item.icon;
          const isActive = activeRoute === item.id;
          const resolvedBadge =
            item.id === 'high-risk-alerts' ? alertCount : item.badgeCount;

          return (
            <li key={item.id}>
              <button
                type="button"
                disabled={item.disabled}
                onClick={() => onSelectRoute(item.id)}
                aria-current={isActive ? 'page' : undefined}
                title={isCollapsed ? `${item.label}${resolvedBadge ? ` (${resolvedBadge})` : ''}` : undefined}
                className={`group relative flex w-full items-center rounded-lg text-sm font-medium transition-all focus-visible:ring-2 focus-visible:ring-cyan-400 focus-visible:outline-none ${
                  isCollapsed ? 'justify-center px-2 py-2.5' : 'justify-between px-3 py-2'
                } ${
                  item.disabled
                    ? 'cursor-not-allowed opacity-40'
                    : isActive
                      ? 'bg-cyan-500/12 text-cyan-300 shadow-[inset_2px_0_0_0_#22d3ee]'
                      : 'text-slate-300 hover:bg-slate-800/70 hover:text-slate-100'
                }`}
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Icon
                    className={`h-4 w-4 shrink-0 transition-colors ${
                      isActive
                        ? 'text-cyan-400'
                        : 'text-slate-400 group-hover:text-slate-200'
                    }`}
                    aria-hidden="true"
                  />
                  {!isCollapsed && <span className="truncate">{item.label}</span>}
                </div>

                {!isCollapsed && typeof resolvedBadge === 'number' && resolvedBadge > 0 && (
                  <span
                    className={`ml-2 shrink-0 rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums ${
                      item.badgeVariant === 'critical'
                        ? 'border border-rose-500/40 bg-rose-500/15 text-rose-300'
                        : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {resolvedBadge > 99 ? '99+' : resolvedBadge}
                  </span>
                )}

                {isCollapsed && typeof resolvedBadge === 'number' && resolvedBadge > 0 && (
                  <span
                    className="absolute top-1.5 right-2 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-[#0B0F19]"
                    aria-label={`${resolvedBadge} unread alerts`}
                  />
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
