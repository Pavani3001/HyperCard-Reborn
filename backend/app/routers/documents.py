from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .. import schemas as s
from ..config import BACKEND_DIR, settings
from ..db import get_db
from ..services import documents as doc_svc
from ..services import storage
from ..services.cards import log_activity
from .common import count, get_or_404

router = APIRouter()
SAMPLES_DIR = next((d for d in (BACKEND_DIR / "samples", BACKEND_DIR.parent / "samples") if d.is_dir()), BACKEND_DIR.parent / "samples")  # backend/samples when the service root is backend/ (Vercel)


def _default_stack(db: Session) -> m.Stack:
    from .workspace import ensure_profile

    st = db.scalar(select(m.Stack).order_by(m.Stack.id).limit(1))
    if st is None:
        ensure_profile(db)
        st = m.Stack(name="My Knowledge", description="Default stack")
        db.add(st)
        db.flush()
    return st


def _process(background: BackgroundTasks, doc_id: int) -> None:
    """PROCESS_INLINE=true: process now, so the work finishes before the response (serverless hosts may freeze the
    function once it responds). Otherwise queue it as a background task that runs after the 202 response."""
    if settings.process_inline:
        doc_svc.process_document(doc_id)  # never raises: it records `failed` + a safe message itself
    else:
        background.add_task(doc_svc.process_document, doc_id)

@router.post("/documents", response_model=s.DocOut, status_code=202, tags=["documents"])
async def upload_document(background: BackgroundTasks, file: UploadFile = File(...), stack_id: int | None = Form(None),
                          db: Session = Depends(get_db)):
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)  # bounded read: never loads more than limit+1 bytes
    stack = get_or_404(db, m.Stack, stack_id, "Stack") if stack_id else _default_stack(db)
    try:
        doc = doc_svc.save_upload(db, filename=file.filename or "", data=data, stack_id=stack.id)
    except doc_svc.UploadError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except storage.StorageError as exc:
        raise HTTPException(502, "The file storage service is unavailable. Try again later.") from exc
    db.commit()
    await run_in_threadpool(_process, background, doc.id)  # inline: finishes before the response
    if settings.process_inline:
        db.refresh(doc)  # processing ran in another session; return its result
    return doc


@router.get("/documents", response_model=s.Page[s.DocOut], tags=["documents"])
def list_documents(stack_id: int | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=200),
                   offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    q = select(m.Document)
    if stack_id:
        q = q.where(m.Document.stack_id == stack_id)
    if status:
        q = q.where(m.Document.status == status)
    total = count(db, q)
    rows = db.scalars(q.order_by(m.Document.id.desc()).limit(limit).offset(offset)).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/documents/{doc_id}", response_model=s.DocOut, tags=["documents"])
def get_document(doc_id: int, db: Session = Depends(get_db)):
    return get_or_404(db, m.Document, doc_id, "Document")


@router.get("/documents/{doc_id}/chunks", response_model=s.Page[s.ChunkOut], tags=["documents"])
def document_chunks(doc_id: int, page: int | None = None, limit: int = Query(50, ge=1, le=200),
                    offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    get_or_404(db, m.Document, doc_id, "Document")
    q = select(m.DocumentChunk).where(m.DocumentChunk.document_id == doc_id)
    if page:
        q = q.where(m.DocumentChunk.page == page)
    total = count(db, q)
    return {"items": db.scalars(q.order_by(m.DocumentChunk.idx).limit(limit).offset(offset)).all(),
            "total": total, "limit": limit, "offset": offset}


@router.get("/documents/{doc_id}/cards", tags=["documents"])
def document_cards(doc_id: int, db: Session = Depends(get_db)):
    get_or_404(db, m.Document, doc_id, "Document")
    ids = db.scalars(select(m.SourceReference.card_id).where(m.SourceReference.document_id == doc_id).distinct()).all()
    rows = db.execute(select(m.Card.id, m.Card.title, m.Card.card_type).where(m.Card.id.in_(ids)).order_by(m.Card.id)).all() if ids else []
    return [{"id": r[0], "title": r[1], "card_type": r[2]} for r in rows]


@router.get("/documents/{doc_id}/file", tags=["documents"])
def document_file(doc_id: int, db: Session = Depends(get_db)):
    doc = get_or_404(db, m.Document, doc_id, "Document")
    media = "application/pdf" if doc.file_type == "pdf" else "text/plain; charset=utf-8"
    headers = {"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"}
    try:
        if settings.storage_backend == "local":  # streamed from disk, as before
            path = storage.local_path(doc.stored_name)
            if not path.is_file():
                raise storage.StoredFileMissing(doc.stored_name)
            return FileResponse(path, media_type=media, headers=headers)
        return Response(storage.read(doc.stored_name), media_type=media, headers=headers)
    except (storage.StoredFileMissing, ValueError) as exc:
        raise HTTPException(404, "The stored file is missing") from exc
    except storage.StorageError as exc:
        raise HTTPException(502, "The file storage service is unavailable. Try again later.") from exc


@router.post("/documents/{doc_id}/reprocess", response_model=s.DocOut, status_code=202, tags=["documents"])
def reprocess(doc_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    doc = get_or_404(db, m.Document, doc_id, "Document")
    if doc.status not in {"failed", "uploaded"}:
        raise HTTPException(409, "Only failed or unprocessed documents can be reprocessed (it would duplicate cards).")
    doc.status = "uploaded"
    db.commit()
    _process(background, doc.id)  # sync endpoint: FastAPI already runs it in a worker thread
    if settings.process_inline:
        db.refresh(doc)  # processing ran in another session; return its result
    return doc


@router.delete("/documents/{doc_id}", status_code=204, tags=["documents"])
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = get_or_404(db, m.Document, doc_id, "Document")
    log_activity(db, "document", "deleted", f"Document deleted: {doc.filename} (its cards are kept)", doc.id)
    doc_svc.delete_document_file(doc)
    db.delete(doc)
    db.commit()


@router.post("/sample/load", tags=["documents"])
def load_sample(db: Session = Depends(get_db)):
    """Runs the bundled sample documents through the same real pipeline as user uploads."""
    from .workspace import ensure_profile

    existing = db.scalar(select(m.Stack).where(m.Stack.name == "Robotics Research (sample)"))
    if existing:
        return {"stack_id": existing.id, "created": False, "documents": []}
    files = sorted(p for p in SAMPLES_DIR.glob("*") if p.suffix.lower() in {".pdf", ".md", ".txt"})
    if not files:
        raise HTTPException(404, "No sample documents were found on the server.")
    ensure_profile(db)
    st = m.Stack(name="Robotics Research (sample)", description="Sample documents processed by the real pipeline.", color="#0ea5e9")
    db.add(st)
    db.flush()
    db.commit()
    ids = []
    for p in files:
        doc = doc_svc.save_upload(db, filename=p.name, data=Path(p).read_bytes(), stack_id=st.id)
        db.commit()
        doc_svc.process_document(doc.id)
        ids.append(doc.id)
    return {"stack_id": st.id, "created": True, "documents": ids}
