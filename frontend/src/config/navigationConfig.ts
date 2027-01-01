import {
  Activity,
  ShieldAlert,
  Share2,
  Search,
  FileCode2,
  Cpu,
  History,
  Settings,
} from 'lucide-react';
import type { NavGroup } from '../types/navigation';

export const NAVIGATION_GROUPS: NavGroup[] = [
  {
    id: 'surveillance-triage',
    title: 'Surveillance & Triage',
    items: [
      {
        id: 'live-mempool',
        label: 'Live Mempool Feed',
        href: '/mempool',
        icon: Activity,
        description: 'Real-time unconfirmed transaction stream & risk ranking',
      },
      {
        id: 'high-risk-alerts',
        label: 'High-Risk Alerts',
        href: '/alerts',
        icon: ShieldAlert,
        badgeVariant: 'critical',
        description: 'Priority queue of flagged pre-confirmation anomalies',
      },
      {
        id: 'graph-explorer',
        label: 'Graph Explorer',
        href: '/graph',
        icon: Share2,
        description: 'Neo4j & Cytoscape multi-hop neighborhood inspection',
      },
      {
        id: 'tx-search',
        label: 'Tx / Address Drill-Down',
        href: '/search',
        icon: Search,
        description: 'Inspect specific tx hashes, UTXO paths, and addresses',
      },
    ],
  },
  {
    id: 'ai-explainability',
    title: 'AI & Explainability',
    items: [
      {
        id: 'xai-reasons',
        label: 'XAI Reason Codes',
        href: '/xai',
        icon: FileCode2,
        description: 'SHAP attributions and plain-language alert evidence',
      },
      {
        id: 'model-telemetry',
        label: 'Multi-View Models',
        href: '/models',
        icon: Cpu,
        description: 'GraphSAGE, Isolation Forest & LSTM signal agreement',
      },
      {
        id: 'case-history',
        label: 'Case History & HITL',
        href: '/history',
        icon: History,
        description: 'Investigator decisions & human-in-the-loop feedback labels',
      },
    ],
  },
  {
    id: 'governance',
    title: 'System & Governance',
    items: [
      {
        id: 'audit-settings',
        label: 'Audit Logs & Thresholds',
        href: '/settings',
        icon: Settings,
        description: 'RBAC controls, risk thresholds, and action audit trail',
      },
    ],
  },
];
