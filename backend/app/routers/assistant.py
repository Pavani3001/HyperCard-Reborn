from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .. import schemas as s
from ..db import get_db
from ..services import assistant as svc
from .common import count, get_or_404

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/ask")
def ask(body: s.AskIn, db: Session = Depends(get_db)):
    conv = get_or_404(db, m.Conversation, body.conversation_id, "Conversation") if body.conversation_id else None
    if conv is None:
        conv = m.Conversation(title=body.question[:80])
        db.add(conv)
        db.flush()
    db.add(m.Message(conversation_id=conv.id, role="user", content=body.question))
    res = svc.ask(db, body.question, body.stack_id)
    content = res["answer"] + (f"\n\n_{res['note']}_" if res.get("note") else "")
    msg = m.Message(conversation_id=conv.id, role="assistant", content=content, citations=res["citations"],
                    mode=res["mode"], answered=res["answered"])
    db.add(msg)
    db.commit()
    return {"conversation_id": conv.id, "message": s.MessageOut.model_validate(msg).model_dump(mode="json"),
            "intent": res["intent"]}


@router.get("/conversations", response_model=s.Page[s.ConversationOut])
def conversations(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(m.Conversation)
    return {"items": db.scalars(q.order_by(m.Conversation.id.desc()).limit(limit).offset(offset)).all(),
            "total": count(db, q), "limit": limit, "offset": offset}


@router.get("/conversations/{conv_id}/messages", response_model=list[s.MessageOut])
def messages(conv_id: int, db: Session = Depends(get_db)):
    get_or_404(db, m.Conversation, conv_id, "Conversation")
    return db.scalars(select(m.Message).where(m.Message.conversation_id == conv_id).order_by(m.Message.id)).all()


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: int, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, m.Conversation, conv_id, "Conversation"))
    db.commit()
