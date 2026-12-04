# Requirements: Knowledge-to-Execution engine

1. Only registered actions SHALL be runnable. Model or document text SHALL never be executed.
2. WHEN an execution is requested THEN it SHALL be created as pending_approval with validated parameters and card count, and SHALL NOT run.
3. WHEN the user approves THEN the action SHALL run once with a timeout; reject or repeated approval SHALL be refused.
4. Actions SHALL receive plain snapshots and no secrets.
5. Every request, approval, result and error SHALL be stored and appear in history.
6. The system SHALL provide at least five actions, including a calculation over structured card data.
