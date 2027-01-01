import React, { useEffect, useRef, useState } from 'react';
import cytoscape, { type Core, type LayoutOptions } from 'cytoscape';
import dagre from 'cytoscape-dagre';
import {
  ZoomIn,
  ZoomOut,
  Maximize2,
  Minimize2,
  Scan,
  RotateCcw,
  GitFork,
  Network,
  Copy,
  Check,
  X,
} from 'lucide-react';
import type { GraphNodeData, GraphPayload } from '../types/mempool';

// Register cytoscape-dagre once at module scope
cytoscape.use(dagre);

type LayoutKind = 'dagre' | 'cose';

interface GraphExplorerProps {
  graph: GraphPayload | null;
  loading: boolean;
  hops: number;
  onHopsChange: (hops: number) => void;
  onSelectTxid?: (txid: string) => void;
}

const TX_ICON_SVG = encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 3h5v5"/><path d="M4 20L21 3"/><path d="M21 16v5h-5"/><path d="M15 15l6 6"/><path d="M4 4l5 5"/></svg>`
);

const ADDR_ICON_SVG = encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M6 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/></svg>`
);

function buildLayoutOptions(kind: LayoutKind): LayoutOptions {
  if (kind === 'dagre') {
    return {
      name: 'dagre',
      rankDir: 'LR',
      nodeSep: 42,
      edgeSep: 18,
      rankSep: 88,
      ranker: 'network-simplex',
      fit: true,
      padding: 54,
      animate: true,
      animationDuration: 300,
    } as unknown as LayoutOptions;
  }
  return {
    name: 'cose',
    idealEdgeLength: () => 96,
    nodeOverlap: 24,
    nodeRepulsion: () => 6800,
    gravity: 0.45,
    fit: true,
    padding: 54,
    animate: true,
    animationDuration: 350,
  } as unknown as LayoutOptions;
}

export const GraphExplorer: React.FC<GraphExplorerProps> = ({
  graph,
  loading,
  hops,
  onHopsChange,
  onSelectTxid,
}) => {
  const sectionRef = useRef<HTMLElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const [layoutKind, setLayoutKind] = useState<LayoutKind>('dagre');
  const [selectedNode, setSelectedNode] = useState<GraphNodeData | null>(null);
  const [copied, setCopied] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Initialize Cytoscape once
  useEffect(() => {
    if (!containerRef.current) return;

    const cy = cytoscape({
      container: containerRef.current,
      elements: [],
      minZoom: 0.25,
      maxZoom: 3.2,
      wheelSensitivity: 0.22,
      style: [
        {
          selector: 'node',
          style: {
            'label': 'data(label)',
            'color': '#cbd5e1',
            'font-family': 'JetBrains Mono, monospace',
            'font-size': '9px',
            'text-valign': 'bottom',
            'text-halign': 'center',
            'text-margin-y': 6,
            'text-background-color': '#090D16',
            'text-background-opacity': 0.8,
            'text-background-padding': '2px',
            'text-background-shape': 'roundrectangle',
            'background-fit': 'contain',
            'background-width': '48%',
            'background-height': '48%',
            'border-width': 2,
          },
        },
        {
          selector: 'node[type = "transaction"]',
          style: {
            'shape': 'round-rectangle',
            'width': 38,
            'height': 32,
            'background-color': '#0f2537',
            'background-image': `data:image/svg+xml;utf8,${TX_ICON_SVG}`,
            'border-color': '#06B6D4',
          },
        },
        {
          selector: 'node[type = "address"]',
          style: {
            'shape': 'ellipse',
            'width': 30,
            'height': 30,
            'background-color': '#111827',
            'background-image': `data:image/svg+xml;utf8,${ADDR_ICON_SVG}`,
            'border-color': '#38bdf8',
          },
        },
        {
          selector: 'node[severity = "MEDIUM"]',
          style: {
            'border-color': '#F59E0B',
            'background-color': '#2b1e0a',
            'color': '#fde68a',
          },
        },
        {
          selector: 'node[severity = "HIGH"]',
          style: {
            'border-color': '#EF4444',
            'background-color': '#2e1116',
            'color': '#fecaca',
            'border-width': 2.5,
          },
        },
        {
          selector: 'node[?is_focus]',
          style: {
            'width': 50,
            'height': 42,
            'border-width': 3.5,
            'font-size': '10px',
            'font-weight': 'bold',
            'color': '#ffffff',
            'z-index': 20,
          },
        },
        {
          selector: 'node:selected',
          style: {
            'overlay-color': '#06B6D4',
            'overlay-opacity': 0.22,
            'overlay-padding': 6,
          },
        },
        {
          selector: 'edge',
          style: {
            'width': 1.6,
            'line-color': '#334155',
            'target-arrow-color': '#475569',
            'target-arrow-shape': 'triangle',
            'arrow-scale': 0.85,
            'curve-style': 'bezier',
            'opacity': 0.85,
          },
        },
        {
          selector: 'edge[rel = "SPENDS"]',
          style: {
            'line-color': '#0891b2',
            'target-arrow-color': '#06B6D4',
            'line-style': 'solid',
            'width': 2.2,
          },
        },
        {
          selector: 'edge[?anomalous]',
          style: {
            'line-color': '#EF4444',
            'target-arrow-color': '#EF4444',
            'line-style': 'dashed',
            'line-dash-pattern': [6, 3],
            'width': 2.4,
            'opacity': 0.95,
          },
        },
        {
          selector: 'edge:selected',
          style: {
            'label': 'data(label)',
            'color': '#e2e8f0',
            'font-family': 'JetBrains Mono, monospace',
            'font-size': '9px',
            'text-background-color': '#090D16',
            'text-background-opacity': 0.9,
            'text-background-padding': '2px',
          },
        },
      ],
    });

    cy.on('tap', 'node', (evt) => {
      const data = evt.target.data() as GraphNodeData;
      setSelectedNode(data);
    });

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        setSelectedNode(null);
      }
    });

    cyRef.current = cy;

    const ro = new ResizeObserver(() => {
      cy.resize();
    });
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, []);

  // Update elements + layout whenever graph payload or layout mode changes
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.batch(() => {
      cy.elements().remove();
      if (graph && graph.nodes.length > 0) {
        cy.add([...graph.nodes, ...graph.edges]);
      }
    });

    if (graph && graph.nodes.length > 0) {
      const focusNode = graph.nodes.find((n) => n.data.is_focus)?.data ?? null;
      setSelectedNode(focusNode);
      const layout = cy.layout(buildLayoutOptions(layoutKind));
      layout.on('layoutstop', () => {
        if (cy.zoom() > 1.35) {
          cy.zoom(1.35);
          cy.center();
        }
      });
      layout.run();
    } else {
      setSelectedNode(null);
    }
  }, [graph, layoutKind]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  };

  const handleFit = () => {
    cyRef.current?.fit(undefined, 40);
  };

  const handleReset = () => {
    const cy = cyRef.current;
    if (!cy || !graph || graph.nodes.length === 0) return;
    cy.layout(buildLayoutOptions(layoutKind)).run();
  };

  const toggleFullscreen = async () => {
    const next = !isFullscreen;
    setIsFullscreen(next);
    try {
      if (next && sectionRef.current && !document.fullscreenElement) {
        await sectionRef.current.requestFullscreen?.();
      } else if (!next && document.fullscreenElement) {
        await document.exitFullscreen?.();
      }
    } catch {
      // Fallback CSS fixed-inset fullscreen still works in webviews/iframes
    }
  };

  useEffect(() => {
    const onFullscreenChange = () => {
      if (!document.fullscreenElement) {
        setIsFullscreen((prev) => (prev ? false : prev));
      }
    };
    const onKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === 'Escape' && isFullscreen) {
        setIsFullscreen(false);
        if (document.fullscreenElement) {
          document.exitFullscreen?.().catch(() => {});
        }
      }
    };
    document.addEventListener('fullscreenchange', onFullscreenChange);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('fullscreenchange', onFullscreenChange);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isFullscreen]);

  // Refit Cytoscape canvas cleanly after entering or exiting fullscreen
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const raf = window.requestAnimationFrame(() => {
      cy.resize();
      if (cy.elements().length > 0) {
        cy.fit(undefined, isFullscreen ? 56 : 40);
      }
    });
    const timer = window.setTimeout(() => {
      cy.resize();
      if (cy.elements().length > 0) {
        cy.fit(undefined, isFullscreen ? 56 : 40);
      }
    }, 150);
    return () => {
      window.cancelAnimationFrame(raf);
      window.clearTimeout(timer);
    };
  }, [isFullscreen]);

  const handleCopyId = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <section
      ref={sectionRef}
      data-fullscreen={isFullscreen ? 'true' : 'false'}
      className={
        isFullscreen
          ? 'fixed inset-0 z-50 flex h-screen w-screen flex-col bg-[#090D16] overflow-hidden'
          : 'relative flex h-full min-h-0 flex-col rounded-xl border border-[#1F2937] bg-[#111827] overflow-hidden'
      }
    >
      {/* Top Toolbar */}
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-b border-[#1F2937] bg-[#0D1422] px-3 py-2">
        <div className="flex items-center gap-2 min-w-0">
          <Network className="h-3.5 w-3.5 text-cyan-400 shrink-0" />
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200 truncate">
            Multi-Hop Graph Explorer
          </h2>
          {graph?.summary && (
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded border border-[#1F2937] bg-[#111827] px-2 py-0.5 font-mono text-[10px] text-slate-400">
              <span>{graph.summary.node_count}N</span>
              <span className="text-slate-600">/</span>
              <span>{graph.summary.edge_count}E</span>
              {graph.summary.anomalous_edges > 0 && (
                <>
                  <span className="text-slate-600">•</span>
                  <span className="text-red-300">{graph.summary.anomalous_edges} anom</span>
                </>
              )}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {/* Hop selector */}
          <div className="inline-flex rounded-md border border-[#1F2937] bg-[#090D16] p-0.5">
            {[1, 2, 3].map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => onHopsChange(h)}
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-medium transition cursor-pointer ${
                  hops === h
                    ? 'bg-cyan-500/20 text-cyan-300'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {h}H
              </button>
            ))}
          </div>

          {/* Layout switcher */}
          <div className="inline-flex rounded-md border border-[#1F2937] bg-[#090D16] p-0.5">
            <button
              type="button"
              onClick={() => setLayoutKind('dagre')}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-medium transition cursor-pointer ${
                layoutKind === 'dagre'
                  ? 'bg-[#1F2937] text-cyan-300'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <GitFork className="h-3 w-3" />
              Dagre
            </button>
            <button
              type="button"
              onClick={() => setLayoutKind('cose')}
              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-medium transition cursor-pointer ${
                layoutKind === 'cose'
                  ? 'bg-[#1F2937] text-cyan-300'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Network className="h-3 w-3" />
              CoSE
            </button>
          </div>

          {/* Zoom / Fit Controls */}
          <div className="inline-flex items-center rounded-md border border-[#1F2937] bg-[#090D16]">
            <button
              type="button"
              onClick={() => handleZoom(1.25)}
              title="Zoom in"
              className="p-1 text-slate-400 hover:text-cyan-300 transition cursor-pointer"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => handleZoom(0.8)}
              title="Zoom out"
              className="p-1 text-slate-400 hover:text-cyan-300 transition cursor-pointer"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={handleFit}
              title="Fit graph"
              aria-label="Fit graph"
              className="p-1 text-slate-400 hover:text-cyan-300 transition cursor-pointer"
            >
              <Scan className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={handleReset}
              title="Reset layout"
              aria-label="Reset layout"
              className="p-1 text-slate-400 hover:text-cyan-300 transition cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => void toggleFullscreen()}
              title={isFullscreen ? 'Exit fullscreen (Esc)' : 'Fullscreen graph'}
              aria-label={isFullscreen ? 'Exit fullscreen' : 'Fullscreen graph'}
              aria-pressed={isFullscreen}
              data-testid="graph-fullscreen-btn"
              className={`border-l border-[#1F2937] p-1 transition cursor-pointer ${
                isFullscreen
                  ? 'bg-cyan-500/20 text-cyan-300 hover:bg-cyan-500/30'
                  : 'text-slate-400 hover:text-cyan-300'
              }`}
            >
              {isFullscreen ? (
                <Minimize2 className="h-3.5 w-3.5" />
              ) : (
                <Maximize2 className="h-3.5 w-3.5" />
              )}
            </button>
          </div>
          {isFullscreen && (
            <button
              type="button"
              onClick={() => void toggleFullscreen()}
              className="inline-flex items-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-500/25 cursor-pointer"
            >
              <X className="h-3 w-3" />
              Exit (Esc)
            </button>
          )}
        </div>
      </div>

      {/* Cytoscape Canvas */}
      <div className="relative min-h-0 flex-1 cyber-grid-bg">
        <div ref={containerRef} className="h-full w-full" data-testid="cytoscape-canvas" />

        {loading && (
          <div className="pointer-events-none absolute right-3 top-3 rounded-md border border-cyan-500/30 bg-[#0B111E]/90 px-2.5 py-1 text-[10px] font-medium text-cyan-300">
            Tracing neighborhood…
          </div>
        )}

        {(!graph || graph.nodes.length === 0) && !loading && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6 text-center text-xs text-slate-500">
            Select a transaction in the live feed to inspect its multi-hop address and spending graph.
          </div>
        )}

        {/* Legend Pill */}
        <div className="pointer-events-none absolute left-3 top-3 flex flex-wrap items-center gap-2.5 rounded-lg border border-[#1F2937] bg-[#0B111E]/85 px-2.5 py-1.5 text-[10px] text-slate-300 backdrop-blur-sm">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-3 rounded-[2px] border border-cyan-400 bg-cyan-950" />
            Tx
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full border border-sky-400 bg-slate-900" />
            Address
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3.5 bg-slate-500" />
            Normal Flow
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-3.5 border-t-2 border-dashed border-red-500" />
            Anomalous Edge
          </span>
        </div>

        {/* Selected Node Floating Inspector */}
        {selectedNode && (
          <div className="absolute bottom-3 left-3 max-w-xs rounded-lg border border-[#1F2937] bg-[#0B111E]/95 p-2.5 shadow-xl backdrop-blur-md">
            <div className="flex items-start justify-between gap-2">
              <div>
                <span className="text-[9px] uppercase tracking-wider text-slate-500">
                  {selectedNode.type === 'transaction' ? 'Transaction Node' : 'Address Node'} • Hop {selectedNode.hop}
                </span>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <span className="font-mono text-[11px] font-semibold text-slate-100">
                    {selectedNode.label}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleCopyId(selectedNode.txid || selectedNode.address || selectedNode.id)}
                    className="text-slate-400 hover:text-cyan-300 cursor-pointer"
                    title="Copy identifier"
                  >
                    {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                  </button>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedNode(null)}
                className="text-slate-500 hover:text-slate-300 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[10px] font-mono text-slate-300">
              <span>Risk: <strong className={selectedNode.severity === 'HIGH' ? 'text-red-300' : selectedNode.severity === 'MEDIUM' ? 'text-amber-300' : 'text-cyan-300'}>{selectedNode.risk_score.toFixed(1)}</strong></span>
              <span>Deg: <strong>{selectedNode.degree}</strong></span>
              {selectedNode.value_btc != null && <span>{selectedNode.value_btc.toFixed(3)} BTC</span>}
              {selectedNode.fee_rate != null && <span>{selectedNode.fee_rate.toFixed(1)} sat/vB</span>}
            </div>
            {selectedNode.type === 'transaction' &&
              selectedNode.txid &&
              !selectedNode.is_focus &&
              onSelectTxid && (
                <button
                  type="button"
                  onClick={() => onSelectTxid(selectedNode.txid!)}
                  className="mt-2 w-full rounded border border-cyan-500/30 bg-cyan-500/10 py-1 text-[10px] font-semibold text-cyan-300 hover:bg-cyan-500/20 cursor-pointer"
                >
                  Pivot Investigation Here
                </button>
              )}
          </div>
        )}
      </div>
    </section>
  );
};
