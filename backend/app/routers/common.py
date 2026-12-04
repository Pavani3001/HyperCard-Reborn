from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m


def get_or_404(db: Session, model, id_: int, label: str):
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{label} #{id_} not found")
    return obj


def count(db: Session, query) -> int:
    return db.scalar(select(func.count()).select_from(query.subquery())) or 0


def card_out(c: m.Card) -> dict:
    return {"id": c.id, "stack_id": c.stack_id, "document_id": c.document_id, "title": c.title, "summary": c.summary,
            "card_type": c.card_type, "keywords": c.keywords or [], "generated_by": c.generated_by,
            "version": c.version, "created_at": c.created_at, "updated_at": c.updated_at,
            "source_count": len(c.sources)}


def rel_out(r: m.Relationship, titles: dict[int, str]) -> dict:
    return {"id": r.id, "source_card_id": r.source_card_id, "target_card_id": r.target_card_id, "label": r.label,
            "status": r.status, "origin": r.origin, "evidence": r.evidence,
            "evidence_document_id": r.evidence_document_id, "evidence_page": r.evidence_page,
            "confidence": r.confidence, "created_at": r.created_at,
            "source_title": titles.get(r.source_card_id, ""), "target_title": titles.get(r.target_card_id, "")}
