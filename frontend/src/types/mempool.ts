export type Severity = 'LOW' | 'MEDIUM' | 'HIGH';
export type TxStatus = 'open' | 'flagged' | 'dismissed';
export type StreamMode = 'live' | 'replay';

export interface ReasonCode {
  code: string;
  detail: string;
}

export interface ModelScores {
  graphsage: number;
  isolation_forest: number;
  lstm: number;
}

export interface ShapContribution {
  feature: string;
  label: string;
  view: 'feature' | 'graph' | 'temporal' | string;
  value: number;
  baseline_mean: number;
  z_score: number;
  contribution: number;
  direction: 'risk' | 'normal';
}

export interface AnalystAuditEntry {
  txid: string;
  action: 'flag_suspicious' | 'dismiss_false_positive' | 'reopen';
  status: TxStatus;
  note: string;
  analyst?: string;
  recorded_at: number;
}

export interface AuthUser {
  username: string;
  display_name: string;
  role: string;
  created_at: number;
  last_login_at: number | null;
}

export interface SessionStatus {
  authenticated: boolean;
  user: AuthUser | null;
  expires_at: number | null;
  demo_username: string | null;
  read_only_telemetry: boolean;
}

export interface LoginResponse {
  ok: boolean;
  user: AuthUser;
  expires_at: number;
  token_type: string;
  access_token: string;
}

export interface HealthStatus {
  status: string;
  service: string;
  read_only_telemetry: boolean;
  mode: StreamMode;
  kafka_transport: string;
  graph_backend: string;
  models_loaded: boolean;
  processed_transactions: number;
  version: string;
}

export interface MempoolTransaction {
  txid: string;
  timestamp: number;
  source: string;
  scenario: string;
  total_value_btc: number;
  fee_sats: number;
  fee_rate_sat_vb: number;
  vin_count: number;
  vout_count: number;
  vsize_vb: number;
  input_addresses: string[];
  output_addresses: string[];
  parent_txids: string[];
  features: Record<string, number>;
  temporal_series: number[];
  risk_score: number;
  severity: Severity;
  primary_reason_code: string;
  reason_codes: ReasonCode[];
  model_scores: ModelScores;
  explanation: string;
  shap_contributions: ShapContribution[];
  advisory_notice: string;
  latency_ms: number;
  status: TxStatus;
  analyst_notes: AnalystAuditEntry[];
}

export interface Telemetry {
  tps: number;
  active_unconfirmed_tx: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  under_1s_ratio: number;
  total_scored: number;
  high_risk_count: number;
  medium_risk_count: number;
  flagged_count: number;
  mode: StreamMode;
  live_connected: boolean;
  read_only_telemetry: boolean;
  kafka_transport: string;
  graph_backend: string;
  drift?: {
    mean_risk: number;
    std_risk: number;
    samples: number;
  };
  model_metrics?: Record<
    string,
    {
      precision: number;
      recall: number;
      f1: number;
      roc_auc: number;
      false_positive_rate: number;
    }
  >;
}

export interface GraphNodeData {
  id: string;
  label: string;
  type: 'transaction' | 'address';
  is_focus: boolean;
  hop: number;
  risk_score: number;
  severity: Severity;
  txid?: string | null;
  address?: string | null;
  value_btc?: number | null;
  fee_rate?: number | null;
  reason_code?: string | null;
  degree: number;
}

export interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  rel: string;
  value_btc: number;
  anomalous: boolean;
  label: string;
}

export interface GraphPayload {
  focus_txid: string;
  hops: number;
  nodes: Array<{ data: GraphNodeData }>;
  edges: Array<{ data: GraphEdgeData }>;
  summary: {
    node_count: number;
    edge_count: number;
    anomalous_edges: number;
    backend?: string;
  };
}

export interface LiveFeedResponse {
  transactions: MempoolTransaction[];
  telemetry: Telemetry;
  read_only: boolean;
}

export interface WsMessage {
  type: 'snapshot' | 'transaction' | 'alert_update' | 'telemetry' | 'heartbeat' | 'pong';
  transactions?: MempoolTransaction[];
  data?: MempoolTransaction;
  telemetry?: Telemetry;
}
