"use client";
import { useEffect, useRef, useState } from "react";
import { api, errMsg, fileUrl } from "@/lib/api";
import type { Chunk, Doc, Page } from "@/lib/types";
import { ErrorBox, Modal } from "./ui";

function norm(s: string) {
  return s.replace(/\s+/g, " ").trim().toLowerCase();
}

/** Shows the extracted text of a document with the cited quote highlighted. */
export default function DocViewer({ docId, page, quote, name, onClose }: { docId: number; page?: number | null; quote?: string; name?: string; onClose: () => void }) {
  const [doc, setDoc] = useState<Doc | null>(null);
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [error, setError] = useState<string | null>(null);
  const hit = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [d, c] = await Promise.all([api<Doc>(`/documents/${docId}`), api<Page<Chunk>>(`/documents/${docId}/chunks?limit=200${page ? `&page=${page}` : ""}`)]);
        setDoc(d);
        setChunks(c.items);
      } catch (e) {
        setError(errMsg(e));
      }
    })();
  }, [docId, page]);

  useEffect(() => {
    hit.current?.scrollIntoView({ block: "center" });
  }, [chunks]);

  const q = quote ? norm(quote) : "";
  return (
    <Modal title={`${doc?.filename ?? name ?? "Document"}${page ? ` · page ${page}` : ""}`} onClose={onClose} wide>
      <ErrorBox message={error} />
      {doc && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          <span className="chip">{doc.file_type.toUpperCase()}</span>
          {doc.page_count && <span className="chip">{doc.page_count} pages</span>}
          <a className="btn btn-sm" href={fileUrl(doc.id)} target="_blank" rel="noreferrer">
            Open original file
          </a>
        </div>
      )}
      <div className="space-y-3">
        {chunks.map((c) => {
          const text = c.text;
          const contains = q && norm(text).includes(q);
          let body: React.ReactNode = text;
          if (contains) {
            const idx = text.toLowerCase().replace(/\s+/g, " ").indexOf(q.slice(0, 40));
            // highlight by finding the first 40 chars of the quote in the raw text (whitespace-insensitive best effort)
            const raw = text.toLowerCase().indexOf(quote!.trim().toLowerCase().slice(0, 40));
            const start = raw >= 0 ? raw : Math.max(idx, 0);
            const len = Math.min(quote!.trim().length, text.length - start);
            body = (
              <>
                {text.slice(0, start)}
                <mark style={{ background: "color-mix(in srgb, var(--warn) 40%, transparent)", color: "inherit", padding: "0 2px" }}>{text.slice(start, start + len)}</mark>
                {text.slice(start + len)}
              </>
            );
          }
          return (
            <div key={c.id} ref={contains ? hit : undefined} className="panel p-3 text-sm leading-relaxed whitespace-pre-wrap">
              {c.page && <div className="label">Page {c.page}</div>}
              {body}
            </div>
          );
        })}
        {!chunks.length && !error && <div className="muted text-sm">No extracted text for this page.</div>}
      </div>
    </Modal>
  );
}
