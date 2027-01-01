import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Loader2, Search, Shield } from 'lucide-react';
import {
  buildWsUrl,
  fetchGraph,
  fetchLiveTransactions,
  fetchSession,
  logout,
  setUnauthorizedHandler,
  submitAnalystAction,
  switchStreamMode,
  triggerReplayBurst,
} from './api/client';
import { GraphExplorer } from './components/GraphExplorer';
import { LiveTransactionFeed } from './components/LiveTransactionFeed';
import { LoginPage } from './components/LoginPage';
import { TopTelemetryBar } from './components/TopTelemetryBar';
import { XaiDrawer } from './components/XaiDrawer';
import { Sidebar } from './components/layout/Sidebar';
import {
  AuditSettingsView,
  CaseHistoryView,
  ModelTelemetryView,
  XaiReasonsSummary,
} from './components/layout/RouteViews';
import { SidebarProvider, useSidebar } from './context/SidebarContext';
import type {
  AuthUser,
  GraphPayload,
  MempoolTransaction,
  StreamMode,
  Telemetry,
  WsMessage,
} from './types/mempool';
import type {
  DataSourceMode,
  InvestigatorProfile,
  NavRouteId,
  StreamTelemetry,
} from './types/navigation';

const MAX_TX_ITEMS = 160;

const ROUTE_HASH_MAP: Record<NavRouteId, string> = {
  'live-mempool': '#/mempool',
  'high-risk-alerts': '#/alerts',
  'graph-explorer': '#/graph',
  'tx-search': '#/search',
  'xai-reasons': '#/xai',
  'model-telemetry': '#/models',
  'case-history': '#/history',
  'audit-settings': '#/settings',
};

function routeFromHash(): NavRouteId {
  const hash = window.location.hash.toLowerCase();
  const entry = (Object.entries(ROUTE_HASH_MAP) as [NavRouteId, string][]).find(
    ([, path]) => path === hash
  );
  return entry ? entry[0] : 'live-mempool';
}

function mapRole(role: string): InvestigatorProfile['role'] {
  if (role === 'investigator' || role === 'admin') return 'Lead Investigator';
  if (role === 'auditor' || role === 'viewer') return 'Read-Only Auditor';
  return 'AML Analyst';
}

export default function App(): React.ReactElement {
  return (
    <SidebarProvider initialRoute={routeFromHash()} initialSource="deterministic-replay">
      <AppShell />
    </SidebarProvider>
  );
}

function AppShell(): React.ReactElement {
  const { isCollapsed, activeRoute, setActiveRoute, dataSource, setDataSource } = useSidebar();

  const [authChecking, setAuthChecking] = useState(true);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [sessionExpiresAt, setSessionExpiresAt] = useState<number | null>(null);
  const [demoUsername, setDemoUsername] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [logoutPending, setLogoutPending] = useState(false);

  const [transactions, setTransactions] = useState<MempoolTransaction[]>([]);
  const [telemetry, setTelemetry] = useState<Telemetry | null>(null);
  const [selectedTxid, setSelectedTxid] = useState<string | null>(null);
  const [graph, setGraph] = useState<GraphPayload | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [hops, setHops] = useState(2);
  const [searchQuery, setSearchQuery] = useState('');
  const [wsConnected, setWsConnected] = useState(false);
  const [burstLoading, setBurstLoading] = useState(false);
  const [modeLoading, setModeLoading] = useState(false);
  const [actionPending, setActionPending] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const selectedRef = useRef<string | null>(null);
  selectedRef.current = selectedTxid;

  const prevDataSourceRef = useRef<DataSourceMode>(dataSource);
  const lastTelemetryModeRef = useRef<StreamMode | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3200);
  }, []);

  const mergeIncoming = useCallback((incoming: MempoolTransaction) => {
    setTransactions((prev) => {
      const filtered = prev.filter((item) => item.txid !== incoming.txid);
      return [incoming, ...filtered].slice(0, MAX_TX_ITEMS);
    });
    setSelectedTxid((curr) => curr ?? incoming.txid);
  }, []);

  const clearWorkspaceState = useCallback(() => {
    setTransactions([]);
    setTelemetry(null);
    setSelectedTxid(null);
    setGraph(null);
    setGraphLoading(false);
    setSearchQuery('');
    setWsConnected(false);
    setToast(null);
  }, []);

  // Register global 401 handler so revoked/expired sessions cleanly return to LoginPage
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthUser(null);
      setSessionExpiresAt(null);
      clearWorkspaceState();
      setSessionNotice('Your session expired or was revoked. Please sign in again.');
    });
    return () => {
      setUnauthorizedHandler(null);
    };
  }, [clearWorkspaceState]);

  // Keep sidebar activeRoute synchronized with URL hash navigation (browser back/forward)
  useEffect(() => {
    const onHashChange = () => {
      setActiveRoute(routeFromHash());
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [setActiveRoute]);

  // Notify Cytoscape graph to resize smoothly after sidebar collapse/expand or route switches
  useEffect(() => {
    const timer = window.setTimeout(() => {
      window.dispatchEvent(new Event('resize'));
    }, 220);
    return () => window.clearTimeout(timer);
  }, [isCollapsed, activeRoute]);

  // Bootstrap session state via non-401 probe (zero console warnings on initial load)
  useEffect(() => {
    let active = true;
    fetchSession()
      .then((res) => {
        if (!active) return;
        setDemoUsername(res.demo_username);
        if (res.authenticated && res.user) {
          setAuthUser(res.user);
          setSessionExpiresAt(res.expires_at);
        } else {
          setAuthUser(null);
          setSessionExpiresAt(null);
        }
      })
      .catch(() => {
        if (!active) return;
        setAuthUser(null);
      })
      .finally(() => {
        if (active) setAuthChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleLoginSuccess = useCallback((user: AuthUser, expiresAt: number) => {
    setSessionNotice(null);
    setAuthUser(user);
    setSessionExpiresAt(expiresAt);
  }, []);

  const handleLogout = async () => {
    setLogoutPending(true);
    try {
      await logout();
    } catch {
      // Clear local session regardless of transient network error
    } finally {
      setAuthUser(null);
      setSessionExpiresAt(null);
      clearWorkspaceState();
      setSessionNotice(null);
      setLogoutPending(false);
    }
  };

  // Initial HTTP snapshot load (only when authenticated)
  useEffect(() => {
    if (!authUser) return;
    let active = true;
    fetchLiveTransactions(100)
      .then((res) => {
        if (!active) return;
        setTransactions(res.transactions);
        setTelemetry(res.telemetry);
        if (res.transactions.length > 0 && !selectedRef.current) {
          const highTxs = res.transactions.filter((t) => t.severity === 'HIGH');
          const preferred =
            highTxs.sort((a, b) => (b.vin_count + b.vout_count) - (a.vin_count + a.vout_count))[0] ??
            res.transactions.find((t) => t.severity === 'MEDIUM') ??
            res.transactions[0];
          setSelectedTxid(preferred.txid);
        }
      })
      .catch(() => {
        // WS or reconnect loop will populate once backend is ready
      });
    return () => {
      active = false;
    };
  }, [authUser]);

  // Live WebSocket stream with automatic reconnect (only when authenticated)
  useEffect(() => {
    if (!authUser) return;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let closed = false;

    const connect = () => {
      if (closed) return;
      try {
        ws = new WebSocket(buildWsUrl());
      } catch {
        reconnectTimer = window.setTimeout(connect, 2500);
        return;
      }

      ws.onopen = () => {
        setWsConnected(true);
      };

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data as string) as WsMessage;
          if (msg.telemetry) {
            setTelemetry(msg.telemetry);
          }
          if (msg.type === 'snapshot' && Array.isArray(msg.transactions)) {
            setTransactions(msg.transactions);
            if (msg.transactions.length > 0 && !selectedRef.current) {
              const highTxs = msg.transactions.filter((t) => t.severity === 'HIGH');
              const preferred =
                highTxs.sort((a, b) => (b.vin_count + b.vout_count) - (a.vin_count + a.vout_count))[0] ??
                msg.transactions[0];
              setSelectedTxid(preferred.txid);
            }
          } else if (msg.type === 'transaction' && msg.data) {
            mergeIncoming(msg.data);
          } else if (msg.type === 'alert_update' && msg.data) {
            const updated = msg.data;
            setTransactions((prev) =>
              prev.map((item) => (item.txid === updated.txid ? updated : item))
            );
          }
        } catch {
          // ignore malformed frame
        }
      };

      ws.onclose = (evt) => {
        setWsConnected(false);
        if (evt.code === 1008) {
          closed = true;
          setAuthUser(null);
          setSessionExpiresAt(null);
          clearWorkspaceState();
          setSessionNotice('Your session expired or was revoked. Please sign in again.');
          return;
        }
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 2000);
        }
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [authUser, mergeIncoming, clearWorkspaceState]);

  // Fetch multi-hop Cytoscape graph whenever selection or hop count changes
  useEffect(() => {
    if (!authUser || !selectedTxid) return;
    let active = true;
    setGraphLoading(true);
    fetchGraph(selectedTxid, hops)
      .then((payload) => {
        if (active) setGraph(payload);
      })
      .catch(() => {
        if (active) setGraph(null);
      })
      .finally(() => {
        if (active) setGraphLoading(false);
      });
    return () => {
      active = false;
    };
  }, [authUser, selectedTxid, hops]);

  const handleModeSwitch = useCallback(
    async (mode: StreamMode, customNotice?: string) => {
      if (telemetry?.mode === mode) {
        if (customNotice) showToast(customNotice);
        return;
      }
      setModeLoading(true);
      try {
        const res = await switchStreamMode(mode);
        setTelemetry(res.telemetry);
        lastTelemetryModeRef.current = res.mode;
        const nextSource: DataSourceMode =
          res.mode === 'replay'
            ? 'deterministic-replay'
            : res.telemetry.kafka_transport === 'kafka'
              ? 'zmq-kafka'
              : 'public-api';
        prevDataSourceRef.current = nextSource;
        setDataSource(nextSource);
        showToast(
          customNotice ??
            (mode === 'live'
              ? 'Switched to Live Mempool.space read-only telemetry (with offline fallback).'
              : 'Switched to Deterministic Replay Mode.')
        );
      } catch {
        showToast('Unable to switch stream mode.');
      } finally {
        setModeLoading(false);
      }
    },
    [telemetry?.mode, setDataSource, showToast]
  );

  // Sync Sidebar dataSource dropdown changes to the backend ingestion mode
  useEffect(() => {
    if (!authUser || !telemetry) return;
    if (prevDataSourceRef.current === dataSource) return;
    prevDataSourceRef.current = dataSource;

    const desiredMode: StreamMode = dataSource === 'deterministic-replay' ? 'replay' : 'live';
    if (desiredMode === telemetry.mode) {
      if (dataSource === 'zmq-kafka' && telemetry.kafka_transport !== 'kafka') {
        showToast('Kafka broker offline — using Mempool.space live feed with in-memory bus fallback.');
      }
      return;
    }

    const notice =
      dataSource === 'zmq-kafka' && telemetry.kafka_transport !== 'kafka'
        ? 'Switched to Live mode (Kafka offline — in-memory event bus fallback active).'
        : dataSource === 'public-api'
          ? 'Switched to Public Mempool API (Mempool.space read-only telemetry).'
          : 'Switched to Deterministic Replay Mode.';
    void handleModeSwitch(desiredMode, notice);
  }, [authUser, dataSource, telemetry, handleModeSwitch, showToast]);

  // Keep Sidebar dataSource aligned with initial/remote telemetry mode changes
  useEffect(() => {
    if (!telemetry) return;
    if (lastTelemetryModeRef.current === telemetry.mode) return;
    lastTelemetryModeRef.current = telemetry.mode;
    const synced: DataSourceMode =
      telemetry.mode === 'replay'
        ? 'deterministic-replay'
        : telemetry.kafka_transport === 'kafka'
          ? 'zmq-kafka'
          : 'public-api';
    prevDataSourceRef.current = synced;
    setDataSource(synced);
  }, [telemetry, setDataSource]);

  const selectedTx = transactions.find((t) => t.txid === selectedTxid) ?? null;

  const alertTransactions = useMemo(
    () => transactions.filter((t) => t.severity === 'HIGH' || t.severity === 'MEDIUM'),
    [transactions]
  );

  const sidebarTelemetry: StreamTelemetry = useMemo(() => {
    const status: StreamTelemetry['status'] = !wsConnected
      ? 'disconnected'
      : telemetry?.mode === 'replay'
        ? 'replaying'
        : telemetry?.live_connected
          ? 'connected'
          : 'degraded';

    return {
      source: dataSource,
      status,
      txPerSecond: telemetry?.tps ?? 0,
      kafkaLagMs: Math.round(telemetry?.avg_latency_ms ?? 0),
    };
  }, [wsConnected, telemetry?.mode, telemetry?.live_connected, telemetry?.tps, telemetry?.avg_latency_ms, dataSource]);

  const investigator: InvestigatorProfile = useMemo(
    () => ({
      name: authUser?.display_name ?? 'Analyst',
      role: mapRole(authUser?.role ?? 'investigator'),
      nodeId: (authUser?.username ?? 'NODE-01').toUpperCase(),
    }),
    [authUser]
  );

  const handleNavigate = useCallback((route: NavRouteId) => {
    const targetHash = ROUTE_HASH_MAP[route];
    if (window.location.hash !== targetHash) {
      window.location.hash = targetHash;
    }
  }, []);

  const handleTriggerBurst = async () => {
    setBurstLoading(true);
    try {
      const res = await triggerReplayBurst(12);
      showToast(`Injected ${res.burst_count} replay burst transactions into pipeline.`);
      if (res.txids.length > 0) {
        window.setTimeout(() => {
          setSelectedTxid(res.txids[0]);
        }, 650);
      }
    } catch {
      showToast('Failed to trigger replay burst. Verify backend connection.');
    } finally {
      setBurstLoading(false);
    }
  };

  const handleAnalystAction = async (
    action: 'flag_suspicious' | 'dismiss_false_positive' | 'reopen',
    note: string
  ) => {
    if (!selectedTx) return;
    setActionPending(true);
    try {
      const res = await submitAnalystAction(selectedTx.txid, action, note);
      setTransactions((prev) =>
        prev.map((item) => (item.txid === res.transaction.txid ? res.transaction : item))
      );
      showToast(
        action === 'flag_suspicious'
          ? 'Transaction flagged as suspicious for investigator escalation.'
          : 'Transaction marked as false positive / dismissed.'
      );
    } catch {
      showToast('Failed to record analyst decision.');
    } finally {
      setActionPending(false);
    }
  };

  const handlePivotTxid = (txid: string) => {
    setSelectedTxid(txid);
    if (!transactions.some((t) => t.txid === txid)) {
      fetchLiveTransactions(120)
        .then((res) => setTransactions(res.transactions))
        .catch(() => {});
    }
  };

  if (authChecking) {
    return (
      <div className="app-bg-login flex min-h-screen flex-col items-center justify-center gap-3 text-slate-300">
        <img
          src="/assets/logo.png"
          alt="BitSentinel"
          className="h-14 w-14 rounded-full object-contain drop-shadow-[0_0_20px_rgba(245,158,11,0.3)]"
        />
        <Loader2 className="h-5 w-5 animate-spin text-cyan-400" />
        <span className="font-mono text-xs text-slate-300">Verifying MempoolSentinel v4.2 session…</span>
      </div>
    );
  }

  if (!authUser) {
    return (
      <LoginPage
        demoUsername={demoUsername}
        sessionNotice={sessionNotice}
        onLoginSuccess={handleLoginSuccess}
      />
    );
  }

  const renderWorkspace = () => {
    switch (activeRoute) {
      case 'high-risk-alerts':
        return (
          <div className="grid grid-cols-1 gap-3 p-3 lg:h-full lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
            <div className="min-h-[340px] overflow-hidden lg:col-span-4 lg:h-full lg:min-h-0">
              <LiveTransactionFeed
                transactions={alertTransactions}
                selectedTxid={selectedTxid}
                onSelect={(tx) => setSelectedTxid(tx.txid)}
                searchQuery={searchQuery}
                wsConnected={wsConnected}
              />
            </div>
            <div className="min-h-[420px] overflow-hidden lg:col-span-4 lg:h-full lg:min-h-0">
              <GraphExplorer
                graph={graph}
                loading={graphLoading}
                hops={hops}
                onHopsChange={setHops}
                onSelectTxid={handlePivotTxid}
              />
            </div>
            <div className="min-h-[420px] overflow-hidden lg:col-span-4 lg:h-full lg:min-h-0">
              <XaiDrawer
                transaction={selectedTx}
                onAction={handleAnalystAction}
                actionPending={actionPending}
              />
            </div>
          </div>
        );

      case 'graph-explorer':
        return (
          <div className="grid grid-cols-1 gap-3 p-3 lg:h-full lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
            <div className="min-h-[480px] overflow-hidden lg:col-span-8 lg:h-full lg:min-h-0">
              <GraphExplorer
                graph={graph}
                loading={graphLoading}
                hops={hops}
                onHopsChange={setHops}
                onSelectTxid={handlePivotTxid}
              />
            </div>
            <div className="min-h-[420px] overflow-hidden lg:col-span-4 lg:h-full lg:min-h-0">
              <XaiDrawer
                transaction={selectedTx}
                onAction={handleAnalystAction}
                actionPending={actionPending}
              />
            </div>
          </div>
        );

      case 'tx-search':
        return (
          <div className="flex flex-col gap-3 p-3 lg:h-full lg:min-h-0 lg:overflow-hidden">
            <div className="shrink-0 rounded-xl border border-[#1F2937] bg-[#111827] p-3">
              <label
                htmlFor="route-tx-search"
                className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300"
              >
                <Search className="h-3.5 w-3.5 text-cyan-400" />
                Tx / Address Drill-Down Filter
              </label>
              <input
                id="route-tx-search"
                type="text"
                autoFocus
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Paste txid prefix, bc1q address, or XAI reason code (e.g. Graph anomaly)…"
                className="w-full rounded-lg border border-[#1F2937] bg-[#0B111E] px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500/60 focus:outline-none focus:ring-1 focus:ring-cyan-500/30"
              />
            </div>
            <div className="grid flex-1 grid-cols-1 gap-3 lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
              <div className="min-h-[320px] overflow-hidden lg:col-span-3 lg:h-full lg:min-h-0">
                <LiveTransactionFeed
                  transactions={transactions}
                  selectedTxid={selectedTxid}
                  onSelect={(tx) => setSelectedTxid(tx.txid)}
                  searchQuery={searchQuery}
                  wsConnected={wsConnected}
                />
              </div>
              <div className="min-h-[420px] overflow-hidden lg:col-span-6 lg:h-full lg:min-h-0">
                <GraphExplorer
                  graph={graph}
                  loading={graphLoading}
                  hops={hops}
                  onHopsChange={setHops}
                  onSelectTxid={handlePivotTxid}
                />
              </div>
              <div className="min-h-[420px] overflow-hidden lg:col-span-3 lg:h-full lg:min-h-0">
                <XaiDrawer
                  transaction={selectedTx}
                  onAction={handleAnalystAction}
                  actionPending={actionPending}
                />
              </div>
            </div>
          </div>
        );

      case 'xai-reasons':
        return (
          <div className="flex flex-col gap-3 p-3 lg:h-full lg:min-h-0 lg:overflow-hidden">
            <div className="shrink-0">
              <XaiReasonsSummary
                transactions={transactions}
                onFilterReason={(code) => setSearchQuery(code)}
              />
            </div>
            <div className="grid flex-1 grid-cols-1 gap-3 lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
              <div className="min-h-[320px] overflow-hidden lg:col-span-6 lg:h-full lg:min-h-0">
                <LiveTransactionFeed
                  transactions={transactions}
                  selectedTxid={selectedTxid}
                  onSelect={(tx) => setSelectedTxid(tx.txid)}
                  searchQuery={searchQuery}
                  wsConnected={wsConnected}
                />
              </div>
              <div className="min-h-[420px] overflow-hidden lg:col-span-6 lg:h-full lg:min-h-0">
                <XaiDrawer
                  transaction={selectedTx}
                  onAction={handleAnalystAction}
                  actionPending={actionPending}
                />
              </div>
            </div>
          </div>
        );

      case 'model-telemetry':
        return <ModelTelemetryView telemetry={telemetry} />;

      case 'case-history':
        return (
          <div className="grid grid-cols-1 gap-3 p-3 lg:h-full lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
            <div className="min-h-[320px] overflow-hidden lg:col-span-7 lg:h-full lg:min-h-0">
              <CaseHistoryView
                transactions={transactions}
                onSelectTx={(tx) => setSelectedTxid(tx.txid)}
              />
            </div>
            <div className="min-h-[420px] overflow-hidden lg:col-span-5 lg:h-full lg:min-h-0">
              <XaiDrawer
                transaction={selectedTx}
                onAction={handleAnalystAction}
                actionPending={actionPending}
              />
            </div>
          </div>
        );

      case 'audit-settings':
        return (
          <AuditSettingsView
            user={authUser}
            sessionExpiresAt={sessionExpiresAt}
            telemetry={telemetry}
            transactions={transactions}
          />
        );

      case 'live-mempool':
      default:
        return (
          <div className="grid grid-cols-1 gap-3 p-3 lg:h-full lg:min-h-0 lg:grid-cols-12 lg:overflow-hidden">
            <div className="min-h-[320px] overflow-hidden lg:col-span-3 lg:h-full lg:min-h-0">
              <LiveTransactionFeed
                transactions={transactions}
                selectedTxid={selectedTxid}
                onSelect={(tx) => setSelectedTxid(tx.txid)}
                searchQuery={searchQuery}
                wsConnected={wsConnected}
              />
            </div>

            <div className="min-h-[420px] overflow-hidden lg:col-span-6 lg:h-full lg:min-h-0">
              <GraphExplorer
                graph={graph}
                loading={graphLoading}
                hops={hops}
                onHopsChange={setHops}
                onSelectTxid={handlePivotTxid}
              />
            </div>

            <div className="min-h-[420px] overflow-hidden lg:col-span-3 lg:h-full lg:min-h-0">
              <XaiDrawer
                transaction={selectedTx}
                onAction={handleAnalystAction}
                actionPending={actionPending}
              />
            </div>
          </div>
        );
    }
  };

  return (
    <div className="flex h-screen flex-col lg:flex-row bg-[#0B0F19] text-slate-100 overflow-hidden">
      <Sidebar
        telemetry={sidebarTelemetry}
        highRiskAlertCount={telemetry?.high_risk_count ?? 0}
        investigator={investigator}
        onNavigate={handleNavigate}
      />

      <div className="app-bg-circuit flex min-w-0 min-h-0 flex-1 flex-col overflow-hidden">
        <TopTelemetryBar
          telemetry={telemetry}
          wsConnected={wsConnected}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onModeSwitch={(mode) => void handleModeSwitch(mode)}
          onTriggerBurst={handleTriggerBurst}
          burstLoading={burstLoading}
          modeLoading={modeLoading}
          user={authUser}
          sessionExpiresAt={sessionExpiresAt}
          onLogout={handleLogout}
          logoutPending={logoutPending}
        />

        {/* Independently scrollable workspace container */}
        <main className="flex-1 min-h-0 overflow-y-auto">
          {renderWorkspace()}
        </main>

        {/* Subtle Telemetry Footer */}
        <footer className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-[#1F2937] bg-[#0B111E] px-4 py-1.5 text-[10px] text-slate-500">
          <div className="flex items-center gap-2">
            <Shield className="h-3 w-3 text-cyan-500/80" />
            <span>
              External, read-only mempool analytics layer — Bitcoin consensus remains unchanged. Scores represent advisory intelligence for human review.
            </span>
          </div>
          <div className="flex items-center gap-3 font-mono">
            <span>Version: <span className="text-cyan-300">v4.2.0</span></span>
            <span>Bus: <span className="text-slate-300">{telemetry?.kafka_transport ?? 'init'}</span></span>
            <span>Graph: <span className="text-slate-300">{telemetry?.graph_backend ?? 'init'}</span></span>
            <span>Scored: <span className="text-cyan-400">{telemetry?.total_scored ?? 0}</span></span>
          </div>
        </footer>
      </div>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-10 left-1/2 -translate-x-1/2 z-50 rounded-lg border border-cyan-500/40 bg-[#0D1422]/95 px-4 py-2 text-xs font-medium text-cyan-100 shadow-[0_8px_32px_rgba(6,182,212,0.22)] backdrop-blur-md">
          {toast}
        </div>
      )}
    </div>
  );
}
