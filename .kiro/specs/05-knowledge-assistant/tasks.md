# Design and tasks: Knowledge assistant

Design: BM25 is rebuilt per query over current chunks and cards. Fine for hundreds of documents, not for very large corpora.

## Tasks

- [x] Retrieval, intents (relation, overview, documents, passages) (services/assistant.py)
- [x] Chat UI with clickable citations and source viewer (frontend/app/assistant, components/DocViewer.tsx)
- [x] Tests including no-answer, scoping, LLM validation (tests/test_assistant.py)
- [ ] Embedding retrieval (pgvector) (future work)
