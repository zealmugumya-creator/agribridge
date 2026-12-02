-- Migration 0037 rollback: drop admin_audit_log
-- WARNING: This permanently deletes all admin audit history.
-- Only run if you are certain no audit data needs to be retained.

DROP TABLE IF EXISTS public.admin_audit_log;
