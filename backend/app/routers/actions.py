from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .. import schemas as s
from ..db import get_db
from ..services import actions as svc
from .common import count, get_or_404

router = APIRouter(prefix="/actions", tags=["actions"])


def _out(ex: m.ActionExecution) -> dict:
    spec = svc.ACTIONS.get(ex.action_key)
    return {"id": ex.id, "action_key": ex.action_key, "card_ids": ex.card_ids, "params": ex.params, "status": ex.status,
            "result": ex.result, "error": ex.error, "created_at": ex.created_at, "approved_at": ex.approved_at,
            "finished_at": ex.finished_at, "duration_ms": ex.duration_ms, "action_name": spec.name if spec else ex.action_key}


@router.get("")
def list_actions():
    return [svc.spec_public(a) for a in svc.ACTIONS.values()]


@router.post("/executions", response_model=s.ExecOut, status_code=201)
def request_execution(body: s.ExecIn, db: Session = Depends(get_db)):
    """Creates a pending execution. Nothing runs until /approve is called."""
    try:
        ex = svc.request_execution(db, body.action_key, body.card_ids, body.params)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except svc.ValidationFailed as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return _out(ex)


@router.get("/executions", response_model=s.Page[s.ExecOut])
def list_executions(status: str | None = None, action_key: str | None = None, limit: int = Query(30, ge=1, le=100),
                    offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(m.ActionExecution)
    if status:
        q = q.where(m.ActionExecution.status == status)
    if action_key:
        q = q.where(m.ActionExecution.action_key == action_key)
    rows = db.scalars(q.order_by(m.ActionExecution.id.desc()).limit(limit).offset(offset)).all()
    return {"items": [_out(r) for r in rows], "total": count(db, q), "limit": limit, "offset": offset}


@router.get("/executions/{ex_id}", response_model=s.ExecOut)
def get_execution(ex_id: int, db: Session = Depends(get_db)):
    return _out(get_or_404(db, m.ActionExecution, ex_id, "Execution"))


@router.post("/executions/{ex_id}/approve", response_model=s.ExecOut)
def approve(ex_id: int, db: Session = Depends(get_db)):
    ex = get_or_404(db, m.ActionExecution, ex_id, "Execution")
    try:
        svc.approve_and_run(db, ex)
    except svc.ValidationFailed as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return _out(ex)


@router.post("/executions/{ex_id}/reject", response_model=s.ExecOut)
def reject(ex_id: int, db: Session = Depends(get_db)):
    ex = get_or_404(db, m.ActionExecution, ex_id, "Execution")
    try:
        svc.reject_execution(db, ex)
    except svc.ValidationFailed as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return _out(ex)


@router.get("/executions/{ex_id}/download", response_class=PlainTextResponse)
def download(ex_id: int, db: Session = Depends(get_db)):
    ex = get_or_404(db, m.ActionExecution, ex_id, "Execution")
    if ex.status != "succeeded" or not ex.result:
        raise HTTPException(409, "This execution has no result to download")
    ext = "py" if ex.result.get("format") == "python" else "md"
    return PlainTextResponse(ex.result["output"], headers={
        "Content-Disposition": f'attachment; filename="{ex.action_key}-{ex.id}.{ext}"', "X-Content-Type-Options": "nosniff"})
