-- Manual migration for an existing public.auth_session table.
-- Review and run in pgAdmin only after owner approval; do not apply automatically.
-- Deploy this migration before starting the backend code that reads last_activity_at.
-- Existing sessions are conservatively backfilled from creation time, so previously
-- idle sessions may need to sign in again; no sessions or accounts are deleted.
BEGIN;

ALTER TABLE public.auth_session
    ADD COLUMN last_activity_at TIMESTAMPTZ;

UPDATE public.auth_session
SET last_activity_at = created_at;

ALTER TABLE public.auth_session
    ALTER COLUMN last_activity_at SET DEFAULT now(),
    ALTER COLUMN last_activity_at SET NOT NULL;

COMMIT;
