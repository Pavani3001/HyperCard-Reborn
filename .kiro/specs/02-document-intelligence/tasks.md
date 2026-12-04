# Design and tasks: Document intelligence

Design: PyMuPDF for PDFs. Background task with its own DB session. Failures store a safe message and log the traceback.

## Tasks

- [x] Extraction and chunking (services/extraction.py)
- [x] Upload validation and pipeline (services/documents.py, routers/documents.py)
- [x] Documents page with drag and drop, status, detail (frontend/app/documents)
- [x] Tests including scanned PDF, bad types, size limit, path traversal (tests/test_documents.py)
