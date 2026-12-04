"""Stacks, cards, versions, relationships and graph data."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import schemas as s
from ..db import get_db
from ..services import cards as card_svc
from ..services import relations
from ..services.cards import log_activity
from .common import card_out, count, get_or_404, rel_out

router = APIRouter()


# ------------------------------------------------------------------ stacks
def _stack_out(db: Session, st: m.Stack) -> dict:
    return {"id": st.id, "name": st.name, "description": st.description, "color": st.color,
            "created_at": st.created_at, "updated_at": st.updated_at,
            "card_count": db.scalar(select(func.count(m.Card.id)).where(m.Card.stack_id == st.id)) or 0,
            "document_count": db.scalar(select(func.count(m.Document.id)).where(m.Document.stack_id == st.id)) or 0}


def ensure_profile(db: Session):
    if db.get(m.Profile, 1) is None:
        db.add(m.Profile(id=1, name="Local workspace"))
        db.flush()


@router.get("/stacks", response_model=s.Page[s.StackOut], tags=["stacks"])
def list_stacks(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(m.Stack)
    rows = db.scalars(q.order_by(m.Stack.created_at, m.Stack.id).limit(limit).offset(offset)).all()
    return {"items": [_stack_out(db, r) for r in rows], "total": count(db, q), "limit": limit, "offset": offset}


@router.post("/stacks", response_model=s.StackOut, status_code=201, tags=["stacks"])
def create_stack(body: s.StackIn, db: Session = Depends(get_db)):
    ensure_profile(db)
    st = m.Stack(**body.model_dump())
    db.add(st)
    db.flush()
    log_activity(db, "stack", "created", f"Stack created: {st.name}", st.id)
    db.commit()
    return _stack_out(db, st)


@router.get("/stacks/{stack_id}", response_model=s.StackOut, tags=["stacks"])
def get_stack(stack_id: int, db: Session = Depends(get_db)):
    return _stack_out(db, get_or_404(db, m.Stack, stack_id, "Stack"))


@router.patch("/stacks/{stack_id}", response_model=s.StackOut, tags=["stacks"])
def update_stack(stack_id: int, body: s.StackPatch, db: Session = Depends(get_db)):
    st = get_or_404(db, m.Stack, stack_id, "Stack")
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(st, k, v.strip() if k == "name" else v)
    log_activity(db, "stack", "updated", f"Stack updated: {st.name}", st.id)
    db.commit()
    return _stack_out(db, st)


@router.delete("/stacks/{stack_id}", status_code=204, tags=["stacks"])
def delete_stack(stack_id: int, db: Session = Depends(get_db)):
    st = get_or_404(db, m.Stack, stack_id, "Stack")
    log_activity(db, "stack", "deleted", f"Stack deleted: {st.name}", st.id, {"cards": len(st.cards)})
    ids = [c.id for c in st.cards]
    if ids:
        db.query(m.Relationship).filter(or_(m.Relationship.source_card_id.in_(ids),
                                            m.Relationship.target_card_id.in_(ids))).delete(synchronize_session=False)
    db.delete(st)
    db.commit()


# ------------------------------------------------------------------ cards
@router.get("/cards", response_model=s.Page[s.CardOut], tags=["cards"])
def list_cards(stack_id: int | None = None, q: str | None = Query(None, max_length=200), card_type: str | None = None,
               tag: str | None = Query(None, max_length=60), limit: int = Query(50, ge=1, le=200),
               offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    query = select(m.Card)
    if stack_id:
        query = query.where(m.Card.stack_id == stack_id)
    if card_type:
        query = query.where(m.Card.card_type == card_type)
    if tag:
        query = query.where(cast(m.Card.keywords, String).ilike(f"%{tag.replace('%', '')}%"))
    if q and q.strip():
        like = f"%{q.strip().replace('%', '').replace('_', '')}%"
        query = query.where(or_(m.Card.title.ilike(like), m.Card.summary.ilike(like), m.Card.content.ilike(like),
                                cast(m.Card.keywords, String).ilike(like)))
    total = count(db, query)
    rows = db.scalars(query.options(selectinload(m.Card.sources)).order_by(m.Card.position, m.Card.id)
                      .limit(limit).offset(offset)).all()
    return {"items": [card_out(c) for c in rows], "total": total, "limit": limit, "offset": offset}


def _detail(db: Session, c: m.Card) -> dict:
    siblings = db.scalars(select(m.Card.id).where(m.Card.stack_id == c.stack_id).order_by(m.Card.position, m.Card.id)).all()
    i = siblings.index(c.id)
    rels = db.scalars(select(m.Relationship).where(
        m.Relationship.status != "rejected",
        or_(m.Relationship.source_card_id == c.id, m.Relationship.target_card_id == c.id))).all()
    ids = {x for r in rels for x in (r.source_card_id, r.target_card_id)}
    titles = dict(db.execute(select(m.Card.id, m.Card.title).where(m.Card.id.in_(ids))).all()) if ids else {}
    return {**card_out(c), "content": c.content, "data": c.data or {}, "sources": c.sources,
            "relationships": [rel_out(r, titles) for r in rels],
            "prev_id": siblings[i - 1] if i > 0 else None,
            "next_id": siblings[i + 1] if i + 1 < len(siblings) else None,
            "position_in_stack": i + 1, "stack_size": len(siblings)}


@router.post("/cards", response_model=s.CardDetail, status_code=201, tags=["cards"])
def create_card(body: s.CardIn, db: Session = Depends(get_db)):
    get_or_404(db, m.Stack, body.stack_id, "Stack")
    c = card_svc.create_card(db, **body.model_dump())
    db.commit()
    return _detail(db, c)


@router.get("/cards/{card_id}", response_model=s.CardDetail, tags=["cards"])
def get_card(card_id: int, db: Session = Depends(get_db)):
    return _detail(db, get_or_404(db, m.Card, card_id, "Card"))


@router.patch("/cards/{card_id}", response_model=s.CardDetail, tags=["cards"])
def update_card(card_id: int, body: s.CardPatch, db: Session = Depends(get_db)):
    c = get_or_404(db, m.Card, card_id, "Card")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("stack_id"):
        get_or_404(db, m.Stack, changes["stack_id"], "Stack")
    card_svc.update_card(db, c, changes)
    db.commit()
    return _detail(db, c)


@router.delete("/cards/{card_id}", status_code=204, tags=["cards"])
def delete_card(card_id: int, db: Session = Depends(get_db)):
    card_svc.delete_card(db, get_or_404(db, m.Card, card_id, "Card"))
    db.commit()


@router.post("/cards/{card_id}/duplicate", response_model=s.CardDetail, status_code=201, tags=["cards"])
def duplicate_card(card_id: int, db: Session = Depends(get_db)):
    dup = card_svc.duplicate_card(db, get_or_404(db, m.Card, card_id, "Card"))
    db.commit()
    return _detail(db, dup)


@router.get("/cards/{card_id}/versions", response_model=list[s.VersionOut], tags=["cards"])
def card_versions(card_id: int, db: Session = Depends(get_db)):
    get_or_404(db, m.Card, card_id, "Card")
    return db.scalars(select(m.CardVersion).where(m.CardVersion.card_id == card_id).order_by(m.CardVersion.version.desc())).all()


@router.post("/cards/{card_id}/restore/{version}", response_model=s.CardDetail, tags=["cards"])
def restore_card(card_id: int, version: int, db: Session = Depends(get_db)):
    c = get_or_404(db, m.Card, card_id, "Card")
    try:
        card_svc.restore_version(db, c, version)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    return _detail(db, c)


# ------------------------------------------------------------------ relationships
@router.get("/relationships", response_model=s.Page[s.RelOut], tags=["relationships"])
def list_relationships(stack_id: int | None = None, status: s.RelStatus | None = None, card_id: int | None = None,
                       limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(m.Relationship)
    if stack_id:
        ids = select(m.Card.id).where(m.Card.stack_id == stack_id)
        q = q.where(m.Relationship.source_card_id.in_(ids), m.Relationship.target_card_id.in_(ids))
    if status:
        q = q.where(m.Relationship.status == status)
    if card_id:
        q = q.where(or_(m.Relationship.source_card_id == card_id, m.Relationship.target_card_id == card_id))
    total = count(db, q)
    rows = db.scalars(q.order_by(m.Relationship.id).limit(limit).offset(offset)).all()
    ids = {x for r in rows for x in (r.source_card_id, r.target_card_id)}
    titles = dict(db.execute(select(m.Card.id, m.Card.title).where(m.Card.id.in_(ids))).all()) if ids else {}
    return {"items": [rel_out(r, titles) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.post("/relationships", response_model=s.RelOut, status_code=201, tags=["relationships"])
def create_relationship(body: s.RelIn, db: Session = Depends(get_db)):
    if body.source_card_id == body.target_card_id:
        raise HTTPException(422, "A card cannot be related to itself")
    a = get_or_404(db, m.Card, body.source_card_id, "Card")
    b = get_or_404(db, m.Card, body.target_card_id, "Card")
    if relations.pair_exists(db, a.id, b.id):
        raise HTTPException(409, "These two cards are already connected. Edit or remove the existing relationship.")
    r = relations.create_relationship(db, source=a.id, target=b.id, label=body.label, origin="manual", status="approved",
                                      evidence=body.evidence)
    log_activity(db, "relationship", "created", f"Relationship created: {a.title} → {b.title} ({body.label})", r.id)
    db.commit()
    return rel_out(r, {a.id: a.title, b.id: b.title})


@router.patch("/relationships/{rel_id}", response_model=s.RelOut, tags=["relationships"])
def update_relationship(rel_id: int, body: s.RelPatch, db: Session = Depends(get_db)):
    r = get_or_404(db, m.Relationship, rel_id, "Relationship")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is not None:
            setattr(r, k, v.strip() if k == "label" else v)
    a, b = db.get(m.Card, r.source_card_id), db.get(m.Card, r.target_card_id)
    log_activity(db, "relationship", changes.get("status") or "updated",
                 f"Relationship {changes.get('status') or 'updated'}: {a.title} → {b.title} ({r.label})", r.id)
    db.commit()
    return rel_out(r, {a.id: a.title, b.id: b.title})


@router.delete("/relationships/{rel_id}", status_code=204, tags=["relationships"])
def delete_relationship(rel_id: int, db: Session = Depends(get_db)):
    r = get_or_404(db, m.Relationship, rel_id, "Relationship")
    log_activity(db, "relationship", "deleted", f"Relationship removed ({r.label})", r.id)
    db.delete(r)
    db.commit()


@router.post("/relationships/approve-all", tags=["relationships"])
def approve_all(stack_id: int, db: Session = Depends(get_db)):
    ids = select(m.Card.id).where(m.Card.stack_id == stack_id)
    rows = db.scalars(select(m.Relationship).where(
        m.Relationship.status == "suggested", m.Relationship.source_card_id.in_(ids))).all()
    for r in rows:
        r.status = "approved"
    if rows:
        log_activity(db, "relationship", "approved", f"{len(rows)} suggested relationship(s) approved in bulk", stack_id)
    db.commit()
    return {"approved": len(rows)}


# ------------------------------------------------------------------ graph
@router.get("/graph", tags=["graph"])
def graph(stack_id: int | None = None, document_id: int | None = None, types: str | None = None,
          include_suggested: bool = True, db: Session = Depends(get_db)):
    doc = get_or_404(db, m.Document, document_id, "Document") if document_id else None
    q = select(m.Card).options(selectinload(m.Card.sources))
    if stack_id:
        q = q.where(m.Card.stack_id == stack_id)
    if doc:
        # A card belongs to a document if it was generated from it, or cites it as a source (merged cards).
        cited = select(m.SourceReference.card_id).where(m.SourceReference.document_id == doc.id)
        q = q.where(or_(m.Card.document_id == doc.id, m.Card.id.in_(cited)))
    if types:
        q = q.where(m.Card.card_type.in_([t for t in types.split(",") if t]))
    cards = db.scalars(q.order_by(m.Card.id).limit(500)).all()
    ids = {c.id for c in cards}
    statuses = ["approved", "suggested"] if include_suggested else ["approved"]
    rels = db.scalars(select(m.Relationship).where(
        m.Relationship.status.in_(statuses), m.Relationship.source_card_id.in_(ids),
        m.Relationship.target_card_id.in_(ids))).all() if ids else []
    out = {"nodes": [{"id": c.id, "title": c.title, "card_type": c.card_type, "summary": c.summary[:200],
                      "stack_id": c.stack_id, "source_count": len(c.sources)} for c in cards],
           "edges": [{"id": r.id, "source": r.source_card_id, "target": r.target_card_id, "label": r.label,
                      "status": r.status, "origin": r.origin, "evidence": r.evidence,
                      "evidence_page": r.evidence_page, "confidence": r.confidence} for r in rels]}
    if doc:  # additive: only present for document-specific graphs
        out["document"] = {"id": doc.id, "filename": doc.filename, "status": doc.status, "stack_id": doc.stack_id}
    return out
