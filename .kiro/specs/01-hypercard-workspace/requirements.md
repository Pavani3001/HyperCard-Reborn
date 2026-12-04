# Requirements: HyperCard workspace

1. WHEN a user creates a stack with a blank name THEN the API SHALL reject it with a readable 422 message.
2. WHEN a user creates, edits, duplicates or deletes a card THEN the system SHALL persist it and write a card_versions snapshot and an activity_log row for each change.
3. WHEN a card edit changes nothing THEN the system SHALL NOT create a new version.
4. WHEN a user opens a card THEN the system SHALL show its position in the stack and previous/next navigation.
5. WHEN a user searches or filters by text, type or keyword THEN the list SHALL be paginated and filtered server side.
6. WHEN a user restores a version THEN the system SHALL create a new version holding the old content.
7. WHEN a stack is deleted THEN its cards and their relationships SHALL be removed; documents SHALL be kept.
