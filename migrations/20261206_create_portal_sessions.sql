CREATE TABLE IF NOT EXISTS public.portal_sessions (
    token_hash CHAR(64) PRIMARY KEY,
    session_kind TEXT NOT NULL CHECK (session_kind IN ('staff', 'customer')),
    subject_id INTEGER NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_portal_sessions_expiry
    ON public.portal_sessions (expires_at);

CREATE INDEX IF NOT EXISTS idx_portal_sessions_subject
    ON public.portal_sessions (session_kind, subject_id);
