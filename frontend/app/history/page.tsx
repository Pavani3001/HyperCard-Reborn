"use client";
import { useCallback, useEffect, useState } from "react";
import { api, errMsg, fmtDate } from "@/lib/api";
import type { Activity, Conflict, Page } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorBox } from "@/components/ui";

const KINDS = ["", "card", "document", "relationship", "action", "stack"];
const SIZE = 30;

export default function HistoryPage() {
  const { stackId, openCard } = useApp();
  const [kind, setKind] = useState("");
  const [items, setItems] = useState<Activity[]>([]);
  const [total, setTotal] = useState(0);
  const [conflicts, setConflicts] = useState<Conflict[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [linked, setLinked] = useState<Set<string>>(new Set());

  const load = useCallback(
    async (offset = 0) => {
      try {
        const p = await api<Page<Activity>>(`/activity?limit=${SIZE}&offset=${offset}${kind ? `&kind=${kind}` : ""}`);
        setItems((prev) => (offset ? [...prev, ...p.items] : p.items));
        setTotal(p.total);
      } catch (e) {
        setError(errMsg(e));
      }
    },
    [kind],
  );
  useEffect(() => {
    load(0);
  }, [load]);
  useEffect(() => {
    api<Conflict[]>(`/conflicts${stackId ? `?stack_id=${stackId}` : ""}`).then(setConflicts).catch((e) => setError(errMsg(e)));
  }, [stackId]);

  async function link(c: Conflict) {
    try {
      await api("/relationships", { method: "POST", json: { source_card_id: c.card_a, target_card_id: c.card_b, label: "possibly conflicts with", evidence: c.reasons.join("; ") } });
      setLinked((s) => new Set(s).add(`${c.card_a}-${c.card_b}`));
      load(0);
    } catch (e) {
      setError(errMsg(e));
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold">Knowledge history</h1>
        <p className="muted text-sm">Every card edit, document run, relationship decision and action execution is recorded here. Card versions are on each card’s History button.</p>
      </header>
      <ErrorBox message={error} onClose={() => setError(null)} />

      <section className="card-panel" aria-label="Possible contradictions">
        <div className="card-titlebar font-semibold">Possible contradictions (for your review)</div>
        <div className="space-y-3 p-4">
          <p className="muted text-xs">A simple heuristic compares claims from different documents. These are candidates only: the app does not know which statement is right, and the same words can describe different setups.</p>
          {conflicts === null && <div className="muted text-sm">Checking…</div>}
          {conflicts?.length === 0 && <div className="muted text-sm">No candidate conflicts found between documents.</div>}
          {conflicts?.map((c) => (
            <div key={`${c.card_a}-${c.card_b}`} className="panel p-3 text-sm" style={{ borderColor: "var(--warn)" }}>
              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <button className="font-semibold underline" onClick={() => openCard(c.card_a)}>
                    {c.title_a}
                  </button>
                  <p className="muted mt-1 text-xs">{c.summary_a}</p>
                </div>
                <div>
                  <button className="font-semibold underline" onClick={() => openCard(c.card_b)}>
                    {c.title_b}
                  </button>
                  <p className="muted mt-1 text-xs">{c.summary_b}</p>
                </div>
              </div>
              <ul className="mt-2 list-disc pl-5 text-xs">
                {c.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
              <div className="mt-2 flex items-center gap-2">
                <button className="btn btn-sm" disabled={linked.has(`${c.card_a}-${c.card_b}`)} onClick={() => link(c)}>
                  {linked.has(`${c.card_a}-${c.card_b}`) ? "Linked" : "Link as “possibly conflicts with”"}
                </button>
                <span className="muted text-xs">similarity {c.similarity}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="card-panel" aria-label="Activity log">
        <div className="card-titlebar justify-between">
          <span className="font-semibold">Activity ({total})</span>
          <select className="input !w-auto" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Filter activity">
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {k || "all kinds"}
              </option>
            ))}
          </select>
        </div>
        <ul>
          {items.map((a) => (
            <li key={a.id} className="flex items-start justify-between gap-3 border-t px-4 py-2 text-sm first:border-t-0" style={{ borderColor: "var(--border)" }}>
              <span>
                <span className="chip mr-2">{a.kind}</span>
                <span className="chip mr-2">{a.event}</span>
                {a.message}
              </span>
              <span className="muted shrink-0 text-xs">{fmtDate(a.created_at)}</span>
            </li>
          ))}
        </ul>
        {!items.length && <Empty title="No activity yet" />}
        {items.length < total && (
          <div className="border-t p-3 text-center" style={{ borderColor: "var(--border)" }}>
            <button className="btn" onClick={() => load(items.length)}>
              Load older activity
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
