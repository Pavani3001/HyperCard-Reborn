"""Document upload validation and the processing pipeline (extract -> chunk -> analyse -> cards -> relationships)."""
import hashlib
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import settings
from ..db import SessionLocal
from . import cardgen, relations
from .cards import add_source, create_card, log_activity
from .extraction import Chunk, ExtractionError, chunk_pages, extract_pages, file_type_for, sniff_ok
from .nlp import norm_title

log = logging.getLogger("hypercard.documents")


class UploadError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def save_upload(db: Session, *, filename: str, data: bytes, stack_id: int | None) -> m.Document:
    clean_name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    if not clean_name:
        raise UploadError("The file has no name.")
    try:
        ftype = file_type_for(clean_name)
    except ExtractionError as exc:
        raise UploadError(str(exc), 415) from exc
    if not data:
        raise UploadError("The uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise UploadError(f"File is larger than the {settings.max_upload_mb} MB limit.", 413)
    if not sniff_ok(ftype, data[:2048]):
        raise UploadError("The file content does not match its extension (expected a valid "
                          f"{'PDF' if ftype == 'pdf' else 'text'} file).", 415)
    digest = hashlib.sha256(data).hexdigest()
    stored = f"{uuid.uuid4().hex}.{ftype}"
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    (settings.upload_dir / stored).write_bytes(data)
    doc = m.Document(stack_id=stack_id, filename=clean_name[:255], stored_name=stored, file_type=ftype,
                     size_bytes=len(data), sha256=digest, status="uploaded")
    db.add(doc)
    db.flush()
    log_activity(db, "document", "uploaded", f"Document uploaded: {doc.filename}", doc.id, {"size": len(data)})
    return doc


def delete_document_file(doc: m.Document):
    p = settings.upload_dir / doc.stored_name
    if p.is_file() and p.resolve().parent == settings.upload_dir.resolve():
        p.unlink(missing_ok=True)


def process_document(doc_id: int) -> None:
    """Runs in a background task with its own session. Always leaves the document in `processed` or `failed`."""
    db = SessionLocal()
    try:
        doc = db.get(m.Document, doc_id)
        if doc is None:
            return
        doc.status, doc.error = "processing", None
        db.commit()
        try:
            _run(db, doc)
        except ExtractionError as exc:
            db.rollback()
            _fail(db, doc_id, str(exc))
        except Exception as exc:  # unexpected: record a safe message, keep the traceback in logs
            db.rollback()
            log.exception("Processing failed for document %s", doc_id)
            _fail(db, doc_id, f"Unexpected error while processing ({type(exc).__name__}). See server logs.")
    finally:
        db.close()


def _fail(db: Session, doc_id: int, message: str):
    doc = db.get(m.Document, doc_id)
    doc.status, doc.error = "failed", message
    log_activity(db, "document", "failed", f"Processing failed: {doc.filename}", doc.id, {"error": message})
    db.commit()


def _run(db: Session, doc: m.Document):
    path = settings.upload_dir / doc.stored_name
    pages = extract_pages(path, doc.file_type)
    chunk_data = chunk_pages(pages)
    if not chunk_data:
        raise ExtractionError("No text could be extracted from the document.")
    db.query(m.DocumentChunk).filter(m.DocumentChunk.document_id == doc.id).delete()
    rows = [m.DocumentChunk(document_id=doc.id, idx=c.idx, page=c.page, text=c.text) for c in chunk_data]
    db.add_all(rows)
    db.flush()
    row_by_idx = {r.idx: r for r in rows}
    doc.char_count = sum(len(p.text) for p in pages)
    if doc.file_type == "pdf":
        doc.page_count = max((p.number or 0) for p in pages) or None

    analysis = cardgen.analyze(doc.filename, [Chunk(r.idx, r.page, r.text) for r in rows])
    doc.summary, doc.generated_by = analysis.summary, analysis.generated_by
    doc.keywords, doc.entities = analysis.keywords, analysis.entities

    if doc.stack_id is None:
        raise ExtractionError("The document is not assigned to a stack.")
    existing = {(c.card_type, norm_title(c.title)): c for c in
                db.scalars(select(m.Card).where(m.Card.stack_id == doc.stack_id)).all()}
    created, merged = [], 0
    for d in analysis.drafts:
        key = (d.card_type, norm_title(d.title))
        card = existing.get(key)
        if card is not None and card.document_id != doc.id:
            merged += 1  # same knowledge from another document: add provenance, do not duplicate
        elif card is not None:
            continue
        else:
            card = create_card(db, stack_id=doc.stack_id, title=d.title, card_type=d.card_type, summary=d.summary,
                               content=d.content, keywords=d.keywords, data=d.data, generated_by=analysis.generated_by,
                               document_id=doc.id, note=f"Generated from {doc.filename}")
            existing[key] = card
        for q in d.quotes:
            add_source(db, card, document=doc, chunk=row_by_idx.get(q.chunk_idx), quote=q.text)
        created.append((card, d.aliases or [d.title]))
    db.flush()
    sents = cardgen._sentences([Chunk(r.idx, r.page, r.text) for r in rows])
    rel_count = relations.suggest_for_cards(db, created, sents, doc)
    doc.card_count = len(created) - merged
    doc.status, doc.error = "processed", None
    doc.processed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    log_activity(db, "document", "processed", f"Document processed: {doc.filename}", doc.id,
                 {"cards_created": doc.card_count, "cards_merged": merged, "relationships": rel_count,
                  "generated_by": analysis.generated_by, "notes": analysis.notes})
    db.commit()
