"use client";
import { useState } from "react";
import { api, errMsg } from "@/lib/api";
import { CARD_TYPES, type CardDetail, type CardType } from "@/lib/types";
import { ErrorBox } from "./ui";

interface Props {
  stackId: number;
  card?: CardDetail | null; // undefined -> create
  onSaved: (id: number) => void;
  onCancel: () => void;
}

export default function CardEditor({ stackId, card, onSaved, onCancel }: Props) {
  const [title, setTitle] = useState(card?.title ?? "");
  const [type, setType] = useState<CardType>(card?.card_type ?? "note");
  const [summary, setSummary] = useState(card?.summary ?? "");
  const [content, setContent] = useState(card?.content ?? "");
  const [keywords, setKeywords] = useState((card?.keywords ?? []).join(", "));
  const [dataText, setDataText] = useState(card && Object.keys(card.data).length ? JSON.stringify(card.data, null, 2) : "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    setError(null);
    let data: Record<string, unknown> = {};
    if (dataText.trim()) {
      try {
        const parsed = JSON.parse(dataText);
        if (typeof parsed !== "object" || Array.isArray(parsed) || parsed === null) throw new Error();
        data = parsed;
      } catch {
        setError('Structured data must be a JSON object, e.g. {"metrics": [{"name": "accuracy", "value": 91.5, "unit": "%"}]}');
        return;
      }
    }
    if (!title.trim()) {
      setError("A card needs a title.");
      return;
    }
    const body = { title: title.trim(), card_type: type, summary, content, keywords: keywords.split(",").map((k) => k.trim()).filter(Boolean), data };
    setSaving(true);
    try {
      const saved = card
        ? await api<CardDetail>(`/cards/${card.id}`, { method: "PATCH", json: body })
        : await api<CardDetail>("/cards", { method: "POST", json: { ...body, stack_id: stackId } });
      onSaved(saved.id);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      className="space-y-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <ErrorBox message={error} />
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label className="label" htmlFor="c-title">
            Title
          </label>
          <input id="c-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus />
        </div>
        <div>
          <label className="label" htmlFor="c-type">
            Type
          </label>
          <select id="c-type" className="input" value={type} onChange={(e) => setType(e.target.value as CardType)}>
            {CARD_TYPES.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </div>
      </div>
      <div>
        <label className="label" htmlFor="c-sum">
          Summary
        </label>
        <textarea id="c-sum" className="input" rows={3} value={summary} onChange={(e) => setSummary(e.target.value)} />
      </div>
      <div>
        <label className="label" htmlFor="c-content">
          Detailed content
        </label>
        <textarea id="c-content" className="input" rows={7} value={content} onChange={(e) => setContent(e.target.value)} />
      </div>
      <div>
        <label className="label" htmlFor="c-kw">
          Keywords (comma separated)
        </label>
        <input id="c-kw" className="input" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
      </div>
      <details>
        <summary className="label cursor-pointer">Structured data (JSON, used by calculation actions)</summary>
        <textarea className="input mono mt-1" rows={5} value={dataText} onChange={(e) => setDataText(e.target.value)} placeholder='{"metrics": [{"name": "accuracy", "value": 91.5, "unit": "%"}]}' />
      </details>
      {card && card.generated_by !== "manual" && <p className="muted text-xs">This card was generated from a document. Your edits are saved as a new version and the original stays in history. Source quotes are not changed.</p>}
      <div className="flex gap-2">
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : card ? "Save changes" : "Create card"}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
