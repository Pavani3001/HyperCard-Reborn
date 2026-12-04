"use client";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, errMsg } from "@/lib/api";
import { CARD_TYPES, TYPE_COLOR, type Card, type Page } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import CardEditor from "@/components/CardEditor";
import CardView from "@/components/CardView";
import { Empty, ErrorBox, Modal } from "@/components/ui";

const PAGE = 40;

function Workspace() {
  const router = useRouter();
  const sp = useSearchParams();
  const { stacks, stackId, setStackId, refreshStacks } = useApp();
  const [cards, setCards] = useState<Card[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const tag = sp.get("tag") ?? "";
  const selected = sp.get("card") ? Number(sp.get("card")) : null;
  const creating = sp.get("new") === "1";
  const [error, setError] = useState<string | null>(null);
  const [stackForm, setStackForm] = useState<{ id?: number; name: string; description: string } | null>(null);

  const stack = stacks.find((s) => s.id === stackId) ?? null;

  const load = useCallback(
    async (offset = 0) => {
      const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
      if (stackId) params.set("stack_id", String(stackId));
      if (q.trim()) params.set("q", q.trim());
      if (type) params.set("card_type", type);
      if (tag) params.set("tag", tag);
      try {
        const p = await api<Page<Card>>(`/cards?${params}`);
        setCards((prev) => (offset ? [...prev, ...p.items] : p.items));
        setTotal(p.total);
        setError(null);
      } catch (e) {
        setError(errMsg(e));
      }
    },
    [stackId, q, type, tag],
  );
  useEffect(() => {
    const t = setTimeout(() => load(0), 200);
    return () => clearTimeout(t);
  }, [load]);

  const go = (params: Record<string, string | null>) => {
    const next = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(params)) v === null ? next.delete(k) : next.set(k, v);
    router.push(`/workspace?${next}`);
  };
  const openCard = (id: number) => go({ card: String(id), new: null });

  async function saveStack() {
    if (!stackForm) return;
    try {
      if (stackForm.id) await api(`/stacks/${stackForm.id}`, { method: "PATCH", json: { name: stackForm.name, description: stackForm.description } });
      else {
        const s = await api<{ id: number }>("/stacks", { method: "POST", json: { name: stackForm.name, description: stackForm.description } });
        setStackId(s.id);
      }
      setStackForm(null);
      await refreshStacks();
    } catch (e) {
      setError(errMsg(e));
    }
  }
  async function deleteStack() {
    if (!stack) return;
    if (!confirm(`Delete stack “${stack.name}” with its ${stack.card_count} cards? Documents are kept but unassigned. This cannot be undone.`)) return;
    try {
      await api(`/stacks/${stack.id}`, { method: "DELETE" });
      setStackId(null);
      await refreshStacks();
      load(0);
    } catch (e) {
      setError(errMsg(e));
    }
  }

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">{stack ? stack.name : "All stacks"}</h1>
          <p className="muted text-sm">{stack?.description || "Browse, edit and connect your knowledge cards."}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={() => setStackForm({ name: "", description: "" })}>
            + New stack
          </button>
          {stack && (
            <>
              <button className="btn" onClick={() => setStackForm({ id: stack.id, name: stack.name, description: stack.description })}>
                Rename
              </button>
              <button className="btn btn-danger" onClick={deleteStack}>
                Delete stack
              </button>
            </>
          )}
          <button className="btn btn-primary" disabled={!stack} title={stack ? "" : "Select a stack in the sidebar first"} onClick={() => go({ new: "1", card: null })}>
            + New card
          </button>
        </div>
      </header>
      <ErrorBox message={error} onClose={() => setError(null)} />

      <div className="flex flex-wrap gap-1.5" aria-label="Stacks">
        <button className="chip" style={stackId === null ? { background: "var(--accent)", color: "var(--accent-fg)" } : undefined} onClick={() => setStackId(null)}>
          All
        </button>
        {stacks.map((s) => (
          <button key={s.id} className="chip" style={stackId === s.id ? { background: s.color, color: "#fff", borderColor: s.color } : { borderColor: s.color }} onClick={() => setStackId(s.id)}>
            {s.name} · {s.card_count}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <section aria-label="Card list" className="space-y-2">
          <input className="input" placeholder="Search cards…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search cards" />
          <div className="flex gap-2">
            <select className="input" value={type} onChange={(e) => setType(e.target.value)} aria-label="Filter by type">
              <option value="">All types</option>
              {CARD_TYPES.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
            {tag && (
              <button className="chip shrink-0" onClick={() => go({ tag: null })}>
                #{tag} ✕
              </button>
            )}
          </div>
          <div className="muted text-xs">
            {cards.length} of {total} cards
          </div>
          <ul className="max-h-[70vh] space-y-1.5 overflow-auto pr-1">
            {cards.map((c) => (
              <li key={c.id}>
                <button
                  onClick={() => openCard(c.id)}
                  className="panel w-full p-2.5 text-left transition-colors hover:border-[var(--accent)]"
                  style={selected === c.id ? { borderColor: "var(--accent)", borderWidth: 2 } : { borderLeft: `4px solid ${TYPE_COLOR[c.card_type]}` }}
                >
                  <div className="text-sm font-semibold">{c.title}</div>
                  <div className="muted line-clamp-2 text-xs">{c.summary}</div>
                  <div className="muted mt-1 text-[11px]">
                    {c.card_type} · {c.source_count} source{c.source_count === 1 ? "" : "s"}
                  </div>
                </button>
              </li>
            ))}
          </ul>
          {cards.length < total && (
            <button className="btn w-full" onClick={() => load(cards.length)}>
              Load more
            </button>
          )}
          {!cards.length && !error && (
            <Empty title="No cards here" hint={q || type || tag ? "No card matches the current filters." : "Upload a document to generate cards, or create one by hand."}>
              {(q || type || tag) && (
                <button
                  className="btn"
                  onClick={() => {
                    setQ("");
                    setType("");
                    go({ tag: null });
                  }}
                >
                  Clear filters
                </button>
              )}
            </Empty>
          )}
        </section>

        <section aria-label="Card">
          {creating && stack ? (
            <div className="card-panel">
              <div className="card-titlebar font-semibold">New card in “{stack.name}”</div>
              <CardEditor
                stackId={stack.id}
                onCancel={() => go({ new: null })}
                onSaved={(id) => {
                  refreshStacks();
                  load(0);
                  openCard(id);
                }}
              />
            </div>
          ) : selected ? (
            <CardView
              cardId={selected}
              onChanged={() => {
                load(0);
                refreshStacks();
              }}
              onNavigate={openCard}
              onGone={() => go({ card: null })}
            />
          ) : (
            <Empty title="Select a card" hint="Pick a card from the list to read it, follow its links, edit it, or run an action on it." />
          )}
        </section>
      </div>

      {stackForm && (
        <Modal title={stackForm.id ? "Rename stack" : "New stack"} onClose={() => setStackForm(null)}>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              saveStack();
            }}
          >
            <div>
              <label className="label" htmlFor="s-name">
                Name
              </label>
              <input id="s-name" className="input" autoFocus value={stackForm.name} onChange={(e) => setStackForm({ ...stackForm, name: e.target.value })} maxLength={120} />
            </div>
            <div>
              <label className="label" htmlFor="s-desc">
                Description
              </label>
              <textarea id="s-desc" className="input" rows={3} value={stackForm.description} onChange={(e) => setStackForm({ ...stackForm, description: e.target.value })} />
            </div>
            <button className="btn btn-primary" disabled={!stackForm.name.trim()}>
              Save
            </button>
          </form>
        </Modal>
      )}
    </div>
  );
}

export default function Page_() {
  return (
    <Suspense fallback={<div className="muted">Loading workspace…</div>}>
      <Workspace />
    </Suspense>
  );
}
