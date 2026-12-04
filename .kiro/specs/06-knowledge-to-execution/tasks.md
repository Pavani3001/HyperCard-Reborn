# Design and tasks: Knowledge-to-Execution engine

Design: pure functions in a 2-worker thread pool. A timeout stops waiting but cannot kill the thread; acceptable only because actions are bounded and pure.

## Tasks

- [x] Registry and lifecycle (services/actions.py)
- [x] Endpoints and download (routers/actions.py)
- [x] Action Studio with approval dialog and history (frontend/app/actions)
- [x] Tests: approval gate, timeout, crash containment, injection, no secrets (tests/test_actions.py)
