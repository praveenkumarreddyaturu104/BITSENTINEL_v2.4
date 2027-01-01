import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BrainCircuit,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Network,
  Shield,
  ShieldCheck,
  User,
} from 'lucide-react';
import { ApiError, fetchHealth, login } from '../api/client';
import type { AuthUser, HealthStatus } from '../types/mempool';

interface LoginPageProps {
  demoUsername: string | null;
  sessionNotice?: string | null;
  onLoginSuccess: (user: AuthUser, expiresAt: number) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({
  demoUsername,
  sessionNotice,
  onLoginSuccess,
}) => {
  const [username, setUsername] = useState(demoUsername ?? '');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthOffline, setHealthOffline] = useState(false);

  useEffect(() => {
    if (demoUsername && !username) {
      setUsername(demoUsername);
    }
  }, [demoUsername]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (!active) return;
        setHealth(res);
        setHealthOffline(false);
      })
      .catch(() => {
        if (!active) return;
        setHealthOffline(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const trimmed = username.trim();
    if (!trimmed || !password) {
      setError('Enter both investigator username and password.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await login(trimmed, password, rememberMe);
      onLoginSuccess(res.user, res.expires_at);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setError('Invalid username or password.');
        } else if (err.status === 429) {
          setError(err.message);
        } else {
          setError(`Authentication failed (${err.status}): ${err.message}`);
        }
      } else {
        setError('Unable to reach authentication service. Verify the backend is running.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="app-bg-login relative flex min-h-screen flex-col justify-between overflow-x-hidden text-slate-100">
      {/* Subtle ambient cyan radial glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 overflow-hidden"
      >
        <div className="absolute -left-32 -top-32 h-96 w-96 rounded-full bg-cyan-500/8 blur-3xl" />
        <div className="absolute -bottom-32 right-0 h-96 w-96 rounded-full bg-amber-500/6 blur-3xl" />
      </div>

      {/* Minimal Top Bar */}
      <header className="relative z-10 flex items-center justify-between border-b border-[#1F2937]/80 bg-[#0B111E]/75 px-6 py-3 backdrop-blur-md">
        <div className="flex items-center gap-2.5">
          <img
            src="/assets/logo.png"
            alt="BitSentinel Mempool Surveillance logo"
            className="h-9 w-9 rounded-full object-contain shadow-[0_0_20px_rgba(245,158,11,0.22)]"
          />
          <span
            className="text-sm font-bold tracking-tight text-slate-100"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            Mempool<span className="text-cyan-400">Sentinel</span>
          </span>
          <span className="rounded border border-slate-700/90 bg-slate-800/70 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-cyan-300">
            v{health ? health.version : '4.2.0'}
          </span>
          <span className="hidden sm:inline-flex items-center gap-1 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[9.5px] font-medium uppercase tracking-wider text-cyan-300">
            <ShieldCheck className="h-3 w-3" />
            Read-Only Mempool Telemetry
          </span>
        </div>

        <div className="flex items-center gap-2 font-mono text-[10.5px]">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 ${
              healthOffline
                ? 'border-red-500/35 bg-red-500/10 text-red-300'
                : health
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                : 'border-slate-700 bg-slate-800/60 text-slate-400'
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                healthOffline ? 'bg-red-400' : health ? 'bg-emerald-400' : 'bg-slate-400 animate-pulse'
              }`}
            />
            {healthOffline ? 'API Offline' : health ? 'Engine Online' : 'Checking…'}
          </span>
        </div>
      </header>

      {/* Main Split Forensic Auth Grid */}
      <main className="relative z-10 mx-auto flex w-full max-w-5xl flex-1 items-center px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid w-full grid-cols-1 gap-6 lg:grid-cols-12 lg:items-stretch">
          {/* Left Panel: Telemetry & Architecture Brief */}
          <section className="app-bg-hex relative flex flex-col justify-between overflow-hidden rounded-2xl border border-[#1F2937]/90 p-6 sm:p-8 lg:col-span-7 backdrop-blur-md shadow-[0_20px_60px_rgba(0,0,0,0.45)]">
            <div>
              <div className="flex flex-wrap items-center gap-3">
                <img
                  src="/assets/logo.png"
                  alt="BitSentinel emblem"
                  className="h-14 w-14 shrink-0 rounded-full object-contain drop-shadow-[0_0_18px_rgba(245,158,11,0.3)]"
                />
                <div className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/12 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                  <Lock className="h-3 w-3" />
                  Authorized Investigator Console
                </div>
              </div>

              <h1
                className="mt-4 text-2xl sm:text-3xl font-bold leading-tight tracking-tight text-slate-100"
                style={{ fontFamily: 'var(--font-display)' }}
              >
                Bitcoin Mempool Surveillance &amp;{' '}
                <span className="text-cyan-400">Explainable Forensics</span>
              </h1>
              <p className="mt-3 max-w-xl text-sm leading-relaxed text-slate-400">
                Monitor unconfirmed Bitcoin transactions in real time, trace multi-hop address
                clusters, and review transparent SHAP risk explanations from a single read-only
                command center.
              </p>

              <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <CapabilityCard
                  icon={<Network className="h-4 w-4 text-cyan-400" />}
                  title="GraphSAGE"
                  subtitle="Neighborhood topology deviation scoring"
                />
                <CapabilityCard
                  icon={<BrainCircuit className="h-4 w-4 text-amber-400" />}
                  title="Isolation Forest"
                  subtitle="Fee, value &amp; structural outlier detection"
                />
                <CapabilityCard
                  icon={<Activity className="h-4 w-4 text-red-400" />}
                  title="LSTM + SHAP"
                  subtitle="Burst velocity &amp; reason-code attribution"
                />
              </div>
            </div>

            {/* Live Public Health Strip */}
            <div className="mt-7 grid grid-cols-2 gap-2.5 rounded-xl border border-[#1F2937] bg-[#111827]/80 p-3.5 sm:grid-cols-4">
              <StatusMetric
                label="Stream Mode"
                value={health ? health.mode.toUpperCase() : '—'}
                accent="text-cyan-300"
              />
              <StatusMetric
                label="Models"
                value={health ? (health.models_loaded ? 'LOADED' : 'INIT') : '—'}
                accent={health?.models_loaded ? 'text-emerald-300' : 'text-slate-300'}
              />
              <StatusMetric
                label="Graph Store"
                value={health ? health.graph_backend.replace('embedded_', '') : '—'}
                accent="text-slate-200"
              />
              <StatusMetric
                label="Scored Txs"
                value={health ? String(health.processed_transactions) : '—'}
                accent="text-cyan-300"
              />
            </div>
          </section>

          {/* Right Panel: Sign-In Form Card */}
          <section className="flex flex-col justify-center rounded-2xl border border-[#1F2937]/90 bg-[#0D1322]/90 backdrop-blur-xl p-6 sm:p-8 shadow-[0_20px_60px_rgba(0,0,0,0.55)] lg:col-span-5">
            <div className="mb-6">
              <h2
                className="text-xl font-bold tracking-tight text-slate-100"
                style={{ fontFamily: 'var(--font-display)' }}
              >
                Investigator Sign In
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                Authenticate to unlock live telemetry, graph inspection, and analyst triage actions.
              </p>
            </div>

            {sessionNotice && !error && (
              <div
                role="status"
                className="mb-4 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2.5 text-xs text-amber-200"
              >
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                <span>{sessionNotice}</span>
              </div>
            )}

            {error && (
              <div
                role="alert"
                data-testid="login-error"
                className="mb-4 flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-500/12 px-3 py-2.5 text-xs text-red-200"
              >
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              <div>
                <label
                  htmlFor="login-username"
                  className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-300"
                >
                  Username
                </label>
                <div className="relative">
                  <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                  <input
                    id="login-username"
                    name="username"
                    type="text"
                    autoComplete="username"
                    autoFocus={!demoUsername}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="Enter investigator username"
                    className="w-full rounded-lg border border-[#1F2937] bg-[#0B111E] py-2.5 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 transition focus:border-cyan-500/70 focus:outline-none focus:ring-2 focus:ring-cyan-500/25 font-mono"
                    disabled={submitting}
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-300"
                >
                  Password
                </label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                  <input
                    id="login-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    autoFocus={Boolean(demoUsername)}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter password"
                    className="w-full rounded-lg border border-[#1F2937] bg-[#0B111E] py-2.5 pl-9 pr-10 text-sm text-slate-100 placeholder-slate-500 transition focus:border-cyan-500/70 focus:outline-none focus:ring-2 focus:ring-cyan-500/25 font-mono"
                    disabled={submitting}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-500 transition hover:text-cyan-300 cursor-pointer"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between pt-0.5">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-400 select-none">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-[#334155] bg-[#0B111E] accent-cyan-500"
                    disabled={submitting}
                  />
                  Keep session active (7 days)
                </label>
                <span className="font-mono text-[10px] text-slate-500">HttpOnly Cookie</span>
              </div>

              <button
                type="submit"
                disabled={submitting}
                data-testid="login-submit"
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-cyan-400/60 bg-cyan-500/20 px-4 py-2.5 text-sm font-semibold text-cyan-100 shadow-[0_0_24px_rgba(6,182,212,0.22)] transition hover:bg-cyan-500/30 hover:text-white disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin text-cyan-300" />
                    Verifying Credentials…
                  </>
                ) : (
                  <>
                    <ShieldCheck className="h-4 w-4 text-cyan-300" />
                    Sign In to Command Center
                  </>
                )}
              </button>
            </form>

            {demoUsername && (
              <div className="mt-5 rounded-lg border border-[#1F2937] bg-[#0B111E] px-3 py-2.5 text-[11px] text-slate-400">
                <div className="flex items-center justify-between">
                  <span className="uppercase tracking-wider text-[9.5px] font-semibold text-slate-500">
                    Local Account
                  </span>
                  <span className="font-mono text-cyan-300">{demoUsername}</span>
                </div>
                <p className="mt-1 text-[10.5px] leading-snug text-slate-500">
                  Credentials are stored with salted PBKDF2-SHA256 hashing in the local backend
                  store. Configure <code className="text-slate-300">AUTH_DEMO_PASSWORD</code> in{' '}
                  <code className="text-slate-300">.env</code>.
                </p>
              </div>
            )}
          </section>
        </div>
      </main>

      {/* Footer */}
      <footer className="relative z-10 flex flex-wrap items-center justify-between gap-2 border-t border-[#1F2937]/80 bg-[#0B111E]/90 px-6 py-2 text-[10px] text-slate-500">
        <div className="flex items-center gap-2">
          <Shield className="h-3 w-3 text-cyan-500/80" />
          <span>
            External, read-only mempool analytics layer — Bitcoin consensus remains unchanged.
            Scores represent advisory intelligence for human review.
          </span>
        </div>
        <span className="font-mono text-slate-400">
          MempoolSentinel v{health ? health.version : '4.2.0'}
        </span>
      </footer>
    </div>
  );
};

const CapabilityCard: React.FC<{
  icon: React.ReactNode;
  title: string;
  subtitle: string;
}> = ({ icon, title, subtitle }) => (
  <div className="rounded-xl border border-[#1F2937] bg-[#111827]/90 p-3">
    <div className="flex items-center gap-2">
      {icon}
      <span className="text-xs font-semibold text-slate-100">{title}</span>
    </div>
    <p className="mt-1.5 text-[11px] leading-snug text-slate-400">{subtitle}</p>
  </div>
);

const StatusMetric: React.FC<{ label: string; value: string; accent: string }> = ({
  label,
  value,
  accent,
}) => (
  <div className="min-w-0">
    <div className="text-[9px] uppercase tracking-wider text-slate-500">{label}</div>
    <div className={`mt-0.5 truncate font-mono text-xs font-semibold ${accent}`}>{value}</div>
  </div>
);
