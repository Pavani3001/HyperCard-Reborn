# Requirements: Knowledge graph

1. The graph SHALL show each card as a node and each non-rejected relationship as a labelled edge.
2. The system SHALL reject self-links and a second link between the same two cards.
3. AI relationships SHALL start as suggested (or structural approved) and carry an evidence quote.
4. WHEN a user approves, rejects, edits, creates or removes a relationship THEN it SHALL be persisted and logged.
5. A rejected AI relationship SHALL NOT be recreated automatically.
6. The graph SHALL support type filters, zoom, pan, and opening a card from a node.
