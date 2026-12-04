"use client";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api, downloadUrl, errMsg, fmtDate } from "@/lib/api";
import type { ActionSpec, Card, Execution, Page } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorBox, Modal, StatusBadge, TypeChip } from "@/components/ui";

function ResultView({ ex }: { ex: Execution }) {
  const [copied, setCopied] = useState(false);
  if (ex.status === "failed") return <ErrorBox message={ex.error ?? "The action failed."} />;
  if (!ex.result) return <p className="muted text-sm">No result.</p>;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <b className="text-sm">{ex.result.title}</b>
        <span className="chip">{ex.result.format}</span>
        <button
          className="btn btn-sm"
          onClick={async () => {
            await navigator.clipboard.writeText(ex.result!.output);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? "Copied" : "Copy"}
        </button>
        <a className="btn btn-sm" href={downloadUrl(ex.id)}>
          Download
        </a>
      </div>
      {ex.result.format === "python" && <p className="muted text-xs">This script is a template. It was generated, not run. Review it before running it yourself.</p>}
      <pre className="mono panel max-h-[50vh] overflow-auto p-3 text-xs whitespace-pre-wrap">{ex.result.output}</pre>
    </div>
  );
}

function Studio() {
  const sp = useSearchParams();
  const { stackId, openCard } = useApp();
  const [specs, setSpecs] = useState<ActionSpec[]>([]);
  const [spec, setSpec] = useState<ActionSpec | null>(null);
  const [cards, setCards] = useState<Card[]>([]);
  const [picked, setPicked] = useState<number[]>(() => (sp.get("cards") ?? "").split(",").map(Number).filter(Boolean));
  const [q, setQ] = useState("");
  const [params, setParams] = useState<Record<string, string | number>>({});
  const [pending, setPending] = useState<Execution | null>(null);
  const [history, setHistory] = useState<Execution[]>([]);
  const [view, setView] = useState<Execution | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [titles, setTitles] = useState<Record<number, string>>({});

  const loadHistory = useCallback(async () => {
    try {
      setHistory((await api<Page<Execution>>("/actions/executions?limit=30")).items);
    } catch (e) {
      setError(errMsg(e));
    }
  }, []);
  useEffect(() => {
    api<ActionSpec[]>("/actions").then((s) => {
      setSpecs(s);
      setSpec(s.find((x) => x.key === "compare_cards") ?? s[0] ?? null);
    }).catch((e) => setError(errMsg(e)));
    loadHistory();
  }, [loadHistory]);
  useEffect(() => {
    const params = new URLSearchParams({ limit: "100" });
    if (stackId) params.set("stack_id", String(stackId));
    if (q.trim()) params.set("q", q.trim());
    const t = setTimeout(() => {
      api<Page<Card>>(`/cards?${params}`)
        .then((p) => {
          setCards(p.items);
          setTitles((old) => ({ ...old, ...Object.fromEntries(p.items.map((c) => [c.id, c.title])) }));
        })
        .catch((e) => setError(errMsg(e)));
    }, 200);
    return () => clearTimeout(t);
  }, [stackId, q]);
  // Preselected cards from the URL may be outside the current list: fetch their titles.
  useEffect(() => {
    picked.filter((id) => !titles[id]).forEach((id) => api<Card>(`/cards/${id}`).then((c) => setTitles((o) => ({ ...o, [c.id]: c.title }))).catch(() => undefined));
  }, [picked, titles]);
  useEffect(() => {
    if (!spec) return;
    setParams(Object.fromEntries(Object.entries(spec.params).map(([k, r]) => [k, r.default])));
  }, [spec]);

  const toggle = (id: number) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const countOk = spec ? picked.length >= spec.min_cards && picked.length <= spec.max_cards : false;

  async function request() {
    if (!spec) return;
    setBusy(true);
    setError(null);
    try {
      setPending(await api<Execution>("/actions/executions", { method: "POST", json: { action_key: spec.key, card_ids: picked, params } }));
      loadHistory();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }
  async function decide(ex: Execution, what: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      const done = await api<Execution>(`/actions/executions/${ex.id}/${what}`, { method: "POST" });
      setPending(null);
      setView(done);
      loadHistory();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <header>
        <h1 className="text-2xl font-bold">Action Studio</h1>
        <p className="muted text-sm">Knowledge-to-Execution: run predefined, allowlisted actions on your cards. Nothing runs until you approve it, and every run is recorded.</p>
      </header>
      <ErrorBox message={error} onClose={() => setError(null)} />

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="space-y-2" aria-label="Available actions">
          <div className="label">1. Choose an action</div>
          {specs.map((s) => (
            <button key={s.key} className="panel w-full p-3 text-left hover:border-[var(--accent)]" style={spec?.key === s.key ? { borderColor: "var(--accent)", borderWidth: 2 } : undefined} onClick={() => setSpec(s)}>
              <div className="font-semibold">{s.name}</div>
              <div className="muted text-xs">{s.description}</div>
              <div className="muted mt-1 text-[11px]">
                Needs {s.min_cards === s.max_cards ? s.min_cards : `${s.min_cards}–${s.max_cards}`} card{s.max_cards > 1 ? "s" : ""}
              </div>
            </button>
          ))}
        </section>

        <section className="space-y-2" aria-label="Choose cards">
          <div className="label">2. Select cards ({picked.length})</div>
          <input className="input" placeholder="Search cards…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search cards" />
          {picked.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {picked.map((id) => (
                <button key={id} className="chip" onClick={() => toggle(id)} title="Remove from selection">
                  {titles[id]?.slice(0, 28) ?? `#${id}`} ✕
                </button>
              ))}
            </div>
          )}
          <ul className="max-h-[52vh] space-y-1 overflow-auto pr-1">
            {cards.map((c) => (
              <li key={c.id}>
                <label className="panel flex cursor-pointer items-start gap-2 p-2 text-sm">
                  <input type="checkbox" checked={picked.includes(c.id)} onChange={() => toggle(c.id)} className="mt-1" />
                  <span className="min-w-0">
                    <span className="font-medium">{c.title}</span>
                    <span className="block">
                      <TypeChip type={c.card_type} />
                    </span>
                  </span>
                </label>
              </li>
            ))}
            {!cards.length && <Empty title="No cards" hint="Create or generate cards first." />}
          </ul>
        </section>

        <section className="space-y-3" aria-label="Parameters and run">
          <div className="label">3. Parameters and approval</div>
          {spec && (
            <div className="card-panel">
              <div className="card-titlebar font-semibold">{spec.name}</div>
              <div className="space-y-3 p-4 text-sm">
                {Object.entries(spec.params).map(([k, r]) => (
                  <div key={k}>
                    <label className="label" htmlFor={`p-${k}`}>
                      {r.description}
                    </label>
                    <input
                      id={`p-${k}`}
                      className="input"
                      type={r.type === "int" ? "number" : "text"}
                      min={r.min}
                      max={r.max}
                      maxLength={r.max_len}
                      value={params[k] ?? ""}
                      onChange={(e) => setParams({ ...params, [k]: r.type === "int" ? Number(e.target.value) : e.target.value })}
                    />
                  </div>
                ))}
                {!countOk && (
                  <p className="text-xs" style={{ color: "var(--warn)" }}>
                    Select {spec.min_cards === spec.max_cards ? spec.min_cards : `${spec.min_cards} to ${spec.max_cards}`} card(s). Currently {picked.length}.
                  </p>
                )}
                <button className="btn btn-primary w-full" disabled={!countOk || busy} onClick={request}>
                  Review and request run…
                </button>
                <p className="muted text-xs">Requesting only creates a pending run. You approve it in the next step.</p>
              </div>
            </div>
          )}
        </section>
      </div>

      <section className="card-panel" aria-label="Execution history">
        <div className="card-titlebar font-semibold">Execution history</div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="muted text-left text-xs">
                <th className="p-2">#</th>
                <th className="p-2">Action</th>
                <th className="p-2">Cards</th>
                <th className="p-2">Status</th>
                <th className="p-2">Duration</th>
                <th className="p-2">Requested</th>
                <th className="p-2" />
              </tr>
            </thead>
            <tbody>
              {history.map((h) => (
                <tr key={h.id} className="border-t" style={{ borderColor: "var(--border)" }}>
                  <td className="p-2">{h.id}</td>
                  <td className="p-2">{h.action_name}</td>
                  <td className="p-2">
                    {h.card_ids.slice(0, 3).map((id) => (
                      <button key={id} className="chip mr-1" onClick={() => openCard(id)}>
                        #{id}
                      </button>
                    ))}
                    {h.card_ids.length > 3 && `+${h.card_ids.length - 3}`}
                  </td>
                  <td className="p-2">
                    <StatusBadge status={h.status} />
                  </td>
                  <td className="p-2">{h.duration_ms != null ? `${h.duration_ms} ms` : "—"}</td>
                  <td className="p-2">{fmtDate(h.created_at)}</td>
                  <td className="p-2 text-right">
                    {h.status === "pending_approval" ? (
                      <button className="btn btn-sm" onClick={() => setPending(h)}>
                        Review
                      </button>
                    ) : (
                      <button className="btn btn-sm" onClick={() => setView(h)}>
                        {h.status === "succeeded" ? "View result" : "Details"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!history.length && <div className="muted p-6 text-center text-sm">No actions have been run yet.</div>}
        </div>
      </section>

      {pending && (
        <Modal title="Approve this action?" onClose={() => setPending(null)}>
          <div className="space-y-3 text-sm">
            <p>
              <b>{pending.action_name}</b> on {pending.card_ids.length} card(s):
            </p>
            <ul className="list-disc pl-5">
              {pending.card_ids.map((id) => (
                <li key={id}>{titles[id] ?? `Card #${id}`}</li>
              ))}
            </ul>
            {Object.keys(pending.params).length > 0 && (
              <pre className="mono panel p-2 text-xs">{JSON.stringify(pending.params, null, 2)}</pre>
            )}
            <p className="muted text-xs">
              This is a predefined action. It reads the selected cards, their sources and links, and produces text. It cannot change your data, access files, use the network, or run code from a card or document. It stops after a time limit.
            </p>
            <div className="flex gap-2">
              <button className="btn btn-primary" disabled={busy} onClick={() => decide(pending, "approve")}>
                {busy ? "Running…" : "Approve and run"}
              </button>
              <button className="btn" disabled={busy} onClick={() => decide(pending, "reject")}>
                Reject
              </button>
            </div>
          </div>
        </Modal>
      )}
      {view && (
        <Modal title={`${view.action_name} · run #${view.id}`} onClose={() => setView(null)} wide>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
            <StatusBadge status={view.status} />
            {view.duration_ms != null && <span className="chip">{view.duration_ms} ms</span>}
            <span className="muted">Approved {fmtDate(view.approved_at)}</span>
          </div>
          {view.status === "rejected" ? <p className="muted text-sm">This run was rejected and never executed.</p> : <ResultView ex={view} />}
        </Modal>
      )}
    </div>
  );
}

export default function ActionsPage() {
  return (
    <Suspense fallback={<div className="muted">Loading Action Studio…</div>}>
      <Studio />
    </Suspense>
  );
}
