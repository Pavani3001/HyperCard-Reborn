"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errMsg } from "@/lib/api";
import type { Citation, Conversation, Message, Page } from "@/lib/types";
import { useApp } from "@/components/AppContext";
import { ErrorBox, RichText, SourceChip } from "@/components/ui";

const EXAMPLES = [
  "What are the main concepts in my uploaded research papers?",
  "How are SLAM and path planning related?",
  "Compare A* and RRT*",
  "Which papers discuss object detection?",
  "What is loop closure?",
];

function CitationList({ cites, focus }: { cites: Citation[]; focus: number | null }) {
  const { openCard } = useApp();
  return (
    <ol className="mt-3 space-y-1.5 border-t pt-2 text-xs" style={{ borderColor: "var(--border)" }} aria-label="Sources">
      {cites.map((c) => (
        <li key={c.n} id={`cite-${c.n}`} className="flex flex-wrap items-start gap-2 rounded p-1" style={focus === c.n ? { background: "color-mix(in srgb, var(--accent) 15%, transparent)" } : undefined}>
          <span className="chip" style={{ color: "var(--accent)", borderColor: "var(--accent)" }}>
            {c.n}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="chip">{c.kind}</span>
              {c.kind === "card" && c.card_id ? (
                <button className="chip" onClick={() => openCard(c.card_id!)}>
                  🗂 Open card: {c.title.slice(0, 40)}
                </button>
              ) : null}
              {c.kind === "relationship" && c.card_id ? (
                <button className="chip" onClick={() => openCard(c.card_id!)}>
                  🗂 {c.title.slice(0, 50)}
                </button>
              ) : null}
              {c.document_id ? <SourceChip s={{ document_id: c.document_id, document_name: c.document_name ?? c.title, page: c.page ?? null, quote: c.quote }} /> : c.document_name ? <span className="chip">{c.document_name}</span> : null}
            </div>
            <div className="muted mt-1 italic">“{c.quote.slice(0, 280)}”</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

export default function AssistantPage() {
  const { stackId, stacks } = useApp();
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [convId, setConvId] = useState<number | null>(null);
  const [msgs, setMsgs] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [focus, setFocus] = useState<{ msg: number; n: number } | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadConvs = useCallback(async () => {
    try {
      setConvs((await api<Page<Conversation>>("/assistant/conversations?limit=50")).items);
    } catch (e) {
      setError(errMsg(e));
    }
  }, []);
  useEffect(() => {
    loadConvs();
  }, [loadConvs]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, busy]);

  async function open(id: number) {
    setConvId(id);
    setFocus(null);
    try {
      setMsgs(await api<Message[]>(`/assistant/conversations/${id}/messages`));
    } catch (e) {
      setError(errMsg(e));
    }
  }
  async function ask(question: string) {
    const text = question.trim();
    if (text.length < 2 || busy) return;
    setBusy(true);
    setError(null);
    setInput("");
    setMsgs((m) => [...m, { id: -Date.now(), role: "user", content: text, citations: [], mode: "", answered: true, created_at: new Date().toISOString() }]);
    try {
      const r = await api<{ conversation_id: number; message: Message }>("/assistant/ask", { method: "POST", json: { question: text, conversation_id: convId, stack_id: stackId } });
      setConvId(r.conversation_id);
      setMsgs((m) => [...m, r.message]);
      loadConvs();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }
  async function del(id: number) {
    if (!confirm("Delete this conversation?")) return;
    await api(`/assistant/conversations/${id}`, { method: "DELETE" });
    if (id === convId) {
      setConvId(null);
      setMsgs([]);
    }
    loadConvs();
  }

  const scope = stackId ? stacks.find((s) => s.id === stackId)?.name : "all stacks";
  return (
    <div className="mx-auto grid max-w-6xl gap-4 lg:grid-cols-[240px_1fr]">
      <aside className="space-y-2">
        <button
          className="btn btn-primary w-full"
          onClick={() => {
            setConvId(null);
            setMsgs([]);
          }}
        >
          + New conversation
        </button>
        <ul className="space-y-1">
          {convs.map((c) => (
            <li key={c.id} className="flex gap-1">
              <button className="panel flex-1 truncate p-2 text-left text-xs hover:border-[var(--accent)]" style={c.id === convId ? { borderColor: "var(--accent)" } : undefined} onClick={() => open(c.id)}>
                {c.title}
              </button>
              <button className="btn btn-sm" aria-label="Delete conversation" onClick={() => del(c.id)}>
                ✕
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="card-panel flex h-[78vh] flex-col" aria-label="Chat">
        <div className="card-titlebar justify-between">
          <span className="font-semibold">Knowledge assistant</span>
          <span className="muted">Searching {scope}. Answers use only your documents and cards.</span>
        </div>
        <div className="flex-1 space-y-4 overflow-auto p-4" aria-live="polite">
          {!msgs.length && (
            <div className="space-y-3">
              <p className="muted text-sm">Ask about your uploaded knowledge. Every answer lists the passages and cards it came from, and says so when nothing relevant exists.</p>
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((e) => (
                  <button key={e} className="chip" onClick={() => ask(e)}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          {msgs.map((m) => (
            <div key={m.id} className={`fade-in flex ${m.role === "user" ? "justify-end" : ""}`}>
              <div className="max-w-[92%] rounded-xl border p-3" style={m.role === "user" ? { background: "var(--accent)", color: "var(--accent-fg)", borderColor: "var(--accent)" } : { background: "var(--panel-2)", borderColor: m.answered ? "var(--border)" : "var(--warn)" }}>
                {m.role === "user" ? (
                  <p className="text-sm">{m.content}</p>
                ) : (
                  <>
                    <RichText text={m.content} onCite={(n) => { setFocus({ msg: m.id, n }); document.getElementById(`cite-${n}`)?.scrollIntoView({ block: "nearest" }); }} />
                    {m.citations.length > 0 && <CitationList cites={m.citations} focus={focus?.msg === m.id ? focus.n : null} />}
                    <div className="muted mt-2 text-[11px]">{m.mode === "extractive" ? "Extractive mode: assembled from your text, no language model" : `Generated by ${m.mode.replace("llm:", "")} from the cited sources`}</div>
                  </>
                )}
              </div>
            </div>
          ))}
          {busy && <div className="muted text-sm">Searching your knowledge…</div>}
          <div ref={end} />
        </div>
        <div className="border-t p-3" style={{ borderColor: "var(--border)" }}>
          <ErrorBox message={error} onClose={() => setError(null)} />
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
          >
            <input className="input" value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a question about your documents…" maxLength={1000} aria-label="Question" />
            <button className="btn btn-primary" disabled={busy || input.trim().length < 2}>
              Ask
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
