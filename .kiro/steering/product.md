# HyperCard Reborn: product guidance

Tagline: *From forgotten cards to living intelligence.*

HyperCard Reborn turns uploaded documents (PDF, TXT, Markdown) into a connected stack of knowledge cards.
Users can explore the cards in a graph, ask questions with cited answers, and run approved actions on cards.
The central idea is **Knowledge-to-Execution (K2E)**: static information becomes connected and actionable.

## Vocabulary (use these terms consistently)
- **Stack**: a named collection of cards (like a HyperCard stack).
- **Card**: one knowledge object. Types: `concept`, `paper`, `algorithm`, `dataset`, `finding`, `entity`, `question`, `note`.
- **Relationship**: a labelled, directed edge between two cards. Status: `suggested`, `approved`, `rejected`.
  AI-created edges start as `suggested` and carry an `evidence` quote.
- **Source reference**: a link from a card to a document, chunk and page, with a verbatim quote.
- **Action**: an allowlisted, predefined function that runs on selected cards after explicit user approval.
- **Execution**: one recorded run of an action (`pending_approval`, `succeeded`, `failed`, `rejected`).

## Honesty rules (non-negotiable)
1. Never present extractive/heuristic output as LLM output. Every generated artifact records `generated_by`
   (`extractive` or `llm:<model>`) and the UI shows it.
2. Every AI-generated card, relationship and answer must be traceable to a verbatim quote in an uploaded document.
   LLM-produced quotes are verified against the source text; unsupported items are dropped.
3. If the knowledge base does not contain the answer, say so. Do not guess.
4. Contradictions are *candidates for human review*, never conclusions.
5. Do not ship hardcoded demo answers. Sample documents go through the real pipeline.
