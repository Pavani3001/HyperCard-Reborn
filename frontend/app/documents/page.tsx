"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errMsg, fileUrl, fmtBytes, fmtDate } from "@/lib/api";
import type { Chunk, Doc, Page } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorBox, GenBadge, StatusBadge, TypeChip } from "@/components/ui";

const ACCEPT = ".pdf,.txt,.md,.markdown";

export default function DocumentsPage() {
  const { stackId, stacks, refreshStacks, openCard } = useApp();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [selId, setSelId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [drag, setDrag] = useState(false);
  const [uploading, setUploading] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const p = await api<Page<Doc>>(`/documents?limit=100${stackId ? `&stack_id=${stackId}` : ""}`);
      setDocs(p.items);
    } catch (e) {
      setError(errMsg(e));
    }
  }, [stackId]);
  useEffect(() => {
    load();
  }, [load]);

  // Poll while anything is still being processed.
  const busy = docs.some((d) => d.status === "uploaded" || d.status === "processing");
  useEffect(() => {
    if (!busy) {
      refreshStacks();
      return;
    }
    const t = setInterval(load, 1200);
    return () => clearInterval(t);
  }, [busy, load, refreshStacks]);

  async function upload(files: FileList | File[]) {
    setUploading(true);
    setError(null);
    const problems: string[] = [];
    for (const f of Array.from(files)) {
      const fd = new FormData();
      fd.append("file", f);
      if (stackId) fd.append("stack_id", String(stackId));
      try {
        const d = await api<Doc>("/documents", { method: "POST", body: fd });
        setSelId(d.id);
      } catch (e) {
        problems.push(`${f.name}: ${errMsg(e)}`);
      }
    }
    setNotes(problems);
    setUploading(false);
    await load();
    await refreshStacks();
  }

  const sel = docs.find((d) => d.id === selId) ?? null;
  const stackName = (id: number | null) => stacks.find((s) => s.id === id)?.name ?? "—";

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <header>
        <h1 className="text-2xl font-bold">Document library</h1>
        <p className="muted text-sm">
          Uploads go to {stackId ? <b>{stackName(stackId)}</b> : "your first stack (or a new “My Knowledge” stack)"}. PDF, TXT and Markdown up to 25 MB.
        </p>
      </header>
      <ErrorBox message={error} onClose={() => setError(null)} />
      {notes.length > 0 && (
        <div role="alert" className="panel space-y-1 p-3 text-sm" style={{ borderColor: "var(--bad)" }}>
          <b>Some files were not accepted:</b>
          {notes.map((n) => (
            <div key={n}>{n}</div>
          ))}
        </div>
      )}

      <div
        className="card-panel flex cursor-pointer flex-col items-center gap-2 px-6 py-8 text-center"
        style={drag ? { outline: "3px dashed var(--accent)" } : undefined}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          if (e.dataTransfer.files.length) upload(e.dataTransfer.files);
        }}
        onClick={() => input.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        aria-label="Upload documents"
      >
        <div className="text-3xl" aria-hidden>
          📥
        </div>
        <div className="font-semibold">{uploading ? "Uploading…" : "Drop files here or click to choose"}</div>
        <div className="muted text-xs">Text is extracted, summarised and turned into knowledge cards with source references.</div>
        <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(e) => e.target.files && upload(e.target.files)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
        <section className="space-y-2" aria-label="Documents">
          {docs.map((d) => (
            <button key={d.id} className="panel w-full p-3 text-left hover:border-[var(--accent)]" style={selId === d.id ? { borderColor: "var(--accent)", borderWidth: 2 } : undefined} onClick={() => setSelId(d.id)}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{d.filename}</span>
                <StatusBadge status={d.status} />
              </div>
              <div className="muted mt-1 text-xs">
                {d.file_type.toUpperCase()} · {fmtBytes(d.size_bytes)} {d.page_count ? `· ${d.page_count} pages` : ""} · {d.status === "processed" ? `${d.card_count} cards` : ""} · {stackName(d.stack_id)} · {fmtDate(d.created_at)}
              </div>
              {(d.status === "processing" || d.status === "uploaded") && (
                <div className="mt-2 h-1.5 overflow-hidden rounded" style={{ background: "var(--panel-2)" }}>
                  <div className="h-full w-1/3 animate-pulse rounded" style={{ background: "var(--accent)" }} />
                </div>
              )}
              {d.status === "failed" && <div className="mt-1 text-xs" style={{ color: "var(--bad)" }}>{d.error}</div>}
            </button>
          ))}
          {!docs.length && <Empty title="No documents yet" hint="Upload a research paper, notes or a Markdown file to begin." />}
        </section>

        <section aria-label="Document details">{sel ? <Detail key={sel.id} doc={sel} onChanged={load} onOpenCard={openCard} onDeleted={() => setSelId(null)} /> : <Empty title="Select a document" hint="See its summary, extracted keywords, generated cards and text preview." />}</section>
      </div>
    </div>
  );
}

function Detail({ doc, onChanged, onOpenCard, onDeleted }: { doc: Doc; onChanged: () => void; onOpenCard: (id: number) => void; onDeleted: () => void }) {
  const [cards, setCards] = useState<{ id: number; title: string; card_type: string }[]>([]);
  const [chunks, setChunks] = useState<Page<Chunk> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (doc.status !== "processed") return;
    api<typeof cards>(`/documents/${doc.id}/cards`).then(setCards).catch((e) => setError(errMsg(e)));
    api<Page<Chunk>>(`/documents/${doc.id}/chunks?limit=6`).then(setChunks).catch(() => undefined);
  }, [doc.id, doc.status]);

  async function more() {
    if (!chunks) return;
    const p = await api<Page<Chunk>>(`/documents/${doc.id}/chunks?limit=6&offset=${chunks.items.length}`);
    setChunks({ ...p, items: [...chunks.items, ...p.items] });
  }
  async function reprocess() {
    try {
      await api(`/documents/${doc.id}/reprocess`, { method: "POST" });
      onChanged();
    } catch (e) {
      setError(errMsg(e));
    }
  }
  async function remove() {
    if (!confirm(`Delete “${doc.filename}”? Generated cards are kept and keep their quotes, but can no longer link to the document.`)) return;
    try {
      await api(`/documents/${doc.id}`, { method: "DELETE" });
      onDeleted();
      onChanged();
    } catch (e) {
      setError(errMsg(e));
    }
  }

  return (
    <div className="card-panel fade-in">
      <div className="card-titlebar justify-between">
        <span className="font-semibold">{doc.filename}</span>
        <StatusBadge status={doc.status} />
      </div>
      <div className="space-y-4 p-4 text-sm">
        <ErrorBox message={error} />
        {doc.status === "failed" && (
          <div>
            <ErrorBox message={doc.error} />
            <button className="btn mt-2" onClick={reprocess}>
              Retry processing
            </button>
          </div>
        )}
        {doc.status === "processed" && (
          <>
            <div>
              <div className="label flex items-center gap-2">
                Summary <GenBadge by={doc.generated_by} />
              </div>
              <p className="leading-relaxed">{doc.summary || "No summary could be produced."}</p>
            </div>
            <div>
              <div className="label">Keywords</div>
              <div className="flex flex-wrap gap-1.5">
                {doc.keywords.map((k) => (
                  <span key={k} className="chip">
                    {k}
                  </span>
                ))}
              </div>
            </div>
            {doc.entities.length > 0 && (
              <div>
                <div className="label">Entities</div>
                <div className="flex flex-wrap gap-1.5">
                  {doc.entities.map((e) => (
                    <span key={e.name} className="chip" title={`${e.count} mentions`}>
                      {e.name}
                    </span>
                  ))}
                </div>
              </div>
            )}
            <div>
              <div className="label">Generated cards ({cards.length})</div>
              <div className="flex max-h-48 flex-wrap gap-1.5 overflow-auto">
                {cards.map((c) => (
                  <button key={c.id} className="chip" onClick={() => onOpenCard(c.id)}>
                    <TypeChip type={c.card_type} /> {c.title.slice(0, 48)}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <div className="label">Extracted text preview ({chunks?.total ?? 0} passages)</div>
              <div className="max-h-72 space-y-2 overflow-auto">
                {chunks?.items.map((c) => (
                  <div key={c.id} className="panel p-2 text-xs whitespace-pre-wrap">
                    {c.page && <span className="chip mb-1">p.{c.page}</span>}
                    <div>{c.text}</div>
                  </div>
                ))}
                {chunks && chunks.items.length < chunks.total && (
                  <button className="btn btn-sm" onClick={more}>
                    Show more
                  </button>
                )}
              </div>
            </div>
          </>
        )}
        <div className="flex flex-wrap gap-2 border-t pt-3" style={{ borderColor: "var(--border)" }}>
          <a className="btn" href={fileUrl(doc.id)} target="_blank" rel="noreferrer">
            Open original
          </a>
          {doc.status === "processed" && (
            <Link className="btn" href={`/graph?document=${doc.id}`}>
              View graph
            </Link>
          )}
          <button className="btn btn-danger ml-auto" onClick={remove}>
            Delete
          </button>
        </div>
      </div>
    </div>
  );
}
