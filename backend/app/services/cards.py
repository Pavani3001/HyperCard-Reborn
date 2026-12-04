"""Card CRUD with version snapshots and activity logging. All card mutations must go through here."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m


def log_activity(db: Session, kind: str, event: str, message: str, entity_id: int | None = None, meta: dict | None = None):
    db.add(m.ActivityLog(kind=kind, event=event, entity_id=entity_id, message=message[:400], meta=meta or {}))


def snapshot(card: m.Card) -> dict:
    return {
        "title": card.title,
        "summary": card.summary,
        "content": card.content,
        "card_type": card.card_type,
        "keywords": list(card.keywords or []),
        "data": dict(card.data or {}),
        "stack_id": card.stack_id,
    }


def _add_version(db: Session, card: m.Card, note: str):
    db.add(m.CardVersion(card_id=card.id, version=card.version, snapshot=snapshot(card), change_note=note[:200]))


def create_card(db: Session, *, stack_id: int, title: str, card_type: str = "note", summary: str = "", content: str = "",
                keywords: list[str] | None = None, data: dict | None = None, generated_by: str = "manual",
                document_id: int | None = None, note: str = "Created") -> m.Card:
    pos = db.scalar(select(m.Card.position).where(m.Card.stack_id == stack_id).order_by(m.Card.position.desc()).limit(1))
    card = m.Card(stack_id=stack_id, title=title.strip(), card_type=card_type, summary=summary, content=content,
                  keywords=_clean_keywords(keywords or []), data=data or {}, generated_by=generated_by,
                  document_id=document_id, position=(pos + 1) if pos is not None else 0)
    db.add(card)
    db.flush()
    _add_version(db, card, note)
    log_activity(db, "card", "created", f"Card created: {card.title}", card.id,
                 {"card_type": card.card_type, "generated_by": generated_by})
    return card


def _clean_keywords(kws: list[str]) -> list[str]:
    seen, out = set(), []
    for k in kws:
        k = str(k).strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k[:60])
    return out[:30]


def update_card(db: Session, card: m.Card, changes: dict, note: str = "Edited") -> m.Card:
    before = snapshot(card)
    for field in ("title", "summary", "content", "card_type", "keywords", "data"):
        if field in changes and changes[field] is not None:
            value = _clean_keywords(changes[field]) if field == "keywords" else changes[field]
            setattr(card, field, value.strip() if isinstance(value, str) and field == "title" else value)
    if "stack_id" in changes and changes["stack_id"] is not None:
        card.stack_id = changes["stack_id"]
    after = snapshot(card)
    if after != before:
        card.version += 1
        _add_version(db, card, note)
        changed = [k for k in after if after[k] != before[k]]
        log_activity(db, "card", "updated", f"Card edited: {card.title}", card.id, {"changed": changed, "version": card.version})
    return card


def delete_card(db: Session, card: m.Card):
    log_activity(db, "card", "deleted", f"Card deleted: {card.title}", card.id)
    db.query(m.Relationship).filter(
        (m.Relationship.source_card_id == card.id) | (m.Relationship.target_card_id == card.id)
    ).delete(synchronize_session=False)
    db.delete(card)


def duplicate_card(db: Session, card: m.Card) -> m.Card:
    dup = create_card(db, stack_id=card.stack_id, title=f"{card.title} (copy)", card_type=card.card_type,
                      summary=card.summary, content=card.content, keywords=list(card.keywords or []),
                      data=dict(card.data or {}), generated_by=card.generated_by, document_id=card.document_id,
                      note=f"Duplicated from card #{card.id}")
    for s in card.sources:
        db.add(m.SourceReference(card_id=dup.id, document_id=s.document_id, chunk_id=s.chunk_id,
                                 document_name=s.document_name, page=s.page, quote=s.quote))
    return dup


def restore_version(db: Session, card: m.Card, version: int) -> m.Card:
    v = db.scalar(select(m.CardVersion).where(m.CardVersion.card_id == card.id, m.CardVersion.version == version))
    if v is None:
        raise LookupError(f"Version {version} not found")
    snap = {k: v.snapshot[k] for k in ("title", "summary", "content", "card_type", "keywords", "data") if k in v.snapshot}
    return update_card(db, card, snap, note=f"Restored from version {version}")


def add_source(db: Session, card: m.Card, *, document: m.Document | None, chunk: m.DocumentChunk | None, quote: str):
    quote = quote.strip()
    for s in card.sources:
        if s.quote == quote and s.document_id == (document.id if document else None):
            return None
    ref = m.SourceReference(card_id=card.id, document_id=document.id if document else None,
                            chunk_id=chunk.id if chunk else None, document_name=document.filename if document else "",
                            page=chunk.page if chunk else None, quote=quote[:1200])
    db.add(ref)
    card.sources.append(ref)
    return ref
