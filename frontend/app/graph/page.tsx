"use client";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { api, errMsg } from "@/lib/api";
import { CARD_TYPES, TYPE_COLOR, type GraphEdge, type GraphNode } from "@/lib/types";
import { forceLayout } from "@/lib/layout";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorBox, Modal, StatusBadge, TypeChip } from "@/components/ui";

interface GraphData_ {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

type NData = { title: string; type: string; sources: number; dim: boolean; hit: boolean };

function CardNode({ data, selected }: NodeProps<Node<NData>>) {
  const c = TYPE_COLOR[data.type] ?? "#64748b";
  return (
    <div
      className="max-w-[190px] rounded-md px-2.5 py-1.5 text-xs shadow-sm"
      style={{
        background: "var(--panel)",
        color: "var(--fg)",
        border: `2px solid ${selected || data.hit ? "var(--accent)" : c}`,
        borderTop: `6px solid ${c}`,
        opacity: data.dim ? 0.3 : 1,
        boxShadow: selected ? "0 0 0 3px color-mix(in srgb, var(--accent) 35%, transparent)" : undefined,
      }}
    >
      <Handle type="target" position={Position.Top} />
      <div className="font-semibold leading-tight">{data.title.length > 46 ? data.title.slice(0, 44) + "…" : data.title}</div>
      <div className="muted mt-0.5 text-[10px]">
        {data.type} · {data.sources} src
      </div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
const nodeTypes = { card: CardNode };

function GraphView() {
  const sp = useSearchParams();
  const { stackId, openCard } = useApp();
  const documentId = /^\d+$/.test(sp.get("document") ?? "") ? sp.get("document") : null;
  const [data, setData] = useState<(GraphData_ & { document?: { id: number; filename: string } }) | null>(null);
  const [types, setTypes] = useState<Set<string>>(new Set(CARD_TYPES));
  const [showSuggested, setShowSuggested] = useState(true);
  const [search, setSearch] = useState("");
  const [sel, setSel] = useState<{ kind: "node"; id: number } | { kind: "edge"; id: number } | null>(null);
  const [pending, setPending] = useState<{ source: number; target: number } | null>(null);
  const [label, setLabel] = useState("related to");
  const [error, setError] = useState<string | null>(null);
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<NData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({ include_suggested: String(showSuggested) });
      // A document graph is scoped by the document alone (the API returns its own stack info).
      if (documentId) params.set("document_id", documentId);
      else if (stackId) params.set("stack_id", String(stackId));
      if (types.size < CARD_TYPES.length) params.set("types", [...types].join(","));
      setData(await api<GraphData_ & { document?: { id: number; filename: string } }>(`/graph?${params}`));
      setError(null);
    } catch (e) {
      setError(errMsg(e));
    }
  }, [stackId, documentId, showSuggested, types]);
  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    const f = sp.get("focus");
    if (f) setSel({ kind: "node", id: Number(f) });
  }, [sp]);

  const byId = useMemo(() => new Map((data?.nodes ?? []).map((n) => [n.id, n])), [data]);
  const idKey = useMemo(() => (data?.nodes ?? []).map((n) => n.id).join(","), [data]);

  // Layout only when the set of nodes changes, so edits to edges don't reshuffle the picture.
  useEffect(() => {
    if (!data) return;
    const pos = forceLayout(
      data.nodes.map((n) => n.id),
      data.edges,
    );
    setNodes(
      data.nodes.map((n) => ({
        id: String(n.id),
        type: "card",
        position: pos[n.id],
        data: { title: n.title, type: n.card_type, sources: n.source_count, dim: false, hit: false },
      })),
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [idKey]);

  const q = search.trim().toLowerCase();
  useEffect(() => {
    setNodes((ns) =>
      ns.map((n) => {
        const t = String(byId.get(Number(n.id))?.title ?? "").toLowerCase();
        const hit = !!q && t.includes(q);
        return { ...n, selected: sel?.kind === "node" && String(sel.id) === n.id, data: { ...n.data, hit, dim: !!q && !hit } };
      }),
    );
  }, [q, sel, byId, setNodes, idKey]);

  useEffect(() => {
    setEdges(
      (data?.edges ?? []).map((e) => ({
        id: `e${e.id}`,
        source: String(e.source),
        target: String(e.target),
        label: e.label,
        animated: e.status === "suggested",
        selected: sel?.kind === "edge" && sel.id === e.id,
        markerEnd: { type: MarkerType.ArrowClosed },
        style: { strokeDasharray: e.status === "suggested" ? "6 4" : undefined, strokeWidth: e.status === "approved" ? 2 : 1.4, stroke: e.status === "approved" ? "var(--fg)" : "var(--muted)" },
        labelStyle: { fontSize: 10, fill: "var(--fg)" },
        labelBgStyle: { fill: "var(--panel)" },
        interactionWidth: 18,
      })),
    );
  }, [data, sel, setEdges]);

  const onConnect = (c: Connection) => c.source && c.target && c.source !== c.target && setPending({ source: Number(c.source), target: Number(c.target) });

  async function createEdge() {
    if (!pending) return;
    try {
      await api("/relationships", { method: "POST", json: { source_card_id: pending.source, target_card_id: pending.target, label } });
      setPending(null);
      setLabel("related to");
      await load();
    } catch (e) {
      setError(errMsg(e));
      setPending(null);
    }
  }
  async function approveAll() {
    if (!stackId || documentId) return;
    try {
      const r = await api<{ approved: number }>(`/relationships/approve-all?stack_id=${stackId}`, { method: "POST" });
      setError(null);
      await load();
      alert(`${r.approved} suggested relationship(s) approved.`);
    } catch (e) {
      setError(errMsg(e));
    }
  }

  const selEdge = sel?.kind === "edge" ? data?.edges.find((e) => e.id === sel.id) : undefined;
  const selNode = sel?.kind === "node" ? byId.get(sel.id) : undefined;
  const suggestedCount = data?.edges.filter((e) => e.status === "suggested").length ?? 0;

  return (
    <div className="mx-auto max-w-[1500px] space-y-3">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">{documentId ? `Knowledge graph: ${data?.document?.filename ?? `document ${documentId}`}` : "Knowledge graph"}</h1>
          <p className="muted text-sm">
            {data ? `${data.nodes.length} cards · ${data.edges.length} relationships` : "Loading…"}. Dashed animated edges are AI suggestions waiting for your review. Drag from one card’s bottom handle to another to link them.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input className="input !w-48" placeholder="Highlight card…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Highlight cards by title" />
          <label className="chip cursor-pointer">
            <input type="checkbox" checked={showSuggested} onChange={(e) => setShowSuggested(e.target.checked)} /> show suggestions
          </label>
          {documentId && (
            <Link className="btn" href="/graph">
              View full graph
            </Link>
          )}
          <button className="btn" disabled={!!documentId || !stackId || suggestedCount === 0} title={documentId ? "Bulk approval works on a whole stack. Open the full graph, or approve edges one by one here." : stackId ? "Approve every suggestion in this stack" : "Select a stack in the sidebar to approve in bulk"} onClick={approveAll}>
            Approve all suggested ({suggestedCount})
          </button>
        </div>
      </header>
      <ErrorBox message={error} onClose={() => setError(null)} />
      <div className="flex flex-wrap gap-1.5" aria-label="Filter by card type">
        {CARD_TYPES.map((t) => (
          <button
            key={t}
            className="chip"
            aria-pressed={types.has(t)}
            style={types.has(t) ? { background: TYPE_COLOR[t], color: "#fff", borderColor: TYPE_COLOR[t] } : { opacity: 0.55 }}
            onClick={() => {
              const n = new Set(types);
              n.has(t) ? n.delete(t) : n.add(t);
              setTypes(n.size ? n : new Set(CARD_TYPES));
            }}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="grid gap-3 lg:grid-cols-[1fr_340px]">
        <div className="card-panel h-[68vh] min-h-[420px]" aria-label="Graph canvas">
          {data && data.nodes.length === 0 ? (
            <div className="grid h-full place-items-center p-6">
              <Empty title="Nothing to show" hint="Upload documents or create cards, then connect them. Adjust the type filters if cards are hidden." />
            </div>
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, n) => setSel({ kind: "node", id: Number(n.id) })}
              onEdgeClick={(_, e) => setSel({ kind: "edge", id: Number(e.id.slice(1)) })}
              onPaneClick={() => setSel(null)}
              fitView
              minZoom={0.1}
              maxZoom={2.5}
            >
              <Background gap={22} />
              <Controls />
              <MiniMap pannable zoomable nodeColor={(n) => TYPE_COLOR[(n.data as NData).type] ?? "#64748b"} />
            </ReactFlow>
          )}
        </div>

        <aside className="card-panel h-fit" aria-label="Selection details">
          <div className="card-titlebar font-semibold">{selEdge ? "Relationship" : selNode ? "Card" : "Details"}</div>
          <div className="space-y-3 p-4 text-sm">
            {!sel && <p className="muted">Click a card or a relationship. Double-check AI suggestions against their evidence before approving.</p>}
            {selNode && (
              <>
                <TypeChip type={selNode.card_type} />
                <h3 className="text-base font-bold">{selNode.title}</h3>
                <p className="muted">{selNode.summary}</p>
                <ul className="space-y-1 text-xs">
                  {data?.edges
                    .filter((e) => e.source === selNode.id || e.target === selNode.id)
                    .map((e) => (
                      <li key={e.id}>
                        <button className="underline" onClick={() => setSel({ kind: "edge", id: e.id })}>
                          {byId.get(e.source)?.title.slice(0, 22)} —{e.label}→ {byId.get(e.target)?.title.slice(0, 22)}
                        </button>{" "}
                        {e.status === "suggested" && "(suggested)"}
                      </li>
                    ))}
                </ul>
                <button className="btn btn-primary w-full" onClick={() => openCard(selNode.id)}>
                  Open card
                </button>
              </>
            )}
            {selEdge && <EdgePanel key={selEdge.id} edge={selEdge} from={byId.get(selEdge.source)} to={byId.get(selEdge.target)} onChanged={load} onGone={() => setSel(null)} onError={setError} onOpen={openCard} />}
          </div>
        </aside>
      </div>

      {pending && (
        <Modal title="New relationship" onClose={() => setPending(null)}>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              createEdge();
            }}
          >
            <p className="text-sm">
              <b>{byId.get(pending.source)?.title}</b> ? <b>{byId.get(pending.target)?.title}</b>
            </p>
            <div>
              <label className="label" htmlFor="rel-label">
                Label
              </label>
              <input id="rel-label" className="input" autoFocus value={label} onChange={(e) => setLabel(e.target.value)} maxLength={80} list="graph-labels" />
              <datalist id="graph-labels">
                {["related to", "uses", "part of", "compared with", "evaluated on", "extends", "contradicts"].map((l) => (
                  <option key={l} value={l} />
                ))}
              </datalist>
            </div>
            <button className="btn btn-primary" disabled={!label.trim()}>
              Create relationship
            </button>
          </form>
        </Modal>
      )}
    </div>
  );
}

function EdgePanel({ edge, from, to, onChanged, onGone, onError, onOpen }: { edge: GraphEdge; from?: GraphNode; to?: GraphNode; onChanged: () => void; onGone: () => void; onError: (m: string) => void; onOpen: (id: number) => void }) {
  const [label, setLabel] = useState(edge.label);
  async function patch(json: Record<string, unknown>) {
    try {
      await api(`/relationships/${edge.id}`, { method: "PATCH", json });
      onChanged();
      if (json.status === "rejected") onGone();
    } catch (e) {
      onError(errMsg(e));
    }
  }
  async function remove() {
    if (!confirm("Remove this relationship?")) return;
    try {
      await api(`/relationships/${edge.id}`, { method: "DELETE" });
      onChanged();
      onGone();
    } catch (e) {
      onError(errMsg(e));
    }
  }
  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusBadge status={edge.status} />
        {edge.origin === "ai" && <span className="chip">AI{edge.confidence ? ` · ${Math.round(edge.confidence * 100)}%` : ""}</span>}
      </div>
      <p>
        <button className="font-semibold underline" onClick={() => from && onOpen(from.id)}>
          {from?.title}
        </button>{" "}
        ? <button className="font-semibold underline" onClick={() => to && onOpen(to.id)}>{to?.title}</button>
      </p>
      <div>
        <label className="label" htmlFor="edge-label">
          Label
        </label>
        <div className="flex gap-2">
          <input id="edge-label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={80} />
          <button className="btn" disabled={!label.trim() || label === edge.label} onClick={() => patch({ label })}>
            Save
          </button>
        </div>
      </div>
      <div>
        <div className="label">Evidence</div>
        {edge.evidence ? (
          <blockquote className="muted border-l-2 pl-2 text-xs italic" style={{ borderColor: "var(--border)" }}>
            “{edge.evidence}”
            {edge.evidence_page ? <span> (p.{edge.evidence_page})</span> : null}
          </blockquote>
        ) : (
          <p className="muted text-xs">{edge.origin === "manual" ? "Created manually. No evidence recorded." : "No evidence recorded."}</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {edge.status === "suggested" && (
          <>
            <button className="btn btn-primary" onClick={() => patch({ status: "approved" })}>
              Approve
            </button>
            <button className="btn" onClick={() => patch({ status: "rejected" })}>
              Reject
            </button>
          </>
        )}
        <button className="btn btn-danger" onClick={remove}>
          Remove
        </button>
      </div>
    </>
  );
}

export default function GraphPage() {
  return (
    <Suspense fallback={<div className="muted">Loading graph…</div>}>
      <GraphView />
    </Suspense>
  );
}


