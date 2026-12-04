# Requirements: Document intelligence

1. WHEN a file is uploaded THEN the system SHALL accept only .pdf .txt .md .markdown, within MAX_UPLOAD_MB, with matching content, stored under a random name.
2. WHEN processing starts THEN the document status SHALL move uploaded, processing, processed or failed, and the UI SHALL poll it.
3. WHEN a PDF has no text layer THEN the document SHALL fail with a message that names scanned PDFs and the missing OCR.
4. WHEN text is extracted THEN chunks SHALL keep page numbers.
5. WHEN a document is deleted THEN generated cards SHALL keep their quotes and document names.
6. The summary, keywords and entities SHALL record whether they came from extraction or an LLM.
