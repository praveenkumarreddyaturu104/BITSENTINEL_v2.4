import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2, Shield } from 'lucide-react';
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
import type {
  AuthUser,
  GraphPayload,
  MempoolTransaction,
  StreamMode,
  Telemetry,
  WsMessage,
} from './types/mempool';

const MAX_TX_ITEMS = 160;

export default function App(): React.ReactElement {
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
          // Focus on richest multi-hop high-risk transaction immediately for dramatic forensic graph view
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

  const selectedTx = transactions.find((t) => t.txid === selectedTxid) ?? null;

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

  const handleModeSwitch = async (mode: StreamMode) => {
    if (telemetry?.mode === mode) return;
    setModeLoading(true);
    try {
      const res = await switchStreamMode(mode);
      setTelemetry(res.telemetry);
      showToast(
        mode === 'live'
          ? 'Switched to Live Mempool.space read-only telemetry (with offline fallback).'
          : 'Switched to Deterministic Replay Mode.'
      );
    } catch {
      showToast('Unable to switch stream mode.');
    } finally {
      setModeLoading(false);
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
      <div className="cyber-grid-bg flex min-h-screen flex-col items-center justify-center gap-3 bg-[#090D16] text-slate-300">
        <Loader2 className="h-6 w-6 animate-spin text-cyan-400" />
        <span className="font-mono text-xs text-slate-400">Verifying MempoolSentinel session…</span>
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

  return (
    <div className="flex min-h-screen lg:h-screen flex-col bg-[#090D16] text-slate-100 lg:overflow-hidden">
      <TopTelemetryBar
        telemetry={telemetry}
        wsConnected={wsConnected}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onModeSwitch={handleModeSwitch}
        onTriggerBurst={handleTriggerBurst}
        burstLoading={burstLoading}
        modeLoading={modeLoading}
        user={authUser}
        sessionExpiresAt={sessionExpiresAt}
        onLogout={handleLogout}
        logoutPending={logoutPending}
      />

      {/* Main 3-Column Cyber-Forensic Workspace */}
      <main className="lg:min-h-0 flex-1 grid grid-cols-1 lg:grid-cols-12 gap-3 p-3 lg:overflow-hidden">
        <div className="lg:col-span-3 min-h-[320px] lg:min-h-0 lg:h-full overflow-hidden">
          <LiveTransactionFeed
            transactions={transactions}
            selectedTxid={selectedTxid}
            onSelect={(tx) => setSelectedTxid(tx.txid)}
            searchQuery={searchQuery}
            wsConnected={wsConnected}
          />
        </div>

        <div className="lg:col-span-6 min-h-[420px] lg:min-h-0 lg:h-full overflow-hidden">
          <GraphExplorer
            graph={graph}
            loading={graphLoading}
            hops={hops}
            onHopsChange={setHops}
            onSelectTxid={handlePivotTxid}
          />
        </div>

        <div className="lg:col-span-3 min-h-[420px] lg:min-h-0 lg:h-full overflow-hidden">
          <XaiDrawer
            transaction={selectedTx}
            onAction={handleAnalystAction}
            actionPending={actionPending}
          />
        </div>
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
          <span>Version: <span className="text-cyan-300">v2.4.0</span></span>
          <span>Bus: <span className="text-slate-300">{telemetry?.kafka_transport ?? 'init'}</span></span>
          <span>Graph: <span className="text-slate-300">{telemetry?.graph_backend ?? 'init'}</span></span>
          <span>Scored: <span className="text-cyan-400">{telemetry?.total_scored ?? 0}</span></span>
        </div>
      </footer>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-10 left-1/2 -translate-x-1/2 z-50 rounded-lg border border-cyan-500/40 bg-[#0D1422]/95 px-4 py-2 text-xs font-medium text-cyan-100 shadow-[0_8px_32px_rgba(6,182,212,0.22)] backdrop-blur-md">
          {toast}
        </div>
      )}
    </div>
  );
}
