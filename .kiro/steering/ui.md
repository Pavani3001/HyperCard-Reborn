# UI guidance

- Look: modern knowledge workspace with a classic-HyperCard accent. Cards are bordered "index card" panels with a
  top title bar, a card-type chip and a card number ("Card 3 of 12"). Light and dark themes via CSS variables.
- Layout: left sidebar navigation (Dashboard, Workspace, Documents, Graph, Assistant, Action Studio), content on the right.
  Collapses to a top bar on small screens.
- Every visible control must work, or be disabled with an explanatory tooltip. No decorative buttons.
- Show provenance everywhere: a `generated_by` badge, source chips (`doc name, p.N`) that open the document view,
  and dashed edges for unreviewed AI relationships.
- Empty states say what to do next (e.g. "Upload a document or load the sample stack").
- Errors from the API are shown inline using the API's `detail` message.
- API base URL comes from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).
