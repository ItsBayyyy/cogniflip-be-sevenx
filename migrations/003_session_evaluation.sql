BEGIN;

-- Persist the Professor evaluation so reopening a report does not re-run the
-- LLM. evaluation_message_count ties the stored result to the transcript it
-- scored; a longer transcript invalidates it.
ALTER TABLE sessions
    ADD COLUMN IF NOT EXISTS evaluation JSONB,
    ADD COLUMN IF NOT EXISTS evaluation_message_count INTEGER;

COMMIT;
