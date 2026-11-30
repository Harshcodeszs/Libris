-- Review and run manually in pgAdmin after the existing account table is present.
-- Do not run this script against production without a separately approved migration.
CREATE TABLE public.auth_session (
    session_id UUID PRIMARY KEY,
    account_id INTEGER NOT NULL
        REFERENCES public.account(account_id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_activity_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    CONSTRAINT auth_session_valid_expiry
        CHECK (expires_at > created_at),
    CONSTRAINT auth_session_valid_revocation
        CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);

CREATE INDEX idx_auth_session_account_active
    ON public.auth_session(account_id)
    WHERE revoked_at IS NULL;

CREATE INDEX idx_auth_session_expires_at
    ON public.auth_session(expires_at);
