"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, errMsg, fmtDate } from "@/lib/api";
import type { Card, CardDetail, Page, Rel, Version } from "@/lib/types";
import { useApp } from "./AppContext";
import CardEditor from "./CardEditor";
import { ErrorBox, GenBadge, RichText, SourceChip, StatusBadge, TypeChip } from "./ui";

interface Props {
  cardId: number;
  onChanged: () => void; // list should refresh
  onNavigate: (id: number) => void;
  onGone: () => void;
}

export default function CardView({ cardId, onChanged, onNavigate, onGone }: Props) {
  const { openCard } = useApp();
  const [card, setCard] = useState<CardDetail | null>(null);
  const [editing, setEditing] = useState(false);
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [linking, setLinking] = useState(false);

  const load = useCallback(async () => {
    try {
      setCard(await api<CardDetail>(`/cards/${cardId}`));
      setError(null);
    } catch (e) {
      setError(errMsg(e));
      setCard(null);
    }
  }, [cardId]);

  useEffect(() => {
    setEditing(false);
    setVersions(null);
    setLinking(false);
    load();
  }, [load]);

  if (!card) return <div className="panel p-6 text-sm">{error ? <ErrorBox message={error} /> : "Loading card…"}</div>;

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    setError(null);
    try {
      await fn();
      after?.();
    } catch (e) {
      setError(errMsg(e));
    }
  }
  const remove = () => {
    if (!confirm(`Delete “${card.title}”? Its relationships are removed too. Version history is deleted with it.`)) return;
    act(() => api(`/cards/${card.id}`, { method: "DELETE" }), () => {
      onChanged();
      onGone();
    });
  };
  const dup = () =>
    act(async () => {
      const d = await api<CardDetail>(`/cards/${card.id}/duplicate`, { method: "POST" });
      onChanged();
      onNavigate(d.id);
    });
  const showHistory = () => act(async () => setVersions(await api<Version[]>(`/cards/${card.id}/versions`)));
  const restore = (v: number) =>
    act(async () => {
      await api(`/cards/${card.id}/restore/${v}`, { method: "POST" });
      await load();
      onChanged();
      setVersions(await api<Version[]>(`/cards/${card.id}/versions`));
    });
  const setRel = (r: Rel, status: Rel["status"]) => act(() => api(`/relationships/${r.id}`, { method: "PATCH", json: { status } }), load);
  const editRel = (r: Rel) => {
    const label = prompt("Relationship label", r.label);
    if (label && label.trim() && label !== r.label) act(() => api(`/relationships/${r.id}`, { method: "PATCH", json: { label } }), load);
  };
  const delRel = (r: Rel) => confirm("Remove this relationship?") && act(() => api(`/relationships/${r.id}`, { method: "DELETE" }), load);

  const metrics = ((card.data as { metrics?: { name: string; value: number; unit?: string }[] }).metrics ?? []).slice(0, 8);
  return (
    <article className="card-panel fade-in" aria-label={`Card ${card.title}`}>
      <div className="card-titlebar">
        <button className="btn btn-sm" disabled={card.prev_id === null} onClick={() => card.prev_id && onNavigate(card.prev_id)} aria-label="Previous card">
          ◀
        </button>
        <span className="mono font-semibold">
          Card {card.position_in_stack} of {card.stack_size}
        </span>
        <button className="btn btn-sm" disabled={card.next_id === null} onClick={() => card.next_id && onNavigate(card.next_id)} aria-label="Next card">
          ▶
        </button>
        <span className="muted ml-auto hidden sm:inline">v{card.version} · updated {fmtDate(card.updated_at)}</span>
      </div>

      {editing ? (
        <CardEditor
          stackId={card.stack_id}
          card={card}
          onCancel={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            load();
            onChanged();
          }}
        />
      ) : (
        <div className="space-y-4 p-4">
          <ErrorBox message={error} onClose={() => setError(null)} />
          <div>
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <TypeChip type={card.card_type} />
              <GenBadge by={card.generated_by} edited={card.version > 1} />
            </div>
            <h2 className="text-xl font-bold">{card.title}</h2>
          </div>
          {card.summary && <p className="text-sm font-medium leading-relaxed">{card.summary}</p>}
          {card.content && card.content !== card.summary && <RichText text={card.content} />}
          {metrics.length > 0 && (
            <div>
              <div className="label">Structured metrics</div>
              <div className="flex flex-wrap gap-1.5">
                {metrics.map((m, i) => (
                  <span key={i} className="chip mono">
                    {m.name} = {m.value}
                    {m.unit ?? ""}
                  </span>
                ))}
              </div>
            </div>
          )}
          {card.keywords.length > 0 && (
            <div>
              <div className="label">Keywords</div>
              <div className="flex flex-wrap gap-1.5">
                {card.keywords.map((k) => (
                  <Link key={k} className="chip" href={`/workspace?tag=${encodeURIComponent(k)}`} title="Filter the stack by this keyword">
                    #{k}
                  </Link>
                ))}
              </div>
            </div>
          )}
          <div>
            <div className="label">Sources ({card.sources.length})</div>
            {card.sources.length === 0 && <div className="muted text-xs">Manually written card: no document sources.</div>}
            <ul className="space-y-1.5">
              {card.sources.map((s) => (
                <li key={s.id} className="text-xs">
                  <SourceChip s={s} />
                  <blockquote className="muted mt-1 border-l-2 pl-2 italic" style={{ borderColor: "var(--border)" }}>
                    “{s.quote}”
                  </blockquote>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <div className="mb-1 flex items-center justify-between">
              <div className="label !mb-0">Linked cards ({card.relationships.length})</div>
              <button className="btn btn-sm" onClick={() => setLinking((v) => !v)}>
                {linking ? "Close" : "+ Link a card"}
              </button>
            </div>
            {linking && <LinkForm card={card} onDone={() => { setLinking(false); load(); }} />}
            <ul className="space-y-2">
              {card.relationships.map((r) => {
                const out = r.source_card_id === card.id;
                const otherId = out ? r.target_card_id : r.source_card_id;
                const otherTitle = out ? r.target_title : r.source_title;
                return (
                  <li key={r.id} className="panel p-2 text-sm" style={r.status === "suggested" ? { borderStyle: "dashed" } : undefined}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="muted text-xs">{out ? "this →" : "→ this"}</span>
                      <span className="chip">{r.label}</span>
                      <button className="font-medium underline" onClick={() => openCard(otherId)}>
                        {otherTitle}
                      </button>
                      <StatusBadge status={r.status} />
                      {r.origin === "ai" && <span className="chip">AI{r.confidence ? ` ${Math.round(r.confidence * 100)}%` : ""}</span>}
                    </div>
                    {r.evidence && (
                      <blockquote className="muted mt-1 border-l-2 pl-2 text-xs italic" style={{ borderColor: "var(--border)" }}>
                        Evidence: “{r.evidence}”
                      </blockquote>
                    )}
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {r.status === "suggested" && (
                        <>
                          <button className="btn btn-sm" onClick={() => setRel(r, "approved")}>
                            Approve
                          </button>
                          <button className="btn btn-sm" onClick={() => setRel(r, "rejected")}>
                            Reject
                          </button>
                        </>
                      )}
                      <button className="btn btn-sm" onClick={() => editRel(r)}>
                        Edit label
                      </button>
                      <button className="btn btn-sm btn-danger" onClick={() => delRel(r)}>
                        Remove
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>

          {versions && (
            <div className="panel p-3">
              <div className="label">Version history</div>
              <ul className="space-y-1.5 text-sm">
                {versions.map((v) => (
                  <li key={v.id} className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      <b>v{v.version}</b> · {v.change_note} · <span className="muted">{fmtDate(v.created_at)}</span>
                      <div className="muted text-xs">“{String(v.snapshot.title)}” — {String(v.snapshot.summary ?? "").slice(0, 120)}</div>
                    </span>
                    {v.version !== card.version && (
                      <button className="btn btn-sm" onClick={() => restore(v.version)}>
                        Restore
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex flex-wrap gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
            <button className="btn btn-primary" onClick={() => setEditing(true)}>
              Edit
            </button>
            <button className="btn" onClick={dup}>
              Duplicate
            </button>
            <button className="btn" onClick={() => (versions ? setVersions(null) : showHistory())}>
              {versions ? "Hide history" : `History (v${card.version})`}
            </button>
            <Link className="btn" href={`/actions?cards=${card.id}`}>
              ⚡ Run action
            </Link>
            <Link className="btn" href={`/graph?focus=${card.id}`}>
              🕸 Show in graph
            </Link>
            <button className="btn btn-danger ml-auto" onClick={remove}>
              Delete
            </button>
          </div>
        </div>
      )}
    </article>
  );
}

function LinkForm({ card, onDone }: { card: CardDetail; onDone: () => void }) {
  const [options, setOptions] = useState<Card[]>([]);
  const [target, setTarget] = useState("");
  const [label, setLabel] = useState("related to");
  const [evidence, setEvidence] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Page<Card>>(`/cards?stack_id=${card.stack_id}&limit=200`).then((p) => setOptions(p.items.filter((c) => c.id !== card.id)));
  }, [card]);
  async function submit() {
    setError(null);
    try {
      await api("/relationships", { method: "POST", json: { source_card_id: card.id, target_card_id: Number(target), label, evidence } });
      onDone();
    } catch (e) {
      setError(errMsg(e));
    }
  }
  return (
    <div className="panel mb-2 space-y-2 p-3">
      <ErrorBox message={error} />
      <div className="grid gap-2 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="l-target">
            Link to
          </label>
          <select id="l-target" className="input" value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose a card…</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.title.slice(0, 60)} ({o.card_type})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="l-label">
            Relationship
          </label>
          <input id="l-label" className="input" list="rel-labels" value={label} onChange={(e) => setLabel(e.target.value)} maxLength={80} />
          <datalist id="rel-labels">
            {["related to", "uses", "part of", "compared with", "evaluated on", "extends", "contradicts"].map((l) => (
              <option key={l} value={l} />
            ))}
          </datalist>
        </div>
      </div>
      <div>
        <label className="label" htmlFor="l-ev">
          Evidence or note (optional)
        </label>
        <input id="l-ev" className="input" value={evidence} onChange={(e) => setEvidence(e.target.value)} />
      </div>
      <button className="btn btn-primary btn-sm" disabled={!target || !label.trim()} onClick={submit}>
        Create link
      </button>
    </div>
  );
}
