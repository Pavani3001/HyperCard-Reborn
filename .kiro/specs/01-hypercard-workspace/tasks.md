# Design and tasks: HyperCard workspace

Design: cards.py is the only writer of cards. Keywords are de-duplicated case-insensitively. Card.data holds structured fields such as metrics.

## Tasks

- [x] Models, migration 0001, stack and card routers (backend/app/models.py, routers/workspace.py)
- [x] Card service with versions and activity (services/cards.py)
- [x] Workspace page, CardView, CardEditor (frontend/app/workspace, components/Card*.tsx)
- [x] Tests (backend/tests/test_workspace.py; e2e/demo.spec.ts (create, edit, history, delete))
