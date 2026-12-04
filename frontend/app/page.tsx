"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, errMsg, fmtDate } from "@/lib/api";
import { TYPE_COLOR, type Dashboard } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorBox } from "@/components/ui";

function Tile({ label, value, href, hint }: { label: string; value: number; href: string; hint?: string }) {
  return (
    <Link href={href} className="card-panel block p-4 transition-transform hover:-translate-y-0.5" title={hint}>
      <div className="label">{label}</div>
      <div className="text-3xl font-bold">{value}</div>
    </Link>
  );
}

export default function DashboardPage() {
  const router = useRouter();
  const { refreshStacks, setStackId, llm } = useApp();
  const [d, setD] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setD(await api<Dashboard>("/dashboard"));
      setError(null);
    } catch (e) {
      setError(errMsg(e));
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function loadSample() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ stack_id: number }>("/sample/load", { method: "POST" });
      await refreshStacks();
      setStackId(r.stack_id);
      await load();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  const typeMax = Math.max(1, ...Object.values(d?.cards_by_type ?? {}));
  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <h1 className="text-2xl font-bold">From forgotten cards to living intelligence.</h1>
        <p className="muted text-sm">Upload documents, get connected knowledge cards, ask questions with evidence, and run approved actions. Knowledge-to-Execution (K2E).</p>
      </header>
      <ErrorBox message={error} />
      {d && d.cards === 0 && d.documents === 0 && (
        <Empty title="Your knowledge base is empty" hint="Upload a PDF, TXT or Markdown file, or load the bundled sample documents. They go through the same real pipeline as your own files.">
          <Link href="/documents" className="btn btn-primary">
            Upload a document
          </Link>
          <button className="btn" onClick={loadSample} disabled={busy}>
            {busy ? "Processing sample documents…" : "Load sample stack"}
          </button>
        </Empty>
      )}
      <section className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6" aria-label="Totals">
        <Tile label="Stacks" value={d?.stacks ?? 0} href="/workspace" />
        <Tile label="Cards" value={d?.cards ?? 0} href="/workspace" />
        <Tile label="Documents" value={d?.documents ?? 0} href="/documents" />
        <Tile label="Relationships" value={d?.relationships ?? 0} href="/graph" hint="Approved relationships" />
        <Tile label="To review" value={d?.pending_reviews ?? 0} href="/graph" hint="AI-suggested relationships waiting for your approval" />
        <Tile label="Action runs" value={d?.executions ?? 0} href="/actions" />
      </section>

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="card-panel lg:col-span-2">
          <div className="card-titlebar font-semibold">Recent activity</div>
          <ul className="divide-y" style={{ borderColor: "var(--border)" }}>
            {d?.recent_activity.map((a) => (
              <li key={a.id} className="flex items-start justify-between gap-3 px-4 py-2 text-sm" style={{ borderColor: "var(--border)" }}>
                <span>
                  <span className="chip mr-2">{a.kind}</span>
                  {a.message}
                </span>
                <span className="muted shrink-0 text-xs">{fmtDate(a.created_at)}</span>
              </li>
            ))}
            {d && !d.recent_activity.length && <li className="muted px-4 py-6 text-sm">Nothing has happened yet.</li>}
          </ul>
          <div className="border-t px-4 py-2 text-right" style={{ borderColor: "var(--border)" }}>
            <Link href="/history" className="text-sm underline">
              Full history
            </Link>
          </div>
        </section>

        <div className="space-y-4">
          <section className="card-panel">
            <div className="card-titlebar font-semibold">Quick actions</div>
            <div className="flex flex-col gap-2 p-4">
              <Link className="btn btn-primary" href="/documents">
                Upload a document
              </Link>
              <button className="btn" onClick={() => router.push("/workspace?new=1")}>
                Create a card
              </button>
              <Link className="btn" href="/assistant">
                Ask the assistant
              </Link>
              <Link className="btn" href="/graph">
                Explore the graph{d && d.pending_reviews > 0 ? ` (${d.pending_reviews} to review)` : ""}
              </Link>
              <button className="btn" onClick={loadSample} disabled={busy} title="Processes the bundled sample documents with the real pipeline">
                {busy ? "Processing…" : "Load sample stack"}
              </button>
            </div>
          </section>
          <section className="card-panel">
            <div className="card-titlebar font-semibold">Cards by type</div>
            <div className="space-y-2 p-4">
              {Object.entries(d?.cards_by_type ?? {}).map(([t, n]) => (
                <div key={t} className="flex items-center gap-2 text-xs">
                  <span className="w-20">{t}</span>
                  <div className="h-3 flex-1 rounded" style={{ background: "var(--panel-2)" }}>
                    <div className="h-3 rounded" style={{ width: `${(n / typeMax) * 100}%`, background: TYPE_COLOR[t] ?? "#64748b" }} />
                  </div>
                  <span className="w-6 text-right">{n}</span>
                </div>
              ))}
              {d && !Object.keys(d.cards_by_type).length && <div className="muted text-sm">No cards yet.</div>}
            </div>
          </section>
          {llm && (
            <section className="panel p-3 text-xs">
              <b>{llm.llm_enabled ? `Language model: ${llm.mode.replace("llm:", "")}` : "Extractive mode"}.</b> <span className="muted">{llm.note}</span>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
