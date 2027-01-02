-- ============================================================
-- Migration 0037: admin_audit_log
-- SECURITY: Creates immutable audit log for admin authentication
-- and privileged actions (FINDING-003).
--
-- HOW TO RUN:
--   Paste this entire file into Supabase SQL Editor on project
--   lvloaweijidgcuezdnmu and click RUN.
--
-- This table is append-only: no UPDATE or DELETE granted to any role.
-- Only service_role (the Flask backend) may INSERT.
-- ============================================================

begin;

CREATE TABLE IF NOT EXISTS public.admin_audit_log (
    id          BIGSERIAL    PRIMARY KEY,
    action      TEXT         NOT NULL,          -- e.g. 'login_success', 'login_failed', 'order_refund'
    detail      TEXT         NOT NULL DEFAULT '{}',  -- JSON string; not JSONB so it can't be queried/indexed by anon
    ip          TEXT,                           -- IP or CF-Connecting-IP header value
    user_agent  TEXT,
    success     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Index for time-range queries from admin dashboard
CREATE INDEX IF NOT EXISTS admin_audit_log_created_at_idx
    ON public.admin_audit_log (created_at DESC);

-- Index to quickly find failed login attempts
CREATE INDEX IF NOT EXISTS admin_audit_log_action_success_idx
    ON public.admin_audit_log (action, success);

-- ── Lock down access ────────────────────────────────────────
-- Public, anon, authenticated roles get NOTHING.
-- Only service_role (Flask backend via SUPABASE_SERVICE_KEY) may INSERT.
-- No role gets UPDATE or DELETE — this table is append-only.

REVOKE ALL ON public.admin_audit_log FROM PUBLIC;
REVOKE ALL ON public.admin_audit_log FROM anon;
REVOKE ALL ON public.admin_audit_log FROM authenticated;

GRANT SELECT, INSERT ON public.admin_audit_log TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.admin_audit_log_id_seq TO service_role;

-- ── RLS: enabled but allow service_role to bypass ───────────
ALTER TABLE public.admin_audit_log ENABLE ROW LEVEL SECURITY;

-- service_role bypasses RLS automatically in Supabase
-- No policies needed for anon/authenticated — they have no grants.

COMMENT ON TABLE public.admin_audit_log IS
    'Append-only audit log of admin authentication and privileged actions. '
    'Written by Flask backend (service_role). Never modified or deleted.';

COMMENT ON COLUMN public.admin_audit_log.action IS
    'Short action code: login_success, login_failed, login_failed_totp, '
    'order_refund, payout_approved, user_banned, etc.';

commit;
