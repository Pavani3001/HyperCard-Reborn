from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import schemas as s
from ..db import get_db
from ..services import conflicts as conflict_svc
from ..services.llm import provider_status
from ..services.nlp import BM25
from .common import count

router = APIRouter()


@router.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "llm": provider_status()}


@router.get("/dashboard", tags=["system"])
def dashboard(db: Session = Depends(get_db)):
    by_type = dict(db.execute(select(m.Card.card_type, func.count()).group_by(m.Card.card_type)).all())
    by_status = dict(db.execute(select(m.Document.status, func.count()).group_by(m.Document.status)).all())
    recent = db.scalars(select(m.ActivityLog).order_by(m.ActivityLog.id.desc()).limit(10)).all()
    return {
        "stacks": db.scalar(select(func.count(m.Stack.id))) or 0,
        "cards": db.scalar(select(func.count(m.Card.id))) or 0,
        "documents": db.scalar(select(func.count(m.Document.id))) or 0,
        "relationships": db.scalar(select(func.count(m.Relationship.id)).where(m.Relationship.status == "approved")) or 0,
        "pending_reviews": db.scalar(select(func.count(m.Relationship.id)).where(m.Relationship.status == "suggested")) or 0,
        "executions": db.scalar(select(func.count(m.ActionExecution.id))) or 0,
        "cards_by_type": by_type,
        "documents_by_status": by_status,
        "recent_activity": [s.ActivityOut.model_validate(a).model_dump(mode="json") for a in recent],
        "llm": provider_status(),
    }


@router.get("/activity", response_model=s.Page[s.ActivityOut], tags=["history"])
def activity(kind: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
             db: Session = Depends(get_db)):
    q = select(m.ActivityLog)
    if kind:
        q = q.where(m.ActivityLog.kind == kind)
    return {"items": db.scalars(q.order_by(m.ActivityLog.id.desc()).limit(limit).offset(offset)).all(),
            "total": count(db, q), "limit": limit, "offset": offset}


@router.get("/conflicts", tags=["history"])
def conflicts(stack_id: int | None = None, db: Session = Depends(get_db)):
    """Possible contradictions between cards backed by different documents. For human review only."""
    return conflict_svc.find_candidates(db, stack_id)


@router.get("/search", tags=["search"])
def search(q: str = Query(min_length=2, max_length=200), stack_id: int | None = None, limit: int = Query(15, ge=1, le=50),
           db: Session = Depends(get_db)):
    """Ranked search over cards and document passages (BM25)."""
    cq = select(m.Card).options(selectinload(m.Card.sources))
    dq = select(m.DocumentChunk, m.Document).join(m.Document)
    if stack_id:
        cq, dq = cq.where(m.Card.stack_id == stack_id), dq.where(m.Document.stack_id == stack_id)
    cards, chunks = db.scalars(cq).all(), db.execute(dq).all()
    cs = BM25([f"{c.title} {c.title} {c.summary} {c.content} {' '.join(c.keywords or [])}" for c in cards]).scores(q) if cards else []
    ps = BM25([c.text for c, _ in chunks]).scores(q) if chunks else []
    card_hits = [{"type": "card", "id": cards[i].id, "title": cards[i].title, "card_type": cards[i].card_type,
                  "snippet": cards[i].summary[:240], "score": round(sc, 2)}
                 for sc, i in sorted(((v, i) for i, v in enumerate(cs) if v > 0), reverse=True)[:limit]]
    passage_hits = [{"type": "passage", "document_id": chunks[i][1].id, "document_name": chunks[i][1].filename,
                     "page": chunks[i][0].page, "snippet": chunks[i][0].text[:300], "score": round(sc, 2)}
                    for sc, i in sorted(((v, i) for i, v in enumerate(ps) if v > 0), reverse=True)[:limit]]
    return {"cards": card_hits, "passages": passage_hits}
