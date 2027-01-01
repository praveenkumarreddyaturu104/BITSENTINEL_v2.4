import type { LucideIcon } from 'lucide-react';

export type NavRouteId =
  | 'live-mempool'
  | 'high-risk-alerts'
  | 'graph-explorer'
  | 'tx-search'
  | 'xai-reasons'
  | 'model-telemetry'
  | 'case-history'
  | 'audit-settings';

export type DataSourceMode = 'zmq-kafka' | 'public-api' | 'deterministic-replay';

export type StreamHealthStatus = 'connected' | 'degraded' | 'disconnected' | 'replaying';

export interface StreamTelemetry {
  source: DataSourceMode;
  status: StreamHealthStatus;
  txPerSecond: number;
  kafkaLagMs: number;
}

export interface NavItem {
  id: NavRouteId;
  label: string;
  href: string;
  icon: LucideIcon;
  badgeCount?: number;
  badgeVariant?: 'critical' | 'info';
  disabled?: boolean;
  description?: string;
}

export interface NavGroup {
  id: string;
  title: string;
  items: NavItem[];
}

export interface InvestigatorProfile {
  name: string;
  role: 'Lead Investigator' | 'AML Analyst' | 'Read-Only Auditor';
  nodeId: string;
}
