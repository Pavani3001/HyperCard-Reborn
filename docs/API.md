# API

Base URL `http://localhost:8000/api`. Interactive docs at `/docs`. Errors are `{"detail": "message"}`. List endpoints return `{items, total, limit, offset}`.

| Method & path | Purpose |
|---|---|
| GET `/health` | Status and active AI mode |
| GET `/dashboard` | Counts, cards by type, recent activity |
| GET `/activity?kind&limit&offset` | Activity history |
| GET `/search?q&stack_id` | Ranked cards and passages |
| GET `/conflicts?stack_id` | Possible contradictions (candidates only) |
| GET/POST `/stacks`, GET/PATCH/DELETE `/stacks/{id}` | Stacks |
| GET `/cards?stack_id&q&card_type&tag&limit&offset` | List and filter cards |
| POST `/cards`, GET/PATCH/DELETE `/cards/{id}` | Card CRUD (GET includes sources, links, prev/next) |
| POST `/cards/{id}/duplicate` | Duplicate with sources |
| GET `/cards/{id}/versions`, POST `/cards/{id}/restore/{version}` | History and restore |
| GET/POST `/relationships`, PATCH/DELETE `/relationships/{id}` | Links. `status`: suggested, approved, rejected. 409 if the pair is already linked |
| POST `/relationships/approve-all?stack_id` | Approve all suggestions in a stack |
| GET `/graph?stack_id&types&include_suggested` | Nodes and edges |
| POST `/documents` (multipart `file`, `stack_id`) | Upload, returns 202 and processes in background |
| GET `/documents`, `/documents/{id}`, `/{id}/chunks?page`, `/{id}/cards`, `/{id}/file` | Library, text, generated cards, original file |
| POST `/documents/{id}/reprocess`, DELETE `/documents/{id}` | Retry failed, delete (cards kept) |
| POST `/sample/load` | Process bundled sample documents |
| POST `/assistant/ask` `{question, conversation_id?, stack_id?}` | Answer with `citations[]` (`n, kind, title, quote, card_id, document_id, document_name, page`) |
| GET `/assistant/conversations`, `/conversations/{id}/messages`, DELETE | Conversations |
| GET `/actions` | Action catalogue with parameter schema |
| POST `/actions/executions` `{action_key, card_ids, params}` | Create a **pending** execution (nothing runs) |
| POST `/actions/executions/{id}/approve` or `/reject` | Approve and run, or reject |
| GET `/actions/executions`, `/{id}`, `/{id}/download` | History, detail, result file |

Upload errors: 400 empty, 413 too large, 415 wrong type or content. Processing errors (scanned PDF, too little text) appear as `status: "failed"` with `error` on the document.
