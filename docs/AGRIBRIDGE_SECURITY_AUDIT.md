# AGRIBRIDGE SECURITY AUDIT REPORT

**Document Reference:** AGRI-SEC-AUDIT-001  
**Version:** 1.0  
**Date:** 2 December 2026  
**Classification:** CONFIDENTIAL — Internal Use Only  
**Prepared by:** Security Review (Claude AI Security Analysis)  
**Reviewed by:** Mugumya Zeal, Director/CEO, AgriBridge  
**Next Review:** 2 June 2027  

---

## Executive Summary

This security audit was conducted in accordance with Phase 1 of the AgriBridge Enterprise Security, Protection & Trust Framework. The audit covers the complete AgriBridge application stack: Flask backend (`app.py`), React frontend (`react-app/`), static HTML assets (`static/`), Supabase database configuration, Cloudflare Workers deployment, and all payment gateway integrations.

**Audit scope:**
- Backend: Flask application on Render.com (`https://agribridge-1-og7a.onrender.com`)
- Frontend: React SPA + static HTML on Cloudflare Workers (`agribrige.com`)
- Database: Supabase project `lvloaweijidgcuezdnmu` (PostgreSQL + GoTrue Auth + RLS)
- Payment providers: MTN MoMo, Airtel Money, Flutterwave, Pesapal, COD, Bank Transfer
- Infrastructure: 36 Supabase migrations, Redis rate limiter, Africa's Talking SMS/USSD

**Summary of findings:**

| Severity | Count |
|----------|-------|
| 🔴 Critical | 2 |
| 🟠 High | 3 |
| 🟡 Medium | 3 |
| 🔵 Low | 1 |
| ⚪ Informational | 2 |
| **Total** | **11** |

**Overall risk rating: HIGH** — Two critical vulnerabilities directly enable financial fraud (fake payment completion) and must be fixed before any further payment volume growth.

---

## Phase 18 Compliance Notice

> Per the AgriBridge Security Framework Phase 18: **No production database migration, credential rotation, permission change or deployment has been made without explicit approval.** This document presents findings only. Proposed code fixes and SQL migrations are provided as copyable drafts. Each requires explicit approval before deployment.

---

## Findings

---

### FINDING-001 — MTN MoMo Webhook Has No Signature Verification

**Severity:** 🔴 CRITICAL  
**Status:** ✅ Code patched — awaiting deployment to production (Render)  
**Affected component:** `app.py` → `pay_webhook_mtn_momo()` route `/api/pay/webhook/mtn_momo`  
**CWE:** CWE-345 (Insufficient Verification of Data Authenticity)  
**OWASP:** A07:2021 – Identification and Authentication Failures  

**Evidence:**

```python
@app.route('/api/pay/webhook/mtn_momo', methods=['PUT', 'POST'])
def pay_webhook_mtn_momo():
    body = request.get_json(force=True, silent=True) or {}
    ref_id = str(body.get('referenceId') or body.get('externalId') or '')[:80]
    status = str(body.get('status') or '').upper()
    # ← NO HMAC/signature check here
    if status == 'SUCCESSFUL':
        _mark_orders_paid(order_ref, provider='mtn_momo', ...)
```

The webhook endpoint accepts any HTTP request from any IP address. There is no HMAC signature check, no IP allowlist, no shared secret, and no API key requirement.

**Potential impact:**

Any attacker who knows the webhook URL (discoverable by scanning or inspecting network traffic) can send a crafted POST request with `{"status": "SUCCESSFUL", "externalId": "<any_order_ref>"}` and mark any pending order as paid — without paying a single shilling. This is a direct financial fraud vector. At scale, this could drain inventory without payment.

**Attack proof of concept (illustrative):**

```bash
curl -s -X POST https://agribridge-1-og7a.onrender.com/api/pay/webhook/mtn_momo \
  -H "Content-Type: application/json" \
  -d '{"externalId": "ORDER-12345", "status": "SUCCESSFUL"}'
```

**Recommended remediation:**

MTN MoMo does not provide HMAC signatures on webhook delivery (a known limitation of the sandbox and production API). The correct mitigations are:

1. **IP allowlist** — MTN MoMo production webhooks originate from known MTN infrastructure IPs. Only accept requests from those IP ranges. Implement at the Flask level or Cloudflare WAF.

2. **Mandatory re-verification** — After receiving any webhook claiming `SUCCESSFUL`, call the MTN MoMo API (`GET /collection/v1_0/requesttopay/{referenceId}`) to verify the transaction status server-to-server before marking the order paid. Never trust the webhook body alone.

3. **HMAC callback token** (if MTN supports in production) — Set a callback URL with an embedded secret token: `https://agribridge-1-og7a.onrender.com/api/pay/webhook/mtn_momo?token=<SECRET>` and reject requests where `request.args.get('token')` does not match.

**Proposed code fix (requires approval before deploying):**

```python
MTN_WEBHOOK_TOKEN = os.environ.get('MTN_WEBHOOK_TOKEN', '')  # add to Render env vars

@app.route('/api/pay/webhook/mtn_momo', methods=['PUT', 'POST'])
def pay_webhook_mtn_momo():
    # --- ADDED: token check ---
    if MTN_WEBHOOK_TOKEN:
        provided = request.args.get('token', '')
        if not hmac.compare_digest(provided, MTN_WEBHOOK_TOKEN):
            log.warning('mtn_webhook.invalid_token', ip=request.remote_addr)
            return jsonify({'status': 'unauthorized'}), 401

    body = request.get_json(force=True, silent=True) or {}
    ref_id = str(body.get('referenceId') or body.get('externalId') or '')[:80]
    status = str(body.get('status') or '').upper()

    # --- ADDED: re-verify with MTN API before marking paid ---
    if status == 'SUCCESSFUL' and ref_id:
        verified_status = _mtn_verify_payment(ref_id)   # calls GET /requesttopay/{id}
        if verified_status != 'SUCCESSFUL':
            log.warning('mtn_webhook.unverified_success',
                        ref=ref_id, claimed=status, actual=verified_status)
            return jsonify({'status': 'ignored'}), 200

    # rest of handler unchanged ...
```

**New environment variable required:**
```
MTN_WEBHOOK_TOKEN=<random-32-char-hex>   # generate: python -c "import secrets; print(secrets.token_hex(32))"
```
Register this token in the MTN MoMo Developer portal as the callback URL token when going live.

**Verification method:** Send a crafted fake-success POST to the webhook endpoint (without a valid token) and confirm it returns 401. Then send a legitimate payment and confirm the order is not marked paid until the re-verification API call succeeds.

---

### FINDING-002 — Airtel Money Webhook Has No Signature Verification

**Severity:** 🔴 CRITICAL  
**Status:** ✅ Code patched — awaiting deployment to production (Render)  
**Affected component:** `app.py` → `pay_webhook_airtel_momo()` route `/api/pay/webhook/airtel_momo`  
**CWE:** CWE-345 (Insufficient Verification of Data Authenticity)  
**OWASP:** A07:2021 – Identification and Authentication Failures  

**Evidence:**

```python
@app.route('/api/pay/webhook/airtel_momo', methods=['POST'])
def pay_webhook_airtel_momo():
    body = request.get_json(force=True, silent=True) or {}
    txn = body.get('transaction', {}) or {}
    status = str(txn.get('status') or body.get('status') or '').upper()
    # ← NO signature check
    if status in ('TS', 'SUCCESS', 'SUCCESSFUL'):
        _mark_orders_paid(order_ref, provider='airtel_momo', ...)
```

Same vulnerability as FINDING-001 but for the Airtel Money payment flow. The endpoint accepts any POST request and marks orders paid based solely on the request body content.

**Potential impact:** Identical to FINDING-001 — an attacker can mark any Airtel order as paid without paying.

**Recommended remediation:**

Same approach as FINDING-001:

1. **Callback token in URL** — Add `?token=<SECRET>` to the Airtel callback URL registered in the portal.
2. **Re-verify with Airtel API** — After receiving any `TS`/`SUCCESS` status, call the Airtel Money transaction status API to confirm payment before calling `_mark_orders_paid()`.

**Proposed code fix (requires approval before deploying):**

```python
AIRTEL_WEBHOOK_TOKEN = os.environ.get('AIRTEL_WEBHOOK_TOKEN', '')

@app.route('/api/pay/webhook/airtel_momo', methods=['POST'])
def pay_webhook_airtel_momo():
    # --- ADDED: token check ---
    if AIRTEL_WEBHOOK_TOKEN:
        provided = request.args.get('token', '')
        if not hmac.compare_digest(provided, AIRTEL_WEBHOOK_TOKEN):
            log.warning('airtel_webhook.invalid_token', ip=request.remote_addr)
            return jsonify({'status': 'unauthorized'}), 401

    body = request.get_json(force=True, silent=True) or {}
    txn = body.get('transaction', {}) or {}
    status = str(txn.get('status') or body.get('status') or '').upper()

    # --- ADDED: re-verify before marking paid ---
    if status in ('TS', 'SUCCESS', 'SUCCESSFUL'):
        airtel_ref = str(txn.get('id') or body.get('transaction_id') or '')[:80]
        if airtel_ref:
            verified = _airtel_verify_payment(airtel_ref)
            if not verified:
                log.warning('airtel_webhook.unverified_success',
                            ref=airtel_ref, claimed=status)
                return jsonify({'status': 'ignored'}), 200

    # rest of handler unchanged ...
```

**New environment variable required:**
```
AIRTEL_WEBHOOK_TOKEN=<random-32-char-hex>
```

**Verification method:** Same as FINDING-001 — confirm fake POST returns 401, legitimate flow marks order paid only after verification.

---

### FINDING-003 — Admin Authentication Is Single-Factor (No MFA)

**Severity:** 🟠 HIGH  
**Status:** Open — not yet remediated  
**Affected component:** `app.py` → `admin_login()` route `/api/mgmt-ab19/login`  
**CWE:** CWE-308 (Use of Single-Factor Authentication)  
**OWASP:** A07:2021 – Identification and Authentication Failures  

**Evidence:**

```python
@app.route('/api/mgmt-ab19/login', methods=['POST'])
@rate_limit(max_req=5, window=300)
def admin_login():
    data = request.get_json(force=True, silent=True) or {}
    if not hmac.compare_digest(str(data.get('password', '')), ADMIN_PASSWORD):
        return jsonify({'error': 'Invalid password'}), 401
    token = make_token({'sub': 'admin', 'role': 'admin'}, hours=24)
    return jsonify({'token': token})
```

Admin access is controlled by a single shared password. There is no second factor (TOTP, SMS OTP, hardware key). The admin JWT is a local HS256 token not tied to any identity provider — it is not associated with Supabase Auth, so there is no audit trail linking admin actions to a verified identity.

Additionally, the admin panel (`ab19ops.html`) is a publicly accessible static asset served by Cloudflare Workers — anyone can reach the login page directly.

**Potential impact:**
- Password theft (phishing, shoulder-surfing, clipboard logging) gives full admin access instantly.
- No second factor means no time window to detect and block a compromised password.
- Shared password cannot be traced: if the password leaks, there is no audit log of who used it.
- 24-hour token lifetime means a stolen token is usable for a full day.

**Recommended remediation:**

1. **Add TOTP (Time-based One-Time Password)** — Use `pyotp` library. Admin login requires password + TOTP code. Secret stored as `ADMIN_TOTP_SECRET` environment variable on Render.

2. **Reduce token lifetime** — Change from 24 hours to 2–4 hours.

3. **Log all admin logins** — Record IP, user-agent, timestamp on every successful and failed login attempt.

**Proposed code fix (requires approval before deploying):**

```python
import pyotp  # pip install pyotp

ADMIN_TOTP_SECRET = SETTINGS.admin_totp_secret  # new env var

@app.route('/api/mgmt-ab19/login', methods=['POST'])
@rate_limit(max_req=5, window=300)
def admin_login():
    data = request.get_json(force=True, silent=True) or {}
    
    if not hmac.compare_digest(str(data.get('password', '')), ADMIN_PASSWORD):
        log.warning('admin_login.bad_password', ip=request.remote_addr)
        return jsonify({'error': 'Invalid credentials'}), 401

    # --- ADDED: TOTP second factor ---
    if ADMIN_TOTP_SECRET:
        totp_code = str(data.get('totp', '') or '').strip()
        totp = pyotp.TOTP(ADMIN_TOTP_SECRET)
        if not totp.verify(totp_code, valid_window=1):
            log.warning('admin_login.bad_totp', ip=request.remote_addr)
            return jsonify({'error': 'Invalid credentials'}), 401

    log.info('admin_login.success', ip=request.remote_addr,
             ua=request.headers.get('User-Agent', '')[:200])
    token = make_token({'sub': 'admin', 'role': 'admin'}, hours=4)  # reduced from 24h
    return jsonify({'token': token})
```

**New environment variable required:**
```
ADMIN_TOTP_SECRET=<base32-secret>   # generate: python -c "import pyotp; print(pyotp.random_base32())"
```
Scan the resulting QR code with Google Authenticator or Authy before rotating the secret in production.

**Setup SQL for audit logging (copyable — requires approval before running):**

```sql
-- Run in Supabase SQL Editor on project lvloaweijidgcuezdnmu
-- Creates admin access audit log table

CREATE TABLE IF NOT EXISTS admin_audit_log (
    id          BIGSERIAL PRIMARY KEY,
    event       TEXT        NOT NULL,          -- 'login_success', 'login_fail_password', etc.
    ip_address  INET,
    user_agent  TEXT,
    metadata    JSONB       DEFAULT '{}',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Restrict access: only service_role can read/write
REVOKE ALL ON admin_audit_log FROM PUBLIC;
REVOKE ALL ON admin_audit_log FROM anon;
REVOKE ALL ON admin_audit_log FROM authenticated;
GRANT ALL ON admin_audit_log TO service_role;
GRANT USAGE, SELECT ON SEQUENCE admin_audit_log_id_seq TO service_role;

COMMENT ON TABLE admin_audit_log IS 'Immutable audit log of admin authentication events';
```

**Verification method:** Attempt login with correct password but wrong/missing TOTP code — confirm 401 returned. Complete login with correct password + valid TOTP — confirm 200 returned and login recorded in audit log.

---

### FINDING-004 — Rate Limiter Effective Limit Is 2× Configured Value (Redis Fallback)

**Severity:** 🟠 HIGH  
**Status:** Open — not yet remediated  
**Affected component:** `services/rate_limit.py`, `render.yaml` (2 Gunicorn workers)  
**CWE:** CWE-770 (Allocation of Resources Without Limits or Throttling)  
**OWASP:** A04:2021 – Insecure Design  

**Evidence:**

`render.yaml` starts the app with 2 Gunicorn workers:
```yaml
startCommand: gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT
```

`services/rate_limit.py` falls back to an in-process Python dict when `REDIS_URL` is not configured:
```python
_local_store: dict[str, list[float]] = {}

def _check_local(key: str, max_req: int, window: int) -> bool:
    now = time.time()
    times = _local_store.get(key, [])
    times = [t for t in times if now - t < window]
    if len(times) >= max_req:
        return False
    times.append(now)
    _local_store[key] = times
    return True
```

Each Gunicorn worker has its own independent in-memory store. With 2 workers, an attacker rotating between requests can achieve up to 2× the configured limit before being rate-limited. For example, the admin login limit of `max_req=5, window=300` becomes effectively 10 attempts per 5 minutes.

**Potential impact:**
- Admin brute-force protection is weaker than configured. An attacker with an 8-character password gets 10 guesses per 5 minutes instead of 5.
- Payment payout rate limit (10/5min) becomes 20/5min — increased abuse surface.
- If REDIS_URL is not set in production Render environment, this is currently active.

**Recommended remediation:**

1. **Confirm Redis is configured** — Check Render environment variables. If `REDIS_URL` is set and working, the per-worker fallback is not in use. This is the highest-priority check.

2. **If Redis is NOT configured** — Add a Redis instance (Render Redis add-on or Upstash free tier) and set `REDIS_URL` in Render environment variables. Redis-backed rate limiting is properly shared across all workers.

3. **Short-term mitigation (if Redis cannot be added immediately)** — Reduce worker count to 1 (`--workers 1`). This eliminates the split-limit problem but reduces throughput.

**To check if Redis is currently configured (read-only — no approval needed):**

Go to Render.com Dashboard → agribridge-1 → Environment → check whether `REDIS_URL` is set.

**Verification method:** With Redis configured, send 6 rapid requests to a rate-limited endpoint from the same IP. Confirm the 6th is rejected. Without Redis, confirm the same test with both workers receives the full 5+5=10 effective limit.

---

### FINDING-005 — Admin JWT Secret Falls Back to Random Value on Boot (Dev Config in Production Risk)

**Severity:** 🟠 HIGH  
**Status:** Needs confirmation — depends on whether `JWT_SECRET` is set in Render env vars  
**Affected component:** `services/config.py`  
**CWE:** CWE-330 (Use of Insufficiently Random Values) / CWE-547 (Use of Hard-coded Security Relevant Constants)  
**OWASP:** A02:2021 – Cryptographic Failures  

**Evidence:**

```python
JWT_SECRET = SETTINGS.jwt_secret or secrets.token_hex(32)
```

If `JWT_SECRET` is not set in environment variables, a new random secret is generated on every boot. This means:

1. **All admin sessions are invalidated on every restart** — users are logged out every deploy/restart.
2. **On Render's free tier, the service goes to sleep** — when it wakes, a new JWT_SECRET is generated, invalidating any sessions from before sleep.
3. **No secret rotation process** — if the secret is compromised, there is no documented rotation procedure.

**Potential impact:**

If `JWT_SECRET` is not set in Render environment variables (possible if it was overlooked during setup), admin JWTs from before each restart will be accepted as valid by a different secret — meaning the app would actually reject all previously issued tokens and force re-login every restart. This is an operational continuity issue, not a direct security compromise — but it confirms whether the secret is persistent.

More critically: if the fallback is triggering in production, the JWT_SECRET changes on each deploy, which could also mask whether the value is durable or not.

**Recommended remediation:**

1. **Verify `JWT_SECRET` is set** in Render environment variables. If not, add it immediately.
2. **Add a startup assertion** that fails fast if JWT_SECRET is missing in production:

```python
if SETTINGS.is_production and not SETTINGS.jwt_secret:
    raise RuntimeError("JWT_SECRET must be set in production — refusing to start")
```

**New environment variable (if not already set):**
```
JWT_SECRET=<random-64-char-hex>   # generate: python -c "import secrets; print(secrets.token_hex(32))"
```

**Verification method:** Confirm `JWT_SECRET` appears in Render environment variables list. Log in to admin panel, restart the service, attempt to use the old admin token — if it's rejected, the secret is rotating (not persisted). If still accepted, the secret is persisted correctly.

---

### FINDING-006 — Frontend Admin Route Check Is Bypassable (UX Gate Only)

**Severity:** 🟡 MEDIUM  
**Status:** Open — by design but should be documented  
**Affected component:** `react-app/src/pages/admin/AdminDashboard.tsx`  
**CWE:** CWE-602 (Client-Side Enforcement of Server-Side Security)  
**OWASP:** A01:2021 – Broken Access Control  

**Evidence:**

```typescript
// AdminDashboard.tsx
if (profile?.role !== 'admin') {
  navigate('/market');
  return null;
}
```

This is a client-side check only. Any user can open browser DevTools, modify `profile.role` in React state or the Supabase auth metadata, and reach the admin dashboard UI.

**Mitigating factor (reduces severity from High to Medium):** The actual admin API (`/api/mgmt-ab19/*`) is protected by a server-side JWT check (`verify_token(required_role='admin')`). The React admin dashboard is a UI shell — it cannot do anything destructive without a valid admin JWT. So bypassing the frontend check only shows the admin UI; it does not grant actual admin capabilities.

**Potential impact:**
- Low — attacker sees admin dashboard HTML/JS but cannot perform any admin actions without a valid admin JWT.
- Could expose internal UI structure, field names, or operational clues to a determined attacker.
- If any future admin-only data is loaded from a Supabase table with RLS policy `is_admin`, a frontend bypass could reveal that data if the RLS policy relies on `auth.jwt() -> role` from user JWT (not admin JWT).

**Recommended remediation:**

1. **Document this design clearly** — The dual-auth system (Supabase user JWT for user API, local admin JWT for `/api/mgmt-ab19/*`) means the frontend role check is intentionally a UX gate. Add a code comment.

2. **Consider server-side session validation** — Add an API endpoint `/api/mgmt-ab19/session-check` that returns 200 only with a valid admin JWT. The React admin UI calls this on mount and redirects to login if it fails. This confirms the admin JWT is active before rendering any admin UI.

3. **Confirm no Supabase data is exposed through user-role RLS to frontend admin** — Verify that all admin-only Supabase queries go through Flask backend (using service role key), never directly from the React frontend with the user's Supabase JWT.

**Verification method:** Open browser DevTools, modify `profile.role` to `'admin'` in localStorage/state. Confirm the admin UI appears but all API calls to `/api/mgmt-ab19/*` return 401. Confirm no Supabase data beyond what the user's RLS allows is returned.

---

### FINDING-007 — Health Endpoint Leaks Configuration Details to Unauthenticated Callers

**Severity:** 🟡 MEDIUM  
**Status:** Open — not yet remediated  
**Affected component:** `app.py` → `/health` endpoint  
**CWE:** CWE-200 (Exposure of Sensitive Information to an Unauthorized Actor)  
**OWASP:** A05:2021 – Security Misconfiguration  

**Evidence:**

The `/health` endpoint (unauthenticated, public) returns:
```json
{
  "status": "ok",
  "at_enabled": true,
  "discord_configured": true,
  "sentry_enabled": true,
  "supabase_configured": true,
  ...
}
```

**Potential impact:**
- Reveals which monitoring and alerting systems are in use (attackers know Discord webhook is configured — if they compromise it, they can intercept ops alerts silently).
- Reveals whether Africa's Talking SMS/USSD is active — useful for social engineering attacks targeting that channel.
- Reveals Sentry is configured — an attacker targeting Sentry could suppress error reporting.
- Reveals whether Supabase is the database backend — reduces the reconnaissance burden for a targeted attack.

**Recommended remediation:**

Strip the config details from the public health response. Return only the minimum needed for Render's health check:

```python
@app.route('/health')
def health():
    return jsonify({'status': 'ok', 'timestamp': int(time.time())}), 200
```

If detailed health status is needed for monitoring, create an authenticated internal health endpoint:

```python
@app.route('/api/mgmt-ab19/health-detail')
def admin_health_detail():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify({
        'status': 'ok',
        'at_enabled': bool(SETTINGS.at_api_key),
        'discord_configured': bool(SETTINGS.discord_webhook_url),
        'sentry_enabled': bool(SETTINGS.sentry_dsn),
        'supabase_configured': bool(SETTINGS.supabase_url),
        'timestamp': int(time.time())
    })
```

**Verification method:** `curl https://agribridge-1-og7a.onrender.com/health` — confirm response contains only `status` and `timestamp`, no configuration flags.

---

### FINDING-008 — React App .env.example References Decommissioned Supabase Project

**Severity:** 🟡 MEDIUM  
**Status:** ✅ Fixed — `react-app/.env.example` updated to `lvloaweijidgcuezdnmu`  
**Affected component:** `react-app/.env.example`  
**CWE:** CWE-547 (Use of Hard-coded Security Relevant Constants)  

**Evidence:**

```bash
# react-app/.env.example
VITE_SUPABASE_URL=https://vyrctsiyaihsysgpozdm.supabase.co   # ← OLD, decommissioned project
VITE_SUPABASE_ANON_KEY=<your-publishable-anon-key>
```

The OLD Supabase project `vyrctsiyaihsysgpozdm` is the MCP test instance. The LIVE production project is `lvloaweijidgcuezdnmu`. If a developer sets up the React app following `.env.example`, they will be connecting to the wrong (test) database.

**Potential impact:**
- Developer confusion — a new developer or CI environment could accidentally build against the wrong Supabase project.
- If the old project still exists and has stale data, it could expose test data or allow authentication with test accounts.

**Recommended remediation:**

Update `.env.example`:

```bash
# react-app/.env.example
VITE_SUPABASE_URL=https://lvloaweijidgcuezdnmu.supabase.co
VITE_SUPABASE_ANON_KEY=<your-publishable-anon-key>
```

This is a documentation fix with no production impact — `.env.example` is a template only, not the live config.

**Verification method:** Confirm `react-app/.env.example` references `lvloaweijidgcuezdnmu` after the fix.

---

### FINDING-009 — Africa's Talking USSD/SMS Callback Token Is Optional

**Severity:** 🔵 LOW  
**Status:** Open — accepted risk if AT_USSD_CALLBACK_TOKEN is not configured  
**Affected component:** `app.py` → Africa's Talking USSD/SMS webhook handlers  
**CWE:** CWE-306 (Missing Authentication for Critical Function)  
**OWASP:** A07:2021 – Identification and Authentication Failures  

**Evidence:**

`.env.example` documents `AT_USSD_CALLBACK_TOKEN` as optional. When not set, the USSD/SMS callback endpoints do not validate the callback origin.

**Potential impact:**
- Low risk. USSD/SMS callbacks typically carry low-value data (session continuations, delivery receipts).
- If an attacker can send fake USSD callbacks, they could potentially inject fake session data for USSD users.
- Africa's Talking does not publish its outbound IP ranges consistently, making IP allowlisting difficult.

**Recommended remediation:**

Set `AT_USSD_CALLBACK_TOKEN` in Render environment variables. Contact Africa's Talking support to confirm how to configure a callback secret for the `*789#` service and any SMS callbacks.

**New environment variable:**
```
AT_USSD_CALLBACK_TOKEN=<random-32-char-hex>
```

**Verification method:** Confirm `AT_USSD_CALLBACK_TOKEN` is set in Render environment variables and the AT callback handler rejects requests without the matching token.

---

### FINDING-010 — Supabase Anon Key Hardcoded in Static HTML

**Severity:** ⚪ INFORMATIONAL  
**Status:** Acknowledged — accepted by design  
**Affected component:** `static/index.html` lines 5407 and 13792  
**CWE:** N/A (anon keys are designed to be public)  

**Evidence:**

```javascript
const SUPA_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...';
const SUPABASE_ANON = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...';
```

The Supabase `anon` (publishable) key is embedded in the JavaScript served to all visitors.

**Assessment:**

This is **not a vulnerability**. Supabase anon keys are designed to be public — they are equivalent to an API key that grants access only to what Row-Level Security (RLS) policies allow for unauthenticated users. The service-role key (which bypasses RLS) is never exposed in client-side code and is correctly stored only in Render environment variables.

**Security depends on RLS policies being correct** — audited in Phase 5. The dual embedding (`SUPA_KEY` and `SUPABASE_ANON`) is redundant and should be consolidated to one constant for maintainability.

**Recommended action:** No security action needed. Document as known/accepted. Consider consolidating to one constant during next refactor.

---

### FINDING-011 — Content Security Policy Not Delivered as HTTP Header for Static Pages

**Severity:** ⚪ INFORMATIONAL  
**Status:** Partially mitigated — CSP delivered via `<meta>` tag in `index.html`; `_headers` file delivers other security headers  
**Affected component:** `static/_headers`, `static/index.html`  
**CWE:** CWE-693 (Protection Mechanism Failure)  
**OWASP:** A05:2021 – Security Misconfiguration  

**Evidence:**

The `static/_headers` file (Cloudflare Workers) confirms:
> "CSP refuses `frame-ancestors` in a meta-delivered policy... a meta tag cannot deliver two of them: browsers ignore `X-Frame-Options` in a meta... So the clickjacking protection the pages appeared to declare has never been in force."

The `_headers` file correctly delivers `X-Frame-Options: SAMEORIGIN` and `X-Content-Type-Options: nosniff` as real HTTP headers. The CSP is delivered only via `<meta http-equiv>` in `index.html`, which cannot enforce `frame-ancestors`.

**Assessment:**

Partially mitigated. `X-Frame-Options` is now correctly delivered as an HTTP header by the `_headers` file, which fixes the most critical clickjacking concern. The meta-delivered CSP protects script/style/connect for `index.html` but not for `admin.html`, `logistics.html`, or `transporter.html`.

**Recommended action:** 

Consider adding a `Content-Security-Policy` header to `_headers` for the admin and logistics paths. Note: the existing `_headers` comment explains why a path-scoped CSP in this Cloudflare deployment is unreliable — a platform-level solution (Cloudflare Transform Rules or a Workers script) may be needed. This is a Phase 6 (API and Website Security) item.

---

## Good Practices Identified

The following security controls were confirmed as correctly implemented:

| Control | Location | Status |
|---------|----------|--------|
| Flutterwave webhook HMAC verification | `app.py` | ✅ Correctly implemented |
| Pesapal webhook re-verification via API | `app.py` | ✅ Correctly implemented |
| CORS restricted to known origins | `services/config.py` | ✅ Correctly implemented |
| Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `HSTS`) | `static/_headers` | ✅ Correctly delivered as HTTP headers |
| Supabase user identity always verified via GoTrue | `app.py` → `verify_supabase_user()` | ✅ Correctly implemented |
| Service-role key never exposed in client-side code | All frontend files | ✅ Confirmed |
| Double-entry ledger with idempotency | `services/ledger.py` | ✅ Correctly implemented |
| Rate limiting on login (5 req/5min) and payouts (10/5min) | `services/rate_limit.py` | ✅ Correctly configured (subject to FINDING-004) |
| Admin route prefix non-guessable (`/api/mgmt-ab19/`) | `app.py` | ✅ Old `/api/admin/*` returns 404 |
| Account role set at signup and enforced server-side | `app.py`, `react-app/src/store/auth.ts` | ✅ Correctly implemented |
| RLS policies on internal tables (system_events, transporters) | Migration `0014` | ✅ Correctly locked down |
| `admin.html` is a placeholder (no real admin UI exposed) | `static/admin.html` | ✅ Intentional security design |
| CI pipeline with lint, type checks, and tests | `.github/workflows/ci.yml` | ✅ No secrets exposed in CI |

---

## Priority Remediation Plan

| Priority | Finding | Action | Effort | Needs Approval? |
|----------|---------|--------|--------|-----------------|
| **P0 — Immediate** | FINDING-001 | Add MTN webhook token + re-verify | 2 hours | ✅ Yes — code deploy |
| **P0 — Immediate** | FINDING-002 | Add Airtel webhook token + re-verify | 2 hours | ✅ Yes — code deploy |
| **P1 — This week** | FINDING-003 | Add TOTP to admin login | 3 hours | ✅ Yes — code deploy + env var |
| **P1 — This week** | FINDING-005 | Confirm JWT_SECRET is set in Render | 15 min | No — config check only |
| **P1 — This week** | FINDING-004 | Confirm Redis is configured; add if missing | 1 hour | ✅ Yes — infra change |
| **P2 — This month** | FINDING-007 | Strip config from `/health` endpoint | 30 min | ✅ Yes — code deploy |
| **P2 — This month** | FINDING-009 | Set AT_USSD_CALLBACK_TOKEN | 30 min | ✅ Yes — env var + AT config |
| **P3 — Next cycle** | FINDING-008 | Update `.env.example` to new Supabase project | 5 min | No — docs only |
| **P3 — Next cycle** | FINDING-006 | Add server-side admin session check endpoint | 1 hour | ✅ Yes — code deploy |
| **Accepted** | FINDING-010 | No action needed | — | No |
| **Accepted** | FINDING-011 | Phase 6 CSP improvement | Phase 6 | ✅ Yes — Cloudflare config |

---

## Audit Methodology

**Approach:** White-box static code analysis  
**Tools used:** Manual code review, grep-based pattern matching, security-focused code reading  
**Files reviewed:**

- `app.py` (~9,000 lines Flask backend)
- `services/config.py`, `services/rate_limit.py`, `services/ledger.py`
- `static/index.html`, `static/admin.html`, `static/ab19ops.html`, `static/_headers`
- `react-app/src/pages/admin/AdminDashboard.tsx`
- `react-app/src/lib/supabase.ts`, `react-app/src/store/auth.ts`
- `react-app/.env.example`, `.env.example`
- `supabase/migrations/` (all 36 migrations)
- `render.yaml`, `wrangler.jsonc`
- `.github/workflows/ci.yml`

**Standards referenced:**
- OWASP Top 10 2021
- OWASP Application Security Verification Standard (ASVS) 4.0
- CWE/SANS Top 25
- Uganda Data Protection and Privacy Act, 2019
- PCI DSS v4.0 (payment webhook verification requirements)

---

## Sign-off

This report documents findings from automated and manual code review. No production changes have been made. All proposed fixes require explicit approval per Phase 18 of the AgriBridge Enterprise Security Framework.

| Role | Name | Signature | Date |
|------|------|-----------|------|
| Security Reviewer | Claude AI Security Analysis | (AI-generated) | 2 December 2026 |
| Director/CEO | Mugumya Zeal | _______________ | _______________ |

---

*AGRIBRIDGE SECURITY AUDIT REPORT · AGRI-SEC-AUDIT-001 · Version 1.0 · December 2026 · CONFIDENTIAL*
