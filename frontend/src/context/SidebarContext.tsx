import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import type { DataSourceMode, NavRouteId } from '../types/navigation';

interface SidebarContextValue {
  isCollapsed: boolean;
  toggleCollapse: () => void;
  isMobileOpen: boolean;
  setMobileOpen: (open: boolean) => void;
  activeRoute: NavRouteId;
  setActiveRoute: (route: NavRouteId) => void;
  dataSource: DataSourceMode;
  setDataSource: (source: DataSourceMode) => void;
}

const SidebarContext = createContext<SidebarContextValue | null>(null);

const STORAGE_KEY = 'avl_mempool_sidebar_collapsed';

export function SidebarProvider({
  children,
  initialRoute = 'live-mempool',
  initialSource = 'zmq-kafka',
}: {
  children: React.ReactNode;
  initialRoute?: NavRouteId;
  initialSource?: DataSourceMode;
}) {
  const [isCollapsed, setIsCollapsed] = useState<boolean>(false);
  const [isMobileOpen, setMobileOpen] = useState<boolean>(false);
  const [activeRoute, setActiveRoute] = useState<NavRouteId>(initialRoute);
  const [dataSource, setDataSource] = useState<DataSourceMode>(initialSource);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === 'true') {
        setIsCollapsed(true);
      }
    } catch {
      // Ignore storage access errors in restricted browser contexts
    }
  }, []);

  const toggleCollapse = useCallback(() => {
    setIsCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(STORAGE_KEY, String(next));
      } catch {
        // Ignore storage write failures
      }
      return next;
    });
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'b') {
        event.preventDefault();
        toggleCollapse();
      } else if (event.key === 'Escape' && isMobileOpen) {
        setMobileOpen(false);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [toggleCollapse, isMobileOpen]);

  return (
    <SidebarContext.Provider
      value={{
        isCollapsed,
        toggleCollapse,
        isMobileOpen,
        setMobileOpen,
        activeRoute,
        setActiveRoute,
        dataSource,
        setDataSource,
      }}
    >
      {children}
    </SidebarContext.Provider>
  );
}

export function useSidebar(): SidebarContextValue {
  const ctx = useContext(SidebarContext);
  if (!ctx) {
    throw new Error('useSidebar must be used within a SidebarProvider');
  }
  return ctx;
}
