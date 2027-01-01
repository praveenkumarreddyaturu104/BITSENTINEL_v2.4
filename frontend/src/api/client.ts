import type {
  GraphPayload,
  HealthStatus,
  LiveFeedResponse,
  LoginResponse,
  MempoolTransaction,
  SessionStatus,
  StreamMode,
  Telemetry,
} from '../types/mempool';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? '';

type UnauthorizedListener = () => void;
let unauthorizedListener: UnauthorizedListener | null = null;

export function setUnauthorizedHandler(fn: UnauthorizedListener | null): void {
  unauthorizedListener = fn;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function buildWsUrl(): string {
  const explicit = import.meta.env.VITE_WS_URL as string | undefined;
  if (explicit) return explicit;
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  if (API_BASE) {
    return API_BASE.replace(/^http/i, 'ws') + '/api/transactions/live';
  }
  return `${proto}//${window.location.host}/api/transactions/live`;
}

async function fetchJson<T>(
  path: string,
  init?: RequestInit,
  options?: { notifyOn401?: boolean }
): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    const raw = await resp.text().catch(() => '');
    if (raw) {
      try {
        const parsed = JSON.parse(raw) as { detail?: string; error?: string };
        detail = parsed.detail || parsed.error || raw;
      } catch {
        detail = raw;
      }
    }
    if (resp.status === 401 && options?.notifyOn401 !== false) {
      unauthorizedListener?.();
    }
    throw new ApiError(resp.status, detail || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export async function fetchHealth(): Promise<HealthStatus> {
  return fetchJson<HealthStatus>('/api/health', undefined, { notifyOn401: false });
}

export async function fetchSession(): Promise<SessionStatus> {
  return fetchJson<SessionStatus>('/api/auth/session', undefined, { notifyOn401: false });
}

export async function login(
  username: string,
  password: string,
  rememberMe: boolean
): Promise<LoginResponse> {
  return fetchJson<LoginResponse>(
    '/api/auth/login',
    {
      method: 'POST',
      body: JSON.stringify({
        username,
        password,
        remember_me: rememberMe,
      }),
    },
    { notifyOn401: false }
  );
}

export async function logout(): Promise<{ ok: boolean }> {
  return fetchJson<{ ok: boolean }>(
    '/api/auth/logout',
    { method: 'POST' },
    { notifyOn401: false }
  );
}

export async function fetchLiveTransactions(limit = 100): Promise<LiveFeedResponse> {
  return fetchJson<LiveFeedResponse>(`/api/transactions/live?limit=${limit}`);
}

export async function fetchGraph(txid: string, hops = 2): Promise<GraphPayload> {
  return fetchJson<GraphPayload>(`/api/graph/${encodeURIComponent(txid)}?hops=${hops}`);
}

export async function triggerReplayBurst(burstSize = 12): Promise<{ ok: boolean; burst_count: number; txids: string[] }> {
  return fetchJson('/api/replay/trigger', {
    method: 'POST',
    body: JSON.stringify({ burst_size: burstSize }),
  });
}

export async function switchStreamMode(mode: StreamMode): Promise<{ ok: boolean; mode: StreamMode; telemetry: Telemetry }> {
  return fetchJson('/api/mode', {
    method: 'POST',
    body: JSON.stringify({ mode }),
  });
}

export async function submitAnalystAction(
  txid: string,
  action: 'flag_suspicious' | 'dismiss_false_positive' | 'reopen',
  note = ''
): Promise<{ ok: boolean; transaction: MempoolTransaction }> {
  return fetchJson(`/api/alerts/${encodeURIComponent(txid)}/action`, {
    method: 'POST',
    body: JSON.stringify({ action, note }),
  });
}

export function evidenceDownloadUrl(txid: string): string {
  return `${API_BASE}/api/alerts/${encodeURIComponent(txid)}/evidence`;
}
