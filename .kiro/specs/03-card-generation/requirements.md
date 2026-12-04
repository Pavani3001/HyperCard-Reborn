# Requirements: Intelligent card generation

1. Every generated card SHALL have title, summary, content, type, keywords, created_at and at least one source quote.
2. Every source quote of an extractive card SHALL be a verbatim sentence of the document.
3. WHEN an LLM proposes a card whose quote is not found in the document THEN the card SHALL be discarded and the discard SHALL be logged.
4. WHEN the LLM fails THEN the system SHALL fall back to extractive mode and record that.
5. WHEN the same card (type and normalised title) exists in the stack THEN the new document's quote SHALL be added to it instead of creating a duplicate.
6. Numbers in findings SHALL be stored as structured metrics (name, value, unit, context).
