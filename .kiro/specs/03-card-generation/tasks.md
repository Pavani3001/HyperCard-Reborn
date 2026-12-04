# Design and tasks: Intelligent card generation

Design: both paths return Analysis(drafts). Heuristics are intentionally conservative; generic words are filtered (GENERIC set in nlp.py).

## Tasks

- [x] Extractive analysis: paper, concept, algorithm, dataset, finding, entity, question (services/cardgen.py)
- [x] LLM analysis with quote verification (services/cardgen.py, services/llm.py)
- [x] Cross-document merge (services/documents.py)
- [x] Tests with a fake LLM provider (tests/test_assistant.py)
- [ ] Run against a real LLM (needs a user-supplied key or local model)
