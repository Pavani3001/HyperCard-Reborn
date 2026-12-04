# Design and tasks: Testing and integration

Design: tests never touch backend/data. The LLM is replaced by a fake provider in tests.

## Tasks

- [x] 65 backend tests (backend/tests)
- [x] npm run lint and npm run build (frontend)
- [x] scripts/e2e_demo.py (live API)
- [x] Playwright UI tests (frontend/e2e)
- [x] Restart persistence check (manual: counts identical after restart)
- [ ] Docker image build and PostgreSQL run (not tested)
