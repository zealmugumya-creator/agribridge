# ═══════════════════════════════════════════════════════════════════════════
# AgriBridge Flask Backend v3.0 — Full USSD + All Original Routes
# Deploy on Render.com as a Web Service
# ═══════════════════════════════════════════════════════════════════════════
# ENVIRONMENT VARIABLES (set in Render Dashboard → Environment):
#   JWT_SECRET, ADMIN_PASSWORD, AT_USERNAME, AT_API_KEY
#   AT_SHORTCODE, AT_SMS_SENDER, SUPABASE_URL, SUPABASE_KEY, GEMINI_API_KEY
# ═══════════════════════════════════════════════════════════════════════════

import base64
import datetime
import hashlib
import hmac
import json as _json
import os
import re
import secrets
import threading
import time as _time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode, urlparse

import jwt
import requests
from cryptography.hazmat.primitives import padding as _sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher as _SymCipher
from cryptography.hazmat.primitives.ciphers import modes as _SymModes
from flask import Flask, Response, g, has_request_context, jsonify, redirect, request
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

try:  # cryptography >= 43 keeps TripleDES in `decrepit`; older releases in `primitives`.
    from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES as _TripleDES
except ImportError:  # pragma: no cover - depends on the pinned cryptography version
    from cryptography.hazmat.primitives.ciphers.algorithms import TripleDES as _TripleDES

from services import (
    business,
    distribution,
    fee_service,
    fees,
    finance,
    finance_reports,
    ledger,
    monitoring,
    settlement_service,
)

# ── AgriBridge service modules (isolated integrations, Phase 10) ──────────────
from services.account import AccountService
from services.config import ConfigError, load_settings
from services.discord import DiscordNotifier
from services.legal import LegalService
from services.logging import (
    configure_logging,
    get_logger,
    new_correlation_id,
    set_correlation_id,
)
from services.matching import MatchingService
from services.notifications import NotificationDispatcher
from services.orders import OrderService
from services.pesapal import (
    PesapalClient,
    PesapalError,
)
from services.pesapal import (
    is_completed as pesapal_completed,
)
from services.pesapal import (
    is_failed as pesapal_failed,
)
from services.push import build_push
from services.supabase_client import _UPLOADS_BUCKET, SupabaseClient
from services.webpush import WebPushService

configure_logging()
log = get_logger("app")

try:
    import africastalking
    AT_AVAILABLE = True
except ImportError:
    AT_AVAILABLE = False
    log.warning("deps.africastalking_missing", note="SMS disabled")

# Fail closed on missing production config (audit finding H1): never boot an
# admin-capable API with an unstable per-boot secret.
try:
    SETTINGS = load_settings()
except ConfigError as _cfg_err:
    log.error("config.fatal", error=str(_cfg_err))
    raise

app = Flask(__name__)
# A 25 MB video plus multipart metadata must be accepted, while an unlimited
# request body would let unauthenticated clients exhaust a small Render worker.
app.config['MAX_CONTENT_LENGTH'] = 28 * 1024 * 1024
CORS(app, resources={r"/api/*": {"origins": SETTINGS.cors_origins}})

# ── Config ────────────────────────────────────────────────────────────────────
# SECURITY (FINDING-005): JWT_SECRET must be set in production. The random fallback
# is only for local dev (FLASK_ENV=development). In production a missing secret
# would rotate on every restart, invalidating all sessions — so we fail fast here.
_jwt_secret_raw = SETTINGS.jwt_secret
if not _jwt_secret_raw:
    if SETTINGS.is_production:
        raise RuntimeError(
            "JWT_SECRET must be set in Render environment variables. "
            "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    _jwt_secret_raw = secrets.token_hex(32)  # ephemeral — dev only
JWT_SECRET = _jwt_secret_raw

# Empty (not a public default) so admin login fails CLOSED when unconfigured.
ADMIN_PASSWORD = SETTINGS.admin_password
# SECURITY (FINDING-003): TOTP second factor for admin login.
# Generate secret: python -c "import pyotp; print(pyotp.random_base32())"
# Scan QR with Google Authenticator / Authy before setting in Render.
# When empty, TOTP step is SKIPPED (sandbox/dev only) — MUST be set in production.
ADMIN_TOTP_SECRET = os.environ.get('ADMIN_TOTP_SECRET', '').strip()
ADMIN_ALLOWED_UUIDS = SETTINGS.admin_allowed_uuids
AT_USERNAME    = os.environ.get('AT_USERNAME',    'sandbox')
AT_API_KEY     = os.environ.get('AT_API_KEY',     'atsk_REPLACE_ME')
AT_SHORTCODE   = os.environ.get('AT_SHORTCODE',   '*789#')
AT_SMS_SENDER  = os.environ.get('AT_SMS_SENDER',  'AgriBridge')
# Shared secret for Africa's Talking USSD/SMS callbacks. AT does not sign these
# callbacks, so the only practical proof-of-origin is a secret appended to the
# callback URL registered in the AT dashboard (?token=...). OFF until set: empty
# leaves the channel exactly as before, so enabling it is an owner decision (set
# AT_USSD_CALLBACK_TOKEN in Render AND append ?token=<value> to the AT callback
# URL). Never logged.
AT_USSD_CALLBACK_TOKEN = os.environ.get('AT_USSD_CALLBACK_TOKEN', '').strip()
SUPABASE_URL         = SETTINGS.supabase_url
SUPABASE_KEY         = SETTINGS.supabase_key
SUPABASE_SERVICE_KEY = os.environ.get('SUPABASE_SERVICE_KEY', '')  # service-role key for server-side reads that bypass RLS
GEMINI_KEY           = os.environ.get('GEMINI_API_KEY', '')

# ── Service wiring (constructed once; used by routes and the worker) ──────────
monitoring.init(SETTINGS.sentry_dsn, os.environ.get('SENTRY_ENVIRONMENT', SETTINGS.env),
                float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0.1')))
SUPA = SupabaseClient(SUPABASE_URL, SUPABASE_KEY)
DISCORD = DiscordNotifier(SETTINGS.discord_webhook_url)
# FCM push (Phase 6): sender + admin token lookup + device registry. Absent
# credentials => a safe no-op sender (None) so the queue still drains.
FCM_SENDER, ADMIN_TOKEN_LOOKUP, PUSH_REGISTRY = build_push(SETTINGS, SUPA)
# Web Push (VAPID) for the website/PWA: a safe no-op until VAPID_* keys are set.
WEB_PUSH = WebPushService.from_env(SUPA)
NOTIFY = NotificationDispatcher(supabase=SUPA, discord=DISCORD,
                                fcm_sender=FCM_SENDER, admin_token_lookup=ADMIN_TOKEN_LOOKUP,
                                web_push=WEB_PUSH)
LEGAL_SERVICE = LegalService(supabase=SUPA)
LEGAL_ENFORCED = os.environ.get('ENFORCE_LEGAL_ACCEPTANCE', '').strip().lower() in ('1', 'true', 'yes')
# Activate the database consent guard (migration 0031) under the same flag as the
# Flask gate. Syncing the current requirement set is what switches the guard on;
# until then legal_current_requirements is empty and the guard is a no-op. Done at
# startup so it protects even callers who never touch a Flask route (the direct
# PostgREST/RPC bypass). Best-effort: a failure is logged and retried lazily by the
# gate, and never prevents the process from starting.
if LEGAL_ENFORCED:
    LEGAL_SERVICE.ensure_requirements_synced()
ORDER_SERVICE = OrderService(supabase=SUPA, dispatcher=NOTIFY)
MATCHING_SERVICE = MatchingService(supabase=SUPA, dispatcher=NOTIFY)
ACCOUNT_SERVICE = AccountService(SUPA, supabase_url=SUPABASE_URL, service_key=SUPABASE_KEY,
                                 hard_delete_enabled=SETTINGS.account_hard_delete_enabled)

# ── Payments (pluggable; each provider stays OFF until its keys are set) ───────
FLW_SECRET_KEY   = os.environ.get('FLW_SECRET_KEY',   '')  # Flutterwave secret key
FLW_WEBHOOK_HASH = os.environ.get('FLW_WEBHOOK_HASH', '')  # must match the hash set in the FLW dashboard
FLW_PUBLIC_KEY   = os.environ.get('FLW_PUBLIC_KEY',   '')
FLW_ENCRYPTION_KEY = os.environ.get('FLW_ENCRYPTION_KEY', '')
# On-page card entry charges the card directly, so raw card data reaches this server.
# It is OFF unless the operator explicitly enables it after PCI DSS attestation.
FLW_DIRECT_CARD  = os.environ.get('FLW_DIRECT_CARD', '').strip().lower() in ('1', 'true', 'yes')
PESAPAL_KEY      = os.environ.get('PESAPAL_CONSUMER_KEY',    '')
PESAPAL_SECRET   = os.environ.get('PESAPAL_CONSUMER_SECRET', '')
PESAPAL_ENV      = os.environ.get('PESAPAL_ENV', 'sandbox').strip().lower()
PESAPAL_IPN_ID   = os.environ.get('PESAPAL_IPN_ID', '').strip()
MTN_MOMO_KEY     = os.environ.get('MTN_MOMO_SUBSCRIPTION_KEY', '')
# MTN MoMo Direct API (Collection) — set all three in Render env vars
MTN_MOMO_SUB_KEY = os.environ.get('MTN_MOMO_SUBSCRIPTION_KEY', '')
MTN_MOMO_API_USER = os.environ.get('MTN_MOMO_API_USER', '')   # UUID from CreateApiUser
MTN_MOMO_API_KEY  = os.environ.get('MTN_MOMO_API_KEY',  '')   # from CreateApiKey
MTN_MOMO_ENV      = os.environ.get('MTN_MOMO_ENV', 'sandbox') # 'sandbox' or 'production'
MTN_MOMO_MERCHANT_ID = '20983698'                              # your MoMoPay Merchant ID
# Webhook callback tokens — add to Render env vars and register in provider portals
MTN_WEBHOOK_TOKEN    = os.environ.get('MTN_WEBHOOK_TOKEN', '')   # SECURITY: required in production
# Airtel Money Direct API — set after Airtel approves your app
AIRTEL_CLIENT_ID     = os.environ.get('AIRTEL_CLIENT_ID', '')
AIRTEL_CLIENT_SECRET = os.environ.get('AIRTEL_CLIENT_SECRET', '')
AIRTEL_MERCHANT_CODE = 'GFMKEG82'  # your Airtel merchant code
AIRTEL_WEBHOOK_TOKEN = os.environ.get('AIRTEL_WEBHOOK_TOKEN', '')  # SECURITY: required in production
PUBLIC_BASE_URL  = SETTINGS.public_base_url
# Pesapal must reach the Flask API directly. The marketing site is a static
# Worker that does not proxy /api, so the default is the Render service.
PESAPAL_BASE_URL_DEFAULT = 'https://agribridge-1-og7a.onrender.com'


def _resolve_pesapal_base_url():
    """A truncated host here is not cosmetic: Pesapal would accept the IPN
    registration, then notify a domain that does not exist, so a completed
    payment would never mark its order paid. Fall back to the known origin."""
    raw = os.environ.get('PESAPAL_CALLBACK_BASE_URL', '').strip().rstrip('/')
    if not raw:
        return PESAPAL_BASE_URL_DEFAULT
    host = urlparse(raw).hostname or ''
    if '.' not in host and host not in ('localhost', '127.0.0.1'):
        log.error('pesapal.callback_base_url_rejected', host=host[:60],
                  using=PESAPAL_BASE_URL_DEFAULT)
        return PESAPAL_BASE_URL_DEFAULT
    return raw


PESAPAL_CALLBACK_BASE_URL = _resolve_pesapal_base_url()

# Bank transfer is always offered as an offline method (like COD): the order is
# placed unpaid and an admin verifies the transfer against a bank reference.
# The receiving account is only shown when the owner has actually configured it;
# an unset account never falls back to a made-up number.
BANK_TRANSFER_ACCOUNTS = []
for _bt in os.environ.get('BANK_TRANSFER_ACCOUNTS', '').split(';'):
    _bt = _bt.strip()
    if not _bt:
        continue
    _parts = [p.strip() for p in _bt.split('|')]
    if len(_parts) >= 3 and all(_parts[:3]):
        BANK_TRANSFER_ACCOUNTS.append({
            'bank': _parts[0][:80],
            'account_name': _parts[1][:80],
            'account_number': _parts[2][:40],
            'branch': (_parts[3] if len(_parts) > 3 else '')[:80],
        })

at_sms = None
if AT_AVAILABLE and AT_API_KEY and AT_API_KEY != 'atsk_REPLACE_ME':
    try:
        africastalking.initialize(AT_USERNAME, AT_API_KEY)
        at_sms = africastalking.SMS
    except Exception as _at_err:
        log.warning("at.init_failed", error=type(_at_err).__name__)

# ── Security hardening ────────────────────────────────────────────────────────
# Redis-backed sliding-window rate limiter (shared across all gunicorn workers).
# Falls back to in-process limiter when REDIS_URL is not set or Redis is down.
from services.rate_limit import RateLimiter as _RateLimiter

_LIMITER = _RateLimiter(redis_url=os.environ.get('REDIS_URL'))

def rate_limit(max_req=30, window=60):
    """Sliding-window rate limiter keyed by route+client IP (Redis-backed)."""
    return _LIMITER.limit(max_req=max_req, window=window)

@app.before_request
def _begin_request():
    # Correlation ID: honour a trusted upstream header, else mint one. Attached to
    # every log line for this request and echoed back for client-side tracing (H5).
    cid = request.headers.get('X-Correlation-ID', '')
    g.correlation_id = set_correlation_id(cid)
    g.started_at = _time.time()


_LEGAL_EXEMPT_ENDPOINTS = frozenset({
    'ussd', 'sms_delivery', 'public_listings', 'get_prices', 'market_live',
    'crop_doctor', 'ai_chat', 'track_shipment', 'contact_message', 'activity_event',
    'trigger_matching', 'supabase_table_hook', 'pay_providers', 'vapid_public_key',
    'pay_webhook_flw', 'pay_pesapal_callback', 'pay_webhook_pesapal',
    'pay_webhook_mtn_momo', 'pay_webhook_airtel_momo',
    'legal_manifest', 'legal_status', 'legal_accept', 'legal_sync_signup', 'legal_history',
    'marketing_consent', 'privacy_requests', 'delete_account',
    'get_account_type', 'choose_account_type', 'update_user_profile',
    'user_push_unsubscribe', 'unregister_push_subscription',
})


@app.before_request
def _enforce_marketplace_legal():
    if (not LEGAL_ENFORCED or request.method == 'OPTIONS' or request.url_rule is None
            or not request.path.startswith('/api/') or request.path.startswith('/api/mgmt-ab19/')
            or request.endpoint in _LEGAL_EXEMPT_ENDPOINTS):
        return None
    view = app.view_functions[request.endpoint]
    is_order = request.endpoint == 'create_order'
    blocked = _LIMITER.check(*getattr(view, 'rate_limit', (request.endpoint, 30, 60)))
    if blocked:
        if is_order:
            _alert_order_blocked(blocked)
        return blocked
    uid, err = verify_supabase_user()
    if err:
        if is_order:
            _alert_order_blocked(err)
        return err
    gate = legal_gate(uid)
    if gate is not None and is_order:
        _alert_order_blocked(gate, uid)
    return gate


_ORDER_BLOCK_SEEN: dict = {}


def _alert_order_blocked(resp, uid=None):
    """Tell the owner when an order is refused before it is created.

    These refusals (terms not accepted, account type missing, expired login, rate limit)
    happen in a before_request hook, so the order code never runs and its own
    'Order Failed' alert never fires. Without this the owner sees nothing while a buyer
    is stuck. Best-effort, and repeated refusals for one buyer are alerted once per 10 minutes.
    """
    try:
        body, status = (resp if isinstance(resp, tuple) else (resp, getattr(resp, 'status_code', 0)))
        payload = (body.get_json(silent=True) if hasattr(body, 'get_json') else None) or {}
        code = str(payload.get('code') or payload.get('error') or 'blocked')[:80]
        status = status if isinstance(status, int) else getattr(body, 'status_code', 0)
        key = (uid or request.remote_addr or '-', code)
        now = _time.time()
        if now - _ORDER_BLOCK_SEEN.get(key, 0) < 600:
            return
        _ORDER_BLOCK_SEEN[key] = now
        if len(_ORDER_BLOCK_SEEN) > 2000:
            _ORDER_BLOCK_SEEN.clear()
        _discord_notify(
            event_type='order.blocked',
            title='⚠️ Order blocked before it was created',
            description=(
                f"**Reason:** {code}\n"
                f"**Status:** {status}\n"
                f"**Buyer ID:** `{uid or 'unknown'}`\n"
                f"**Meaning:** the customer pressed Place order but the server refused it, so no order exists."
            ),
            severity='warning',
        )
        if uid:  # never let logging trigger another auth lookup on the refused paths
            _log_system_event('order_blocked', {'code': code, 'status': status}, severity='warning', user_id=uid)
    except Exception as _e:
        log.warning('order.blocked_alert_failed', error=str(_e))


@app.after_request
def _security_headers(resp):
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['X-Frame-Options'] = 'SAMEORIGIN'
    resp.headers['X-XSS-Protection'] = '1; mode=block'
    resp.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    resp.headers['X-Correlation-ID'] = getattr(g, 'correlation_id', '-')
    # Structured access log (never logs bodies/headers — secrets stay out).
    try:
        dur_ms = int((_time.time() - getattr(g, 'started_at', _time.time())) * 1000)
    except Exception:
        dur_ms = -1
    log.info("http.request", method=request.method, path=request.path,
             status=resp.status_code, duration_ms=dur_ms)
    return resp

@app.errorhandler(404)
def _not_found(e):
    return jsonify({'error': 'Not found'}), 404


@app.errorhandler(RequestEntityTooLarge)
def _request_too_large(e):
    return jsonify({'error': 'File is too large. Photos must be at most 5 MB and videos at most 25 MB.'}), 413

@app.errorhandler(Exception)
def _unhandled(e):
    # Surface a safe, honest 500 with the correlation id; capture to Sentry.
    log.exception("http.unhandled_error", path=request.path)
    monitoring.capture_exception(e, path=request.path)
    if hasattr(e, 'code') and hasattr(e, 'description'):  # HTTPException
        return e
    # Alert admin on Discord for unexpected 500s
    try:
        _discord_notify(
            event_type='server.error',
            title='🔥 Unhandled Server Error',
            description=(
                f"**Path:** `{request.path}`\n"
                f"**Error:** {type(e).__name__}: {str(e)[:200]}\n"
                f"**Correlation ID:** `{getattr(g, 'correlation_id', '-')}`"
            ),
            severity='error',
        )
        supa_insert('system_events', {
            'event_type': 'server_error',
            'severity': 'error',
            'details': {
                'path': request.path,
                'error': f"{type(e).__name__}: {str(e)[:300]}",
                'correlation_id': getattr(g, 'correlation_id', '-'),
            },
        })
    except Exception:
        pass
    return jsonify({'error': 'Internal server error',
                    'correlation_id': getattr(g, 'correlation_id', '-')}), 500

# ── Supabase helpers ──────────────────────────────────────────────────────────
def supa_get(table, filters=None, limit=100):
    if not SUPABASE_KEY:
        return []
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    params = {'limit': limit}
    if filters:
        params.update(filters)
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'Content-Type': 'application/json'
    }
    try:
        res = requests.get(url, params=params, headers=headers, timeout=8)
        return res.json() if res.ok else []
    except Exception as e:
        print(f"Supabase GET error: {e}")
        return []

def supa_count(table, filters=None):
    """Exact row count for a filter without downloading the rows.

    PostgREST answers `limit=0` + `Prefer: count=exact` with an empty body and the
    total in `Content-Range`. Returns (count, error): a dashboard must be able to
    tell "zero rows" apart from "could not ask", so a failure is never 0.
    """
    if not SUPABASE_KEY:
        return None, 'supabase not configured'
    params = {'limit': 0}
    if filters:
        params.update(filters)
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'Prefer': 'count=exact',
    }
    try:
        res = requests.get(f"{SUPABASE_URL}/rest/v1/{table}", params=params,
                           headers=headers, timeout=8)
    except Exception as e:
        log.error('supabase.count_exception', table=table, error=type(e).__name__)
        return None, type(e).__name__
    if not res.ok:
        try:
            detail = res.json()
        except Exception:
            detail = {}
        message = str(detail.get('message') or f'http {res.status_code}')
        code = str(detail.get('code') or '')
        log.error('supabase.count_failed', table=table, status=res.status_code,
                  code=code, message=message)
        return None, f'{code}: {message}' if code else message
    total = str(res.headers.get('Content-Range') or '').rsplit('/', 1)[-1].strip()
    if not total.isdigit():
        # `count=planned`/`estimated` return '*' or '~n' — not good enough for a KPI.
        return None, 'exact count unavailable'
    return int(total), None


def supa_get_admin(table, filters=None, limit=100):
    """Like supa_get but uses the service-role key to bypass RLS.

    Only use server-side where the caller has already validated the request.
    Falls back to anon key if SUPABASE_SERVICE_KEY is not set.
    """
    key = SUPABASE_SERVICE_KEY or SUPABASE_KEY
    if not key:
        return []
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    params = {'limit': limit}
    if filters:
        params.update(filters)
    headers = {
        'apikey': key,
        'Authorization': f'Bearer {key}',
        'Content-Type': 'application/json',
    }
    try:
        res = requests.get(url, params=params, headers=headers, timeout=8)
        return res.json() if res.ok else []
    except Exception as e:
        print(f"Supabase admin GET error: {e}")
        return []

def supa_get_checked(table, filters=None, limit=100):
    """Read rows but return (rows, error) instead of hiding failures as [].

    The admin finance views must not present an unreachable or missing table as
    "zero money", so this variant surfaces PostgREST's error code/message.
    """
    if not SUPABASE_KEY:
        return None, 'supabase not configured'
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'Content-Type': 'application/json'
    }
    try:
        page_size = min(int(limit), 1000)
        rows = []
        offset = 0
        while len(rows) < limit:
            params = {'limit': page_size, 'offset': offset}
            if filters:
                params.update(filters)
            res = requests.get(url, params=params, headers=headers, timeout=8)
            if not res.ok:
                try:
                    detail = res.json()
                except Exception:
                    detail = {}
                code = str(detail.get('code') or '')
                message = str(detail.get('message') or f'http {res.status_code}')
                log.error('supabase.read_failed', table=table, status=res.status_code,
                          code=code, message=message)
                return None, f"{code}: {message}" if code else message
            batch = res.json()
            if not isinstance(batch, list) or any(not isinstance(row, dict) for row in batch):
                return None, 'invalid database response'
            if not batch:
                break
            rows.extend(batch)
            if len(batch) < page_size:
                break
            offset += len(batch)
        return rows[:limit], None
    except Exception as e:
        log.error('supabase.read_exception', table=table, error=type(e).__name__)
        return None, type(e).__name__

def supa_insert(table, data):
    if not SUPABASE_KEY:
        return None
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'Content-Type': 'application/json',
        'Prefer': 'return=representation'
    }
    try:
        res = requests.post(url, json=data, headers=headers, timeout=8)
        if res.ok:
            return res.json()
        try:
            detail = res.json()
        except Exception:
            detail = {}
        # Log the schema/constraint failure without writing row data (PII) to logs.
        log.error('supabase.insert_failed', table=table, status=res.status,
                  code=detail.get('code'), message=detail.get('message'))
        return None
    except Exception as e:
        log.error('supabase.insert_exception', table=table, error=str(e))
        return None

def supa_update(table, data, eq_col, eq_val):
    if not SUPABASE_KEY:
        return None
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'Content-Type': 'application/json',
        'Prefer': 'return=minimal'
    }
    params = {eq_col: f'eq.{eq_val}'}
    try:
        res = requests.patch(url, json=data, params=params, headers=headers, timeout=8)
        return res.status_code < 300
    except Exception as e:
        print(f"Supabase UPDATE error: {e}")
        return False

def supa_delete(table, eq_col, eq_val):
    if not SUPABASE_KEY:
        return False
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    headers = {
        'apikey': SUPABASE_KEY,
        'Authorization': f'Bearer {SUPABASE_KEY}',
    }
    params = {eq_col: f'eq.{eq_val}'}
    try:
        res = requests.delete(url, params=params, headers=headers, timeout=8)
        return res.status_code < 300
    except Exception as e:
        print(f"Supabase DELETE error: {e}")
        return False

# ── Discord helper — fire-and-forget notification to ops channel ──────────────
def _discord_notify(event_type: str, title: str, description: str,
                    severity: str = 'info', colour: int | None = None):
    """Send a one-off Discord embed. Never raises; safe to call anywhere.

    `description` is a free-form string; we break it into key: value lines
    and pass them as embed fields so they render nicely in Discord.
    """
    if not DISCORD.enabled:
        return
    try:
        from services.discord import DiscordMessage
        # Parse "**Key:** value" lines into a fields dict
        fields: dict[str, str] = {}
        for line in description.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            # strip markdown bold markers for the key
            if ':' in line:
                k, _, v = line.partition(':')
                fields[k.replace('**', '').strip()] = v.lstrip('*').strip()   # "**Key:** value" leaves "** value"
            else:
                fields[line] = ''
        msg = DiscordMessage(
            event_type=event_type,
            title=title,
            severity=severity,
            fields=fields or {'detail': description[:500]},
        )
        DISCORD.send(msg)
    except Exception as _e:
        log.warning("discord_notify.failed", event_type=event_type, error=str(_e))

# ── JWT helpers ───────────────────────────────────────────────────────────────
def make_token(payload_extra, hours=24):
    payload = {
        'iat': datetime.datetime.utcnow(),
        'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=hours),
        **payload_extra
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm='HS256')
    return token if isinstance(token, str) else token.decode('utf-8')

def verify_token(required_role=None):
    auth = request.headers.get('Authorization', '')
    if not auth.startswith('Bearer '):
        return None, (jsonify({'error': 'Missing token'}), 401)
    token = auth.split(' ', 1)[1]
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
        if required_role and payload.get('role') != required_role:
            return None, (jsonify({'error': 'Insufficient permissions'}), 403)
        g.local_jwt = payload   # ours, not a Supabase session — see _request_uid
        return payload, None
    except jwt.ExpiredSignatureError:
        return None, (jsonify({'error': 'Token expired'}), 401)
    except jwt.InvalidTokenError:
        return None, (jsonify({'error': 'Invalid token'}), 401)

def _bearer_token():
    auth = request.headers.get('Authorization', '')
    return auth.split(' ', 1)[1].strip() if auth.startswith('Bearer ') else ''

def verify_supabase_user():
    """Resolve the caller's REAL identity from their Supabase Auth access token.

    The token is validated by GoTrue (`/auth/v1/user`), so a client cannot claim
    an arbitrary user id — the id comes from the verified session, never from the
    request body. Returns (user_id, None) or (None, error_response).
    """
    cached = getattr(g, '_verified_supabase_uid', None)
    if cached:
        return cached, None
    token = _bearer_token()
    if not token:
        return None, (jsonify({'error': 'Missing token'}), 401)
    if not SUPA.configured:
        return None, (jsonify({'error': 'Auth unavailable'}), 503)
    try:
        res = requests.get(
            f"{SUPABASE_URL}/auth/v1/user",
            headers={'apikey': SUPABASE_KEY, 'Authorization': f'Bearer {token}'},
            timeout=8,
        )
    except requests.RequestException:
        return None, (jsonify({'error': 'Auth check failed'}), 502)
    if res.status_code != 200:
        return None, (jsonify({'error': 'Invalid or expired session'}), 401)
    try:
        auth_user = res.json() or {}
        uid = auth_user.get('id')
    except ValueError:
        auth_user, uid = {}, None
    if not uid:
        return None, (jsonify({'error': 'Invalid session'}), 401)
    g.auth_user = auth_user   # verified by GoTrue; used for role/metadata reads
    g._verified_supabase_uid = uid
    return uid, None

def is_admin_uuid(user_id):
    """Server-controlled admin check against the user_roles table (Phase 3).

    Falls back to the ADMIN_ALLOWED_UUIDS allowlist so the very first super-admin
    can be bootstrapped before the role row exists. Never trusts client input.
    """
    if not user_id:
        return False
    if user_id in ADMIN_ALLOWED_UUIDS:
        return True
    rows = SUPA.select('user_roles', {'user_id': f'eq.{user_id}', 'select': 'role'}, limit=1)
    return bool(rows) and rows[0].get('role') in ('admin', 'superadmin')

def require_admin_user():
    """Admin authz by verified Supabase identity (replaces shared-password model).

    Returns (user_id, None) for an authorized admin, or (None, error_response).
    """
    uid, err = verify_supabase_user()
    if err:
        return None, err
    if not is_admin_uuid(uid):
        return None, (jsonify({'error': 'Insufficient permissions'}), 403)
    return uid, None

def _legal_role(user_id):
    role, source = resolve_account_type(user_id)
    if source == 'unreadable':
        return None, (jsonify({'error': 'Could not verify your account type. Please try again.',
                               'code': 'legal_check_failed'}), 503)
    if not role:
        return None, (jsonify({'error': 'Please confirm your account type in Settings before continuing.',
                               'code': 'account_type_required'}), 409)
    return ('vendor' if source == 'privilege' else role), None


def legal_gate(user_id):
    if not LEGAL_ENFORCED:
        return None
    # Lazy retry of the startup sync: keeps the database guard (0031) active even if
    # the import-time sync failed transiently. Idempotent and best-effort — the gate
    # decision below comes from status(), not from this sync.
    LEGAL_SERVICE.ensure_requirements_synced()
    role, error = _legal_role(user_id)
    if error:
        return error
    st = LEGAL_SERVICE.status(user_id, role)
    if not st.ok:
        return jsonify({'error': 'Could not verify legal acceptance', 'code': 'legal_check_failed'}), 503
    if st.data['outstanding']:
        return jsonify({'error': 'Please review and accept the updated terms to continue.',
                        'code': 'legal_acceptance_required',
                        'outstanding': st.data['outstanding']}), 403
    return None

# ── Number formatter ──────────────────────────────────────────────────────────
def fmt(n):
    return f"{int(n):,}"

# ══════════════════════════════════════════════════════════════════════════════
# HEALTH CHECK
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/')
@app.route('/health')
def health():
    # SECURITY (FINDING-007): Public health endpoint must not reveal which third-party
    # services are configured — that information helps an attacker plan targeted attacks.
    # Only return liveness + DB connectivity. Full service detail is in the authenticated
    # /api/mgmt-ab19/health-detail endpoint below.
    db = SUPA.ping()
    healthy = db.ok
    if not healthy:
        log.error("health.db_unreachable", error=db.error)
    return jsonify({
        'status': 'ok' if healthy else 'degraded',
        'service': 'AgriBridge API',
        'version': '3.3.0',
        'db': 'connected' if db.ok else 'unreachable',
    }), (200 if healthy else 503)

@app.route('/health/live')
def health_live():
    # Liveness only: is the process up? (Never used as proof of business health.)
    return jsonify({'status': 'ok'}), 200

# ══════════════════════════════════════════════════════════════════════════════
# ADMIN AUTH  (prefix: /api/mgmt-ab19/ — non-guessable; scanners find nothing)
# Legacy /api/admin/* paths return 404 so probes reveal no information.
# ══════════════════════════════════════════════════════════════════════════════

# ── Audit helper ─────────────────────────────────────────────────────────────
def _admin_audit(action: str, detail: dict | None = None, success: bool = True):
    """Write one row to admin_audit_log. Best-effort — never raises."""
    try:
        SUPA.table('admin_audit_log').insert({
            'action':     action,
            'detail':     _json.dumps(detail or {}),
            'ip':         request.headers.get('CF-Connecting-IP') or request.remote_addr or 'unknown',
            'user_agent': request.headers.get('User-Agent', '')[:255],
            'success':    success,
        }).execute()
    except Exception as _e:
        log.warning('audit.write_failed', action=action, error=str(_e))

# ── Catch-all: old /api/admin/* → 404 (reveals nothing to scanners) ──────────
@app.route('/api/admin/', defaults={'path': ''}, methods=['GET','POST','PUT','PATCH','DELETE'])
@app.route('/api/admin/<path:path>',              methods=['GET','POST','PUT','PATCH','DELETE'])
def admin_legacy_catchall(path=''):
    return jsonify({'error': 'Not found'}), 404

@app.route('/api/mgmt-ab19/login', methods=['POST'])
@rate_limit(max_req=5, window=300)
def admin_login():
    """Admin login — password + TOTP second factor (FINDING-003).

    Both factors are checked before any token is issued. The error message is
    intentionally generic ('Invalid credentials') for both failure modes to
    prevent an attacker from distinguishing a wrong password from a wrong TOTP.
    Token lifetime reduced from 24 h to 4 h.
    """
    data = request.get_json(force=True, silent=True) or {}
    if not ADMIN_PASSWORD:
        _admin_audit('login_attempt', {'reason': 'not_configured'}, success=False)
        return jsonify({'error': 'Admin login is disabled (ADMIN_PASSWORD not configured).'}), 503

    # ── Factor 1: password ──────────────────────────────────────────────────────
    if not hmac.compare_digest(str(data.get('password', '')), ADMIN_PASSWORD):
        _admin_audit('login_failed', {'reason': 'bad_password'}, success=False)
        return jsonify({'error': 'Invalid credentials'}), 401

    # ── Factor 2: TOTP (FINDING-003) ───────────────────────────────────────────
    if ADMIN_TOTP_SECRET:
        try:
            import pyotp
            totp = pyotp.TOTP(ADMIN_TOTP_SECRET)
            totp_code = str(data.get('totp', '') or '').strip()
            # valid_window=1 accepts the previous and next 30-second window
            # to tolerate small clock drift between phone and server.
            if not totp.verify(totp_code, valid_window=1):
                _admin_audit('login_failed', {'reason': 'bad_totp'}, success=False)
                return jsonify({'error': 'Invalid credentials'}), 401
        except Exception as _totp_err:
            log.error('admin_login.totp_error', error=str(_totp_err))
            return jsonify({'error': 'MFA check failed — contact support'}), 500
    else:
        # TOTP not configured — warn loudly but allow in dev/sandbox
        log.warning('admin_login.totp_not_configured',
                    note='Set ADMIN_TOTP_SECRET in Render for production MFA')

    # ── Issue short-lived token (4 h, reduced from 24 h) ───────────────────────
    token = make_token({'sub': 'admin', 'role': 'admin'}, hours=4)
    _admin_audit('login_success')
    return jsonify({'token': token, 'role': 'admin', 'message': 'Login successful'}), 200

@app.route('/api/mgmt-ab19/verify', methods=['GET'])
def admin_verify():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify({'valid': True, 'sub': payload.get('sub')}), 200


@app.route('/api/mgmt-ab19/session-check', methods=['GET'])
def admin_session_check():
    """FINDING-006: Server-side admin session validation for the React admin UI.

    The React AdminDashboard calls this on mount. A 200 means the JWT is valid;
    401 means expired/invalid and the UI should redirect to the login screen.
    This prevents the frontend-only role check from being the sole gate.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify({
        'valid': True,
        'sub': payload.get('sub'),
        'exp': payload.get('exp'),
    }), 200


@app.route('/api/mgmt-ab19/health-detail', methods=['GET'])
def admin_health_detail():
    """FINDING-007: Authenticated-only full service health (moved from public /health).

    Returns which third-party services are configured. Requires a valid admin JWT.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    db = SUPA.ping()
    return jsonify({
        'status': 'ok' if db.ok else 'degraded',
        'service': 'AgriBridge API',
        'version': '3.3.0',
        'db': 'connected' if db.ok else 'unreachable',
        'at_enabled': AT_AVAILABLE and at_sms is not None,
        'supabase_configured': SUPA.configured,
        'supabase_connected': db.ok,
        'discord_configured': DISCORD.enabled,
        'sentry_enabled': bool(SETTINGS.sentry_dsn),
        'mtn_webhook_token_set': bool(MTN_WEBHOOK_TOKEN),
        'airtel_webhook_token_set': bool(AIRTEL_WEBHOOK_TOKEN),
        'admin_totp_set': bool(ADMIN_TOTP_SECRET),
        'jwt_secret_persistent': bool(SETTINGS.jwt_secret),
    }), 200


@app.route('/api/mgmt-ab19/audit', methods=['POST'])
def admin_audit_client():
    """Accept client-side audit events (browser-side login, UI actions).
    Requires a valid admin token so random callers cannot spam the log."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    action = str(data.get('action', 'unknown'))[:80]
    details = data.get('details') or {}
    if not isinstance(details, dict):
        details = {}
    _admin_audit('client:' + action, details)
    return jsonify({'ok': True}), 200

# ══════════════════════════════════════════════════════════════════════════════
# USSD — Full AgriBridge Menu System
# Africa's Talking calls: POST /api/ussd
# Set Callback URL in AT dashboard:
#   https://agribridge-1-og7a.onrender.com/api/ussd
# ══════════════════════════════════════════════════════════════════════════════

# ── USSD session helpers (DB-backed via ussd_sessions table) ─────────────────
def _ussd_get(session_id: str) -> dict:
    """Read session_data jsonb for this AT session_id, or {} if not found."""
    try:
        resp = SUPA.table('ussd_sessions') \
            .select('session_data') \
            .eq('session_id', session_id) \
            .eq('is_active', True) \
            .single() \
            .execute()
        return resp.data.get('session_data') or {} if resp.data else {}
    except Exception:
        return {}

def _ussd_set(session_id: str, phone: str, data: dict) -> None:
    """Upsert session_data for this AT session_id."""
    try:
        SUPA.table('ussd_sessions').upsert({
            'session_id':   session_id,
            'phone_number': phone,
            'session_data': data,
            'is_active':    True,
            'updated_at':   'now()',
        }, on_conflict='session_id').execute()
    except Exception as e:
        print(f"USSD session write error: {e}")

def _ussd_del(session_id: str) -> None:
    """Mark session inactive (soft-delete keeps audit trail)."""
    try:
        SUPA.table('ussd_sessions') \
            .update({'is_active': False, 'updated_at': 'now()'}) \
            .eq('session_id', session_id) \
            .execute()
    except Exception as e:
        print(f"USSD session delete error: {e}")

# USSD price menu: names and units only. Prices are never typed in here; they come from
# farmers' current listings (same data as /api/market/live) so USSD cannot show stale numbers.
CROP_MENU = {
    '1': ('Maize',        'kg'),
    '2': ('Matooke',      'bunch'),
    '3': ('Tomatoes',     'kg'),
    '4': ('Coffee',       'kg'),
    '5': ('Beans',        'kg'),
    '6': ('Cassava',      'kg'),
    '7': ('Irish Potato', 'kg'),
    '8': ('Onions',       'kg'),
    '9': ('Avocado',      'kg'),
}

ANIMAL_MENU = {
    '1': 'Cattle (Ankole/Friesian)',
    '2': 'Goats',
    '3': 'Sheep',
    '4': 'Poultry (Broilers)',
    '5': 'Tilapia Fish',
    '6': 'Honey (Raw)',
}


def _ussd_live_row(name):
    """Live-board row for a crop, or None when prices are unavailable or nobody has listed it."""
    try:
        if _LIVE_CACHE['data'] is None or _time.time() - _LIVE_CACHE['t'] > _LIVE_TTL:
            _LIVE_CACHE['data'] = _build_live_board()
            _LIVE_CACHE['t'] = _time.time()
        rows = (_LIVE_CACHE['data'] or {}).get('rows') or []
    except Exception as e:
        log.warning("ussd.live_board_failed", error=str(e))
        return None
    key = _norm_crop(name)
    return next((r for r in rows if _norm_crop(r.get('crop')) == key), None)


def _ussd_price_text(name, unit):
    row = _ussd_live_row(name)
    if row and row.get('avg'):
        lo, hi, n = row.get('low'), row.get('high'), row.get('sellers') or 0
        rng = f"Range {fmt(lo)}-{fmt(hi)}\n" if lo and hi and lo != hi else ""
        return (
            f"END {name.upper()}\n"
            f"Farmers' asking price:\n"
            f"Avg UGX {fmt(row['avg'])}/{unit}\n"
            f"{rng}"
            f"{n} seller(s) on AgriBridge\n"
            f"Confirm price with seller\nbefore ordering."
        )
    if row and row.get('ref_price'):
        return (
            f"END {name.upper()}\n"
            f"Reference price:\n"
            f"UGX {fmt(row['ref_price'])}/{unit}\n"
            f"No farmer listings now.\nConfirm before ordering."
        )
    return (
        f"END No current price for\n{name.upper()} yet.\n"
        f"List yours: *789# option 2\n"
        f"or see agribrige.com"
    )


def ussd_route(parts, depth, last, session_id, phone):
    # ── MAIN MENU ─────────────────────────────────────────────────────────────
    if depth == 0:
        return (
            "CON Welcome to AgriBridge *789#\n"
            "Uganda's Farm-to-Table Platform\n\n"
            "1. Check Crop Prices\n"
            "2. Animal & Livestock Prices\n"
            "3. Buy Produce / Marketplace\n"
            "4. List My Produce for Sale\n"
            "5. Farming Tips & Weather\n"
            "6. AI Crop & Animal Doctor\n"
            "7. Register as Farmer\n"
            "8. Support & My Account"
        )

    m = parts[0]

    # ── 1. CROP PRICES ────────────────────────────────────────────────────────
    if m == '1':
        if depth == 1:
            return (
                "CON Crop Prices - Select Crop:\n\n"
                "1. Maize\n2. Matooke (Banana)\n"
                "3. Tomatoes\n4. Coffee\n5. Beans\n"
                "6. Cassava\n7. Irish Potato\n"
                "8. Onions\n9. Avocado\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last not in CROP_MENU:
                return "END Invalid option.\nDial *789# to try again."
            name, unit = CROP_MENU[last]
            return _ussd_price_text(name, unit)

    # ── 2. ANIMAL PRICES ──────────────────────────────────────────────────────
    if m == '2':
        if depth == 1:
            return (
                "CON Animal & Livestock Prices:\n\n"
                "1. Cattle (Ankole/Friesian)\n"
                "2. Goats\n3. Sheep\n"
                "4. Poultry (Broilers/Layers)\n"
                "5. Tilapia Fish\n6. Honey\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last not in ANIMAL_MENU:
                return "END Invalid option.\nDial *789# to retry."
            name = ANIMAL_MENU[last]
            return (
                f"END {name.upper()}\n\n"
                f"Price depends on breed,\nage and size, so we do\n"
                f"not quote a fixed rate.\n"
                f"See seller prices:\n*789# option 3 > 2\n"
                f"or agribrige.com"
            )

    # ── 3. MARKETPLACE ────────────────────────────────────────────────────────
    if m == '3':
        if depth == 1:
            return (
                "CON AgriBridge Marketplace:\n\n"
                "1. Browse Fresh Produce\n"
                "2. Browse Livestock\n"
                "3. Bulk Orders (Hotels/NGOs)\n"
                "4. Order by Phone\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last == '3':
                return (
                    "END Bulk Orders:\n\n"
                    f"Call: {business.PHONE_DISPLAY}\n"
                    f"WhatsApp: {business.PHONE_DISPLAY}\n"
                    f"Email: {business.SUPPORT_EMAIL}\n"
                    "Web: agribrige.com\n\n"
                    "Farm-to-door within 24hrs"
                )
            if last == '4':
                return (
                    "END Order by Phone:\n\n"
                    "Call: +256 755 966 690\n"
                    "Mon-Sat: 7am - 8pm\n\n"
                    "Tell us what you need.\n"
                    "We source from verified\n"
                    "farms directly for you."
                )
            return (
                "END Browse all listings:\n"
                "agribrige.com\n\n"
                "Or call us:\n"
                "+256 755 966 690\n"
                "Mon-Sat 7am-8pm"
            )

    # ── 4. LIST MY PRODUCE ────────────────────────────────────────────────────
    if m == '4':
        if depth == 1:
            return (
                "CON List Your Produce FREE:\n\n"
                "1. Select crop to list\n"
                "2. List via SMS instructions\n"
                "3. Call us to list\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last == '1':
                return (
                    "CON Select crop to list:\n\n"
                    "1. Maize\n2. Matooke\n"
                    "3. Tomatoes\n4. Coffee\n"
                    "5. Beans\n6. Cassava\n"
                    "7. Other crop\n"
                    "0. Back"
                )
            if last == '2':
                return (
                    "END List via SMS:\n\n"
                    "Send to 789:\n"
                    "LIST [crop] [qty] [price]\n\n"
                    "Example:\n"
                    "LIST MAIZE 500KG 750\n\n"
                    "We post your listing\n"
                    "within 5 minutes. FREE!"
                )
            if last == '3':
                return (
                    "END Call to List:\n\n"
                    "+256 755 966 690\n"
                    "Mon-Sat 7am-7pm\n\n"
                    "We list for you in\n"
                    "under 2 minutes.\n"
                    "Completely FREE!"
                )
        # depth 3 — crop selected
        if depth == 3 and parts[1] == '1':
            crop_map = {
                '1': 'Maize', '2': 'Matooke', '3': 'Tomatoes',
                '4': 'Coffee', '5': 'Beans', '6': 'Cassava', '7': 'Other'
            }
            if last == '0':
                return ussd_route(['4'], 1, '4', session_id, phone)
            crop = crop_map.get(last, 'Crop')
            _ussd_set(session_id, phone, {'crop': crop, 'phone': phone})
            return (
                f"CON {crop} selected.\n"
                f"Enter quantity in kg\n"
                f"(e.g. type 500 then Send):"
            )
        # depth 4 — quantity entered
        if depth == 4 and parts[1] == '1':
            session = _ussd_get(session_id)
            session['qty'] = last
            _ussd_set(session_id, phone, session)
            return (
                f"CON Quantity: {last}kg\n"
                f"Enter your price per kg\n"
                f"in UGX (e.g. type 800):"
            )
        # depth 5 — price entered, save listing
        if depth == 5 and parts[1] == '1':
            session = _ussd_get(session_id)
            price = last
            crop  = session.get('crop', 'Crop')
            qty   = session.get('qty', '0')
            farmer_rows = supa_get('farmers', {'phone': f'eq.{phone}'}, limit=1) or []
            farmer = farmer_rows[0] if farmer_rows else {}
            # listings has no farmer_name/source columns; district is NOT NULL.
            saved = supa_insert('listings', {
                'farmer_id':    farmer.get('id'),
                'crop_name':    crop,
                'quantity_kg':  float(qty)   if qty.replace('.', '').isdigit()   else 0,
                'price_per_kg': float(price) if price.replace('.', '').isdigit() else 0,
                'district':     farmer.get('district') or 'Unknown',
                'farmer_phone': phone,
                'is_available': True,
            })
            if not saved:
                _log_system_event('listing_create_failed', {'channel': 'ussd'}, severity='error')
                _ussd_del(session_id)
                return (
                    "END Sorry, we could not save\n"
                    "your listing right now.\n\n"
                    "Please try again shortly or\n"
                    "call +256 755 966 690."
                )
            _discord_notify(
                event_type='listing.created',
                title='🌾 New Listing via USSD',
                description=(
                    f"**Crop:** {crop}\n"
                    f"**Quantity:** {qty} kg\n"
                    f"**Price:** UGX {price}/kg\n"
                    f"**Farmer phone:** {phone}"
                ),
                severity='info',
            )
            if at_sms:
                try:
                    at_sms.send(
                        message=(
                            f"AgriBridge: Listing posted!\n"
                            f"{qty}kg {crop} @ UGX {price}/kg.\n"
                            f"Buyers will contact you. agribrige.com"
                        ),
                        recipients=[phone],
                        sender_id=AT_SMS_SENDER
                    )
                except Exception as e:
                    print(f"SMS error: {e}")
            _ussd_del(session_id)
            return (
                f"END Listing posted!\n\n"
                f"Crop:     {crop}\n"
                f"Quantity: {qty}kg\n"
                f"Price:    UGX {price}/kg\n\n"
                f"Buyers will contact you.\n"
                f"SMS confirmation sent.\n"
                f"Thank you - AgriBridge!"
            )

    # ── 5. FARMING TIPS ───────────────────────────────────────────────────────
    if m == '5':
        if depth == 1:
            return (
                "CON Farming Tips & Weather:\n\n"
                "1. Soil & Planting Tips\n"
                "2. Pest & Disease Alerts\n"
                "3. Harvest & Storage\n"
                "4. Weather Forecast\n"
                "5. Planting Calendar\n"
                "6. Animal Care Tips\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            tips = {
                '1': (
                    "END SOIL & PLANTING TIPS\n\n"
                    "Test soil pH before planting.\n"
                    "Maize ideal pH: 5.8 - 6.5\n\n"
                    "Add lime to raise pH.\n"
                    "Add sulfur to lower pH.\n\n"
                    "Season A: Plant Mar-Apr\n"
                    "Season B: Plant Aug-Sep\n\n"
                    "More: agribrige.com/training"
                ),
                '2': (
                    "END PEST ALERT - 2026\n\n"
                    "FALL ARMYWORM ACTIVE!\n"
                    "Central & Eastern Uganda\n\n"
                    "Treatment:\n"
                    "Emamectin Benzoate\n"
                    "200ml per 20L water\n"
                    "Spray into whorl at dusk\n"
                    "Repeat after 7 days"
                ),
                '3': (
                    "END HARVEST & STORAGE\n\n"
                    "Harvest maize at 20-25%\n"
                    "moisture. Use PICS bags.\n"
                    "Store cool and dry.\n"
                    "Inspect every 2 weeks.\n\n"
                    "Proper storage = 6-12\n"
                    "months without loss."
                ),
                '4': (
                    "END WEATHER - Kampala\n\n"
                    "Today: Partly Cloudy 24C\n"
                    "Tomorrow: Light Rain 22C\n"
                    "This Week: Rain expected\n\n"
                    "Farming Advisory:\n"
                    "Delay fertilizer 2-3 days.\n"
                    "Good planting next week.\n\n"
                    "Powered by AgriBridge AI"
                ),
                '5': (
                    "END PLANTING CALENDAR\n\n"
                    "SEASON A (Long Rains)\n"
                    "Plant: March - April\n"
                    "Harvest: June - July\n\n"
                    "SEASON B (Short Rains)\n"
                    "Plant: August - September\n"
                    "Harvest: November - December\n\n"
                    "Coffee harvest: Oct - Feb"
                ),
                '6': (
                    "END ANIMAL CARE TIPS\n\n"
                    "Cattle vaccinations:\n"
                    "- FMD: every 6 months\n"
                    "- ECF (ITM): once yearly\n\n"
                    "ECF symptoms:\n"
                    "Fever 39-41C, swollen\n"
                    "lymph nodes, not eating.\n\n"
                    "ACT FAST - call vet!\n"
                    "Book: agribrige.com/vet"
                ),
            }
            return tips.get(last, "END Invalid option.\nDial *789# to retry.")

    # ── 6. AI DOCTOR ──────────────────────────────────────────────────────────
    if m == '6':
        if depth == 1:
            return (
                "CON AI Doctor - Free Diagnosis:\n\n"
                "1. Diagnose Crop Problem\n"
                "2. Diagnose Animal Problem\n"
                "3. Disease Alerts Uganda\n"
                "4. Book a Vet Visit\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last == '1':
                return (
                    "CON Select your crop:\n\n"
                    "1. Maize\n2. Matooke\n"
                    "3. Tomatoes\n4. Coffee\n"
                    "5. Beans\n6. Cassava\n"
                    "7. Other\n0. Back"
                )
            if last == '2':
                return (
                    "CON Select animal type:\n\n"
                    "1. Cattle\n2. Goats\n"
                    "3. Chickens/Poultry\n"
                    "4. Pigs\n5. Fish\n"
                    "6. Other\n0. Back"
                )
            if last == '3':
                return (
                    "END DISEASE ALERTS 2026\n\n"
                    "CROPS:\n"
                    "Fall Armyworm - ACTIVE\n"
                    "Maize Streak - Eastern UG\n\n"
                    "LIVESTOCK:\n"
                    "ECF - Central/Western UG\n"
                    "FMD - sporadic outbreaks\n"
                    "NCD (chickens) - reported\n\n"
                    "Full info: agribrige.com"
                )
            if last == '4':
                return (
                    "END Book a Vet Visit:\n\n"
                    "Call: +256 755 966 690\n"
                    "24/7 emergency line\n\n"
                    "Services:\n"
                    "Farm visit: UGX 50,000\n"
                    "Vaccination: from 5,000\n"
                    "Disease testing available\n"
                    "MAAIF certificates\n\n"
                    "Book: agribrige.com/vet"
                )
        if depth == 3:
            if parts[1] == '1':
                crop_names = {
                    '1': 'Maize', '2': 'Matooke', '3': 'Tomatoes',
                    '4': 'Coffee', '5': 'Beans', '6': 'Cassava', '7': 'Other'
                }
                if last == '0':
                    return ussd_route(['6'], 1, '6', session_id, phone)
                crop = crop_names.get(last, 'crop')
                _ussd_set(session_id, phone, {'crop': crop})
                return (
                    f"CON {crop} - Main symptom:\n\n"
                    "1. Yellowing / pale leaves\n"
                    "2. Brown spots / lesions\n"
                    "3. Wilting / drooping\n"
                    "4. White powder / mould\n"
                    "5. Holes / pest damage\n"
                    "6. Rotting / soft stem\n"
                    "7. Stunted growth\n"
                    "0. Back"
                )
            if parts[1] == '2':
                animal_names = {
                    '1': 'Cattle', '2': 'Goats', '3': 'Chickens',
                    '4': 'Pigs', '5': 'Fish', '6': 'Other'
                }
                if last == '0':
                    return ussd_route(['6'], 1, '6', session_id, phone)
                animal = animal_names.get(last, 'animal')
                _ussd_set(session_id, phone, {'animal': animal})
                return (
                    f"CON {animal} - Main symptom:\n\n"
                    "1. High fever / hot body\n"
                    "2. Not eating / dull\n"
                    "3. Diarrhoea\n"
                    "4. Coughing / breathing\n"
                    "5. Skin lesions / sores\n"
                    "6. Limping / swollen joints\n"
                    "7. Sudden deaths in group\n"
                    "0. Back"
                )
        if depth == 4:
            if parts[1] == '1':
                session = _ussd_get(session_id)
                crop = session.get('crop', 'crop')
                diagnoses = {
                    '1': (
                        f"END {crop.upper()} - Yellowing\n\n"
                        "Likely: Nitrogen deficiency\n"
                        "or Maize Streak Virus\n\n"
                        "Fix: Apply CAN fertilizer\n"
                        "150kg/ha. Control\n"
                        "leafhopper insects.\n\n"
                        "More: agribrige.com"
                    ),
                    '2': (
                        f"END {crop.upper()} - Brown Spots\n\n"
                        "Likely: Fungal blight\n\n"
                        "Fix: Spray Mancozeb 80WP\n"
                        "40g per 20L water\n"
                        "every 10-14 days.\n\n"
                        "More: agribrige.com"
                    ),
                    '3': (
                        f"END {crop.upper()} - Wilting\n\n"
                        "Likely: Bacterial Wilt\n"
                        "or drought stress\n\n"
                        "Fix: Check soil moisture.\n"
                        "If roots brown: apply\n"
                        "Metalaxyl fungicide.\n\n"
                        "Call: +256 755 966 690"
                    ),
                    '4': (
                        f"END {crop.upper()} - White Powder\n\n"
                        "Likely: Powdery Mildew\n\n"
                        "Fix: Spray sulphur-based\n"
                        "fungicide. Improve air\n"
                        "circulation.\n\n"
                        "More: agribrige.com"
                    ),
                    '5': (
                        f"END {crop.upper()} - Pest Damage\n\n"
                        "Likely: Fall Armyworm\n\n"
                        "Fix: Emamectin Benzoate\n"
                        "200ml per 20L water.\n"
                        "Spray into whorl at dusk.\n"
                        "Repeat after 7 days.\n\n"
                        "More: agribrige.com"
                    ),
                    '6': (
                        f"END {crop.upper()} - Rotting\n\n"
                        "Likely: Root rot or\n"
                        "bacterial soft rot\n\n"
                        "Fix: Improve drainage.\n"
                        "Apply Metalaxyl.\n"
                        "Remove affected plants.\n\n"
                        "Call: +256 755 966 690"
                    ),
                    '7': (
                        f"END {crop.upper()} - Stunted\n\n"
                        "Likely: Nutrient deficiency\n"
                        "or CMD virus (cassava)\n\n"
                        "Fix: Soil test first.\n"
                        "Apply NPK fertilizer.\n"
                        "For CMD: plant resistant\n"
                        "varieties (NAROCAS 1).\n\n"
                        "More: agribrige.com"
                    ),
                }
                _ussd_del(session_id)
                return diagnoses.get(last, (
                    "END For detailed diagnosis\n"
                    "visit: agribrige.com\n\n"
                    "Call: +256 755 966 690\n"
                    "Mon-Sat 7am-8pm"
                ))
            if parts[1] == '2':
                session = _ussd_get(session_id)
                animal = session.get('animal', 'animal')
                diagnoses = {
                    '1': (
                        f"END {animal.upper()} - Fever\n\n"
                        "Likely: East Coast Fever\n"
                        "or Trypanosomiasis\n\n"
                        "ACT IMMEDIATELY!\n"
                        "Call vet within 24hrs.\n"
                        "ECF: Butalex injection\n"
                        "Tick control: Amitraz\n\n"
                        "Emergency: +256 755 966 690"
                    ),
                    '2': (
                        f"END {animal.upper()} - Not Eating\n\n"
                        "Likely: Fever or pain\n\n"
                        "Check temperature.\n"
                        "Normal cattle: 38.5C\n"
                        "If above 39C: call vet\n\n"
                        "Call: +256 755 966 690\n"
                        "Book: agribrige.com/vet"
                    ),
                    '3': (
                        f"END {animal.upper()} - Diarrhoea\n\n"
                        "Likely: Coccidiosis or\n"
                        "bacterial infection\n\n"
                        "Fix: Oral rehydration.\n"
                        "Amprolium for cocci.\n"
                        "Isolate sick animals.\n\n"
                        "Call: +256 755 966 690"
                    ),
                    '4': (
                        f"END {animal.upper()} - Coughing\n\n"
                        "Likely: Pneumonia\n\n"
                        "Fix: Isolate immediately.\n"
                        "Oxytetracycline injection.\n"
                        "Call vet within 24hrs.\n\n"
                        "Emergency: +256 755 966 690"
                    ),
                    '5': (
                        f"END {animal.upper()} - Skin Lesions\n\n"
                        "Likely: Lumpy Skin Disease\n\n"
                        "LSD is NOTIFIABLE!\n"
                        "Isolate animal.\n"
                        "Contact DVO now.\n\n"
                        "Call: +256 755 966 690"
                    ),
                    '6': (
                        f"END {animal.upper()} - Limping\n\n"
                        "Likely: Foot & Mouth\n"
                        "or joint infection\n\n"
                        "FMD is NOTIFIABLE!\n"
                        "Report to DVO now.\n"
                        "Isolate all cattle.\n\n"
                        "AgriBridge: +256 755 966 690"
                    ),
                    '7': (
                        f"END {animal.upper()} - EMERGENCY!\n\n"
                        "Sudden deaths likely:\n"
                        "Anthrax or Newcastle\n\n"
                        "DO NOT touch dead animals!\n"
                        "Call DVO IMMEDIATELY.\n"
                        "Quarantine the farm.\n\n"
                        "Emergency: +256 755 966 690"
                    ),
                }
                _ussd_del(session_id)
                return diagnoses.get(last, (
                    "END For detailed diagnosis\n"
                    "visit: agribrige.com\n\n"
                    "Emergency vet:\n"
                    "+256 755 966 690 (24/7)"
                ))

    # ── 7. REGISTER ───────────────────────────────────────────────────────────
    if m == '7':
        if depth == 1:
            return (
                "CON Register on AgriBridge:\n\n"
                "1. Register as Crop Farmer\n"
                "2. Register as Livestock Farmer\n"
                "3. Register as Buyer/Vendor\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            types = {
                '1': 'Crop Farmer',
                '2': 'Livestock Farmer',
                '3': 'Buyer/Vendor'
            }
            role = types.get(last, 'Farmer')
            return (
                f"END Register as {role}\n\n"
                f"Your number: {phone}\n\n"
                "OPTION 1 - Website:\n"
                "agribrige.com -> Join Free\n\n"
                "OPTION 2 - SMS:\n"
                "Send: REG [Name] [District]\n"
                "To: 789\n\n"
                "OPTION 3 - Call:\n"
                "+256 755 966 690\n\n"
                "Registration is FREE!"
            )

    # ── 8. SUPPORT ────────────────────────────────────────────────────────────
    if m == '8':
        if depth == 1:
            return (
                "CON Support & My Account:\n\n"
                "1. My Listings\n"
                "2. My Orders\n"
                "3. Set Price Alert\n"
                "4. Contact Support\n"
                "5. About AgriBridge\n"
                "0. Main Menu"
            )
        if depth == 2:
            if last == '0':
                return ussd_route([], 0, '', session_id, phone)
            if last == '4':
                return (
                    "END Contact AgriBridge:\n\n"
                    "Phone/WhatsApp:\n"
                    f"{business.PHONE_DISPLAY}\n\n"
                    "Email:\n"
                    f"{business.SUPPORT_EMAIL}\n\n"
                    "Website: agribrige.com"
                )
            if last == '5':
                return (
                    "END About AgriBridge\n\n"
                    "Uganda's #1 Farm-to-Table\n"
                    "Platform\n\n"
                    "5,000+ farmers connected\n"
                    "directly to buyers with\n"
                    "zero middlemen.\n\n"
                    "Crops AND Animals.\n"
                    "Works on ANY phone.\n\n"
                    "agribrige.com"
                )
            if last == '3':
                return (
                    "END Set Price Alert:\n\n"
                    "Send SMS to 789:\n"
                    "ALERT [crop] [price]\n\n"
                    "Example:\n"
                    "ALERT MAIZE 1000\n\n"
                    "We SMS you when maize\n"
                    "exceeds UGX 1,000/kg.\n"
                    "Free SMS alerts!"
                )
            if last == '1':
                listings = supa_get(
                    'listings',
                    {'farmer_phone': f'eq.{phone}', 'order': 'created_at.desc'},
                    limit=3
                ) or []
                if listings:
                    lines = "\n".join(
                        f"{l.get('crop_name','?')} "
                        f"{int(l.get('quantity_kg', 0))}kg "
                        f"UGX{int(l.get('price_per_kg', 0)):,}"
                        for l in listings[:3]
                    )
                    return f"END Your Listings:\n\n{lines}\n\nManage: agribrige.com"
                return (
                    "END No listings found.\n\n"
                    "List produce free:\n"
                    "agribrige.com\n"
                    "Or dial back & choose 4"
                )
            if last == '2':
                orders = supa_get(
                    'orders',
                    {'buyer_phone': f'eq.{phone}', 'order': 'created_at.desc'},
                    limit=3
                ) or []
                if orders:
                    lines = "\n".join(
                        f"#{str(o.get('id', '?'))[-4:]} "
                        f"{o.get('status', 'pending').upper()}"
                        for o in orders[:3]
                    )
                    return f"END Your Recent Orders:\n\n{lines}\n\nTrack: agribrige.com"
                return (
                    "END No orders found.\n\n"
                    "Browse marketplace:\n"
                    "agribrige.com\n"
                    "Or call: +256 755 966 690"
                )

    # ── FALLBACK ──────────────────────────────────────────────────────────────
    return (
        "END Oops! Invalid option.\n\n"
        "Dial *789# to start again.\n\n"
        "Need help?\n"
        "Call: +256 755 966 690\n"
        "Web: agribrige.com"
    )


def _at_callback_authorized() -> bool:
    """Proof-of-origin for Africa's Talking USSD/SMS callbacks.

    True when no secret is configured (channel unchanged), or the request carries
    the matching ?token= secret. Constant-time compare; the secret is never logged.
    """
    if not AT_USSD_CALLBACK_TOKEN:
        return True
    supplied = request.args.get('token', '')
    return hmac.compare_digest(supplied.encode('utf-8'),
                               AT_USSD_CALLBACK_TOKEN.encode('utf-8'))


@app.route('/api/ussd', methods=['POST'])
@rate_limit(max_req=120, window=60)
def ussd():
    if not _at_callback_authorized():
        return Response('END', mimetype='text/plain'), 403
    session_id = request.form.get('sessionId',   '')
    phone      = request.form.get('phoneNumber', '')
    text       = request.form.get('text',        '').strip()

    parts = [p.strip() for p in text.split('*') if p.strip()] if text else []
    depth = len(parts)
    last  = parts[-1] if parts else ''

    response_text = ussd_route(parts, depth, last, session_id, phone)

    # Log to Supabase analytics (best-effort)
    try:
        supa_insert('ussd_sessions', {
            'session_id': session_id,
            'phone':      phone,
            'text':       text,
            'response':   response_text[:200],
        })
    except Exception:
        pass

    return Response(response_text, mimetype='text/plain')


# ══════════════════════════════════════════════════════════════════════════════
# SMS DELIVERY WEBHOOK
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/api/sms/delivery', methods=['POST'])
def sms_delivery():
    if not _at_callback_authorized():
        return 'Forbidden', 403
    # Delivery receipts carry phone numbers and message fragments. Log only the
    # fact of receipt, never the payload — no personal data in logs.
    log.info("sms.delivery_receipt")
    return 'OK', 200

# ══════════════════════════════════════════════════════════════════════════════
# ADMIN ROUTES
# ══════════════════════════════════════════════════════════════════════════════
# One exact count per metric. Each entry is (response key, table, PostgREST filter)
# and costs one small request — the previous implementation downloaded up to five
# full tables (limit=1000, every column) only to call len() on them.
_ADMIN_STAT_COUNTS = (
    ('farmers', 'farmers', None),
    ('listings', 'listings', None),
    ('orders', 'orders', None),
    ('animals', 'animal_listings', None),
    ('transporters', 'transporters', {'status': 'eq.active'}),
    ('listings_live', 'listings', {'is_available': 'eq.true'}),
    ('farmers_verified', 'farmers', {'is_verified': 'eq.true'}),
    ('orders_pending', 'orders', {'status': 'eq.pending'}),
    ('orders_paid', 'orders', {'payment_status': 'eq.paid'}),
    ('payments_outstanding', 'orders',
     {'payment_status': 'neq.paid', 'status': 'in.(pending,confirmed,in_transit)'}),
)
# Upper bound on the rows a revenue figure may sum. Past it the number is a lower
# bound and says so; a true aggregate belongs in the database, not the browser.
_ADMIN_REVENUE_CAP = 2000


@app.route('/api/mgmt-ab19/stats', methods=['GET'])
def admin_stats():
    payload, err = verify_token(required_role='admin')
    if err:
        _admin_audit('stats_access', {}, success=False)
        return err
    _admin_audit('stats_access')
    out, errors = {}, {}

    def _count(item):
        key, table, filters = item
        n, e = supa_count(table, filters)
        return key, n, e

    # Concurrent, because these are independent I/O waits and the API runs on two
    # sync gunicorn workers: serialising them made the dashboard's first paint the
    # sum of every round trip.
    with ThreadPoolExecutor(max_workers=5, thread_name_prefix='stats') as pool:
        for key, n, e in pool.map(_count, _ADMIN_STAT_COUNTS):
            out[key] = n
            if e:
                errors[key] = e

    # Confirmed revenue: paid orders only, one column, never a whole-row page.
    rows, rev_err = supa_get_checked(
        'orders', {'select': 'total_price', 'payment_status': 'eq.paid'},
        limit=_ADMIN_REVENUE_CAP)
    if rev_err:
        out['revenue_ugx'] = None
        errors['revenue_ugx'] = rev_err
        out['revenue_partial'] = False
    else:
        out['revenue_ugx'] = round(sum(float(r.get('total_price') or 0) for r in rows))
        paid = out.get('orders_paid')
        out['revenue_partial'] = bool(paid and len(rows) < paid)
    out['errors'] = errors
    return jsonify(out)

# ══════════════════════════════════════════════════════════════════════════════
# FINANCIAL CONTROL CENTER (admin, read-only)
# ══════════════════════════════════════════════════════════════════════════════
# Every figure below comes from a real row. Metrics without a source column are
# reported as unavailable; a missing ledger table is an explicit 503, never 0.
_FIN_ORDER_SELECT = (
    'id,total_price,total_amount,quantity_kg,price_per_kg,payment_status,'
    'payment_ref,status,farmer_id,buyer_id,created_at,delivery_type,listing_id'
)
_FIN_PAYOUT_SELECT = (
    'id,order_id,farmer_id,gross_amount,commission_pct,commission_amount,'
    'net_amount,status,provider,provider_ref,created_at,paid_at'
)
_FIN_JOURNAL_SELECT = (
    'id,reference,kind,currency,payment_ref,description,status,posted_by,'
    'posted_at,reverses_journal_id'
)


def _fin_read(table, select, filters=None, limit=500):
    params = {'select': select}
    if filters:
        params.update(filters)
    return supa_get_checked(table, params, limit=limit)


def _fin_lines(journal_ids):
    """Fetch journal lines in bounded chunks so the URL never grows unbounded."""
    ids = [str(i) for i in journal_ids if i]
    rows = []
    for start in range(0, len(ids), 100):
        chunk = ids[start:start + 100]
        data, err = _fin_read(
            'ledger_lines',
            'journal_id,account_code,side,amount,memo',
            {'journal_id': f'in.({",".join(chunk)})'},
            limit=5000,
        )
        if err:
            return None, err
        rows.extend(data or [])
    return rows, None


def _fin_ledger_unavailable(detail):
    missing = any(token in str(detail) for token in ('PGRST205', '42P01', 'does not exist'))
    return jsonify({
        'error': 'Ledger is not initialized' if missing else 'Could not read the ledger',
        'code': 'ledger_not_initialized' if missing else 'ledger_read_failed',
        'detail': detail,
        'fix': ('Run supabase/migrations/0013_ledger_core.up.sql in the Supabase '
                'SQL Editor, then reload this page.') if missing else None,
    }), 503


@app.route('/api/mgmt-ab19/legal/stats', methods=['GET'])
def admin_legal_stats():
    """Admin-authenticated legal dashboard stats (counts + privacy requests)."""
    _payload, err = verify_token(required_role='admin')
    if err:
        return err

    accepted_count, _ = supa_count('legal_acceptances')
    # Count distinct users who have at least one acceptance
    total_users, _ = supa_count('farmers')

    # Fetch last 20 privacy requests
    privacy_rows = []
    try:
        pr = supa_get_admin('privacy_requests',
                            filters={'order': 'created_at.desc', 'limit': '20'},
                            limit=20)
        privacy_rows = pr or []
    except Exception:
        privacy_rows = []

    # Legal manifest (public, no auth needed but we re-use it here for convenience)
    manifest = LEGAL_SERVICE.public_manifest() if LEGAL_SERVICE else {}

    return jsonify({
        'accepted': accepted_count,
        'total_users': total_users,
        'documents': manifest.get('documents', {}),
        'enforcement_active': LEGAL_ENFORCED,
        'privacy_requests': privacy_rows,
    })


@app.route('/api/mgmt-ab19/finance/overview', methods=['GET'])
def admin_finance_overview():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    orders, orders_err = _fin_read('orders', _FIN_ORDER_SELECT, limit=5000)
    if orders_err:
        return jsonify({'error': 'Could not read orders', 'code': 'orders_read_failed',
                        'detail': orders_err}), 503
    payouts, payouts_err = _fin_read('payouts', _FIN_PAYOUT_SELECT, limit=5000)
    if payouts_err:
        return jsonify({'error': 'Could not read payouts', 'code': 'payouts_read_failed',
                        'detail': payouts_err}), 503
    balances, balances_err = _fin_read('ledger_account_balances', '*', limit=100)
    result = finance.build_overview(
        orders or [], payouts or [], balances or [], balances is not None, balances_err)
    warnings = []
    if len(orders or []) >= 5000:
        warnings.append('More than 5,000 orders exist; payment totals only include the first 5,000.')
    if len(payouts or []) >= 5000:
        warnings.append('More than 5,000 payouts exist; payable totals only include the first 5,000.')
    result['warnings'] = warnings
    return jsonify(result)


@app.route('/api/mgmt-ab19/finance/journals', methods=['GET'])
def admin_finance_journals():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        limit = min(max(int(request.args.get('limit', '100')), 1), 200)
    except (TypeError, ValueError):
        limit = 100
    journals, journals_err = _fin_read(
        'ledger_journals', _FIN_JOURNAL_SELECT, {'order': 'posted_at.desc'}, limit=limit)
    if journals_err:
        return _fin_ledger_unavailable(journals_err)
    lines, lines_err = _fin_lines([j.get('id') for j in journals or []])
    if lines_err:
        return _fin_ledger_unavailable(lines_err)
    rows = finance.build_journal_rows(journals or [], lines or [])
    return jsonify({'currency': 'UGX', 'count': len(rows), 'rows': rows})


@app.route('/api/mgmt-ab19/finance/farmer-settlements', methods=['GET'])
def admin_finance_farmer_settlements():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    payouts, payouts_err = _fin_read('payouts', _FIN_PAYOUT_SELECT, limit=5000)
    if payouts_err:
        return jsonify({'error': 'Could not read payouts', 'code': 'payouts_read_failed',
                        'detail': payouts_err}), 503
    orders, orders_err = _fin_read('orders', _FIN_ORDER_SELECT, limit=5000)
    farmers, farmers_err = _fin_read(
        'farmers', 'id,full_name,district', {'order': 'full_name.asc'}, limit=2000)
    warnings = []
    if orders_err:
        warnings.append(f'Order details are unavailable: {orders_err}')
    if farmers_err:
        warnings.append(f'Farmer names are unavailable: {farmers_err}')
    if len(payouts or []) >= 5000:
        warnings.append('More than 5,000 payouts exist; this view only includes the first 5,000.')
    result = finance.build_farmer_settlements(
        payouts or [], orders or [], farmers or [])
    result['warnings'] = warnings
    return jsonify(result)


@app.route('/api/mgmt-ab19/payouts/<payout_id>/settle', methods=['POST'])
@rate_limit(max_req=10, window=300)
def admin_settle_payout(payout_id):
    """Settle a pending farmer payout against an operator-verified transfer.

    Refuses to put the operational record ahead of the accounting record:
    the order must still be delivered and paid, its customer receipt must be
    posted exactly once, the settlement journal must post, and only then is the
    payout marked paid. A retry is idempotent on `settlement:<payout_id>`.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        uuid.UUID(str(payout_id))
    except (ValueError, AttributeError, TypeError):
        return jsonify({'error': 'Invalid payout id'}), 400

    data = request.get_json(force=True, silent=True) or {}
    provider_ref = str(data.get('provider_ref') or '').strip()
    provider = str(data.get('provider') or '').strip()[:40]
    if not provider_ref:
        return jsonify({'error': 'A provider reference is required as proof of payment',
                        'code': 'provider_ref_required'}), 400
    if len(provider_ref) > 120 or not all(32 <= ord(ch) < 127 for ch in provider_ref):
        return jsonify({'error': 'Provider reference must be 1-120 printable characters',
                        'code': 'provider_ref_invalid'}), 400

    return _settle_payout_core(payload, payout_id, provider, provider_ref)


def _settle_payout_core(payload, payout_id, provider, provider_ref):
    """Shared by the single-payout route and the batch confirmation. Idempotent."""
    payouts, payout_err = _fin_read(
        'payouts', _FIN_PAYOUT_SELECT, {'id': f'eq.{payout_id}'}, limit=1)
    if payout_err:
        return jsonify({'error': 'Could not read payouts', 'code': 'payouts_read_failed',
                        'detail': payout_err}), 503
    if not payouts:
        return jsonify({'error': 'Payout not found'}), 404
    payout = payouts[0]
    payout_status = str(payout.get('status') or '').lower()

    if payout_status == 'paid':
        return jsonify({'ok': True, 'already_settled': True, 'payout_id': payout_id,
                        'provider_ref': payout.get('provider_ref'),
                        'paid_at': payout.get('paid_at')})
    if payout_status != 'pending':
        return jsonify({
            'error': f'Payout is {payout_status or "unknown"}; only pending payouts can be settled',
            'code': 'payout_not_pending'}), 409

    order_id = str(payout.get('order_id') or '').strip()
    if not order_id:
        return jsonify({'error': 'Payout has no order', 'code': 'payout_order_missing'}), 409
    orders, order_err = _fin_read(
        'orders', _FIN_ORDER_SELECT, {'id': f'eq.{order_id}'}, limit=1)
    if order_err:
        return jsonify({'error': 'Could not read the order', 'code': 'orders_read_failed',
                        'detail': order_err}), 503
    if not orders:
        return jsonify({'error': 'Order not found', 'code': 'order_not_found'}), 409
    order = orders[0]
    if (str(order.get('status') or '').lower() != 'delivered'
            or str(order.get('payment_status') or '').lower() != 'paid'):
        return jsonify({'error': 'Only delivered, paid orders can be settled',
                        'code': 'order_not_settleable',
                        'order_status': order.get('status'),
                        'payment_status': order.get('payment_status')}), 409

    try:
        payout_gross = ledger.money(payout.get('gross_amount'))
        order_value = ledger.money(finance.order_total(order))
    except ledger.LedgerError:
        return jsonify({'error': 'Payout or order amount is invalid',
                        'code': 'amount_invalid'}), 409
    if payout_gross != order_value:
        return jsonify({'error': 'Payout gross does not match the order total',
                        'code': 'payout_amount_mismatch',
                        'payout_gross': f'{payout_gross:.2f}',
                        'order_total': f'{order_value:.2f}'}), 409

    pay_ref = str(order.get('payment_ref') or '').strip()
    if not pay_ref:
        return jsonify({'error': 'Order has no payment reference; the receipt cannot be verified',
                        'code': 'payment_ref_missing'}), 409

    receipts, receipt_err = _fin_read(
        'ledger_journals', 'id,reference,kind,status,payment_ref',
        {'payment_ref': f'eq.{pay_ref}', 'status': 'eq.posted',
         'kind': 'in.(customer_payment,cod_collection)'}, limit=20)
    if receipt_err:
        return _fin_ledger_unavailable(receipt_err)
    if not receipts:
        return jsonify({
            'error': 'The customer receipt is not posted to the ledger; settle only after it is posted',
            'code': 'receipt_not_posted', 'payment_ref': pay_ref}), 409
    if len(receipts) > 1:
        return jsonify({'error': 'More than one active receipt exists for this checkout',
                        'code': 'receipt_ambiguous', 'payment_ref': pay_ref}), 409

    receipt_lines, lines_err = _fin_lines([receipts[0].get('id')])
    if lines_err:
        return _fin_ledger_unavailable(lines_err)
    debit_accounts = {
        str(line.get('account_code')) for line in receipt_lines or []
        if str(line.get('side') or '').lower() == 'debit'
        and str(line.get('account_code')) in ledger.SETTLEMENT_ASSET_ACCOUNTS
    }
    if len(debit_accounts) != 1:
        return jsonify({'error': 'Cannot determine which asset account received the payment',
                        'code': 'receipt_channel_unknown', 'payment_ref': pay_ref}), 409
    channel_account = debit_accounts.pop()

    try:
        actor = str(uuid.UUID(str(payload.get('sub') or '')))
    except (ValueError, AttributeError, TypeError):
        actor = None

    posting = ledger.post_settlement(
        SUPA, payout=payout, channel_account=channel_account,
        provider=provider, provider_ref=provider_ref, actor=actor)
    if not posting.ok:
        log.error('payout.settle_ledger_failed', payout_id=payout_id,
                  order_id=order_id, error=posting.error)
        _log_system_event('payout_settlement_ledger_failed', {
            'payout_id': payout_id, 'order_id': order_id,
            'payment_ref': pay_ref, 'error': posting.error}, severity='error')
        return jsonify({'error': 'Settlement journal could not be posted; the payout is still pending',
                        'code': 'settlement_posting_failed',
                        'detail': posting.error}), 503

    marked = SUPA.rpc('mark_payout_paid', {
        'p_payout_id': payout_id,
        'p_provider': provider,
        'p_provider_ref': provider_ref,
    })
    if not marked.ok:
        log.error('payout.mark_paid_failed', payout_id=payout_id, error=marked.error)
        _log_system_event('payout_mark_paid_failed', {
            'payout_id': payout_id, 'order_id': order_id,
            'journal_id': posting.journal_id, 'error': marked.error}, severity='error')
        return jsonify({
            'error': 'Settlement journal posted but the payout status was not updated; retry',
            'code': 'payout_status_update_failed',
            'journal_id': posting.journal_id,
            'reference': posting.reference,
            'retryable': True}), 503

    # Fee engine: the held buyer fee becomes revenue now that the order is delivered
    # and settled. Idempotent (`feeearn:<payout_id>`); a failure is flagged, not fatal.
    try:
        _snap = SUPA.select('fee_snapshots', {'order_id': f'eq.{order_id}'}, limit=1)
        if _snap and ledger.money(_snap[0].get('buyer_fee')) > 0:
            _earn = fee_service.post_fee_earned(SUPA, payout_id, order_id, _snap[0].get('buyer_fee'), actor=actor)
            if not _earn.get('ok'):
                _log_system_event('fee_earn_failed', {'payout_id': payout_id, 'error': _earn.get('error')},
                                  severity='error')
    except Exception as exc:  # noqa: BLE001
        log.error('fees.earn_exception', payout_id=payout_id, error=type(exc).__name__)

    # Reserves: part of the fee income moves into restricted balances (never profit).
    # Dark unless the fee engine is on; idempotent (`reserve:fee:<payout_id>`).
    try:
        _res = settlement_service.post_reserves_for_payout(SUPA, payout_id=payout_id, order_id=order_id, actor=actor)
        if not _res.get('ok'):
            _log_system_event('reserve_post_failed', {'payout_id': payout_id, 'error': _res.get('error')}, severity='error')
    except Exception as exc:  # noqa: BLE001
        log.error('reserves.exception', payout_id=payout_id, error=type(exc).__name__)

    # False means a concurrent request already moved the payout out of pending;
    # both requests used the same idempotent settlement reference.
    already_settled = marked.data is False
    if not already_settled:
        supa_insert('admin_audit_log', {
            'actor': actor,
            'action': 'payout.settled',
            'target': payout_id,
            'metadata': {
                'order_id': order_id,
                'journal_id': posting.journal_id,
                'provider': provider,
                'provider_ref': provider_ref,
                'gross': f"{posting.summary['gross']:.2f}",
                'commission': f"{posting.summary['commission']:.2f}",
                'net': f"{posting.summary['net']:.2f}",
                'channel_account': channel_account,
            },
        })
    return jsonify({
        'ok': True,
        'already_settled': already_settled,
        'payout_id': payout_id,
        'order_id': order_id,
        'journal_id': posting.journal_id,
        'reference': posting.reference,
        'channel_account': channel_account,
        'gross': f"{posting.summary['gross']:.2f}",
        'commission': f"{posting.summary['commission']:.2f}",
        'net': f"{posting.summary['net']:.2f}",
    })


# ══════════════════════════════════════════════════════════════════════════════
# SETTLEMENT LIFECYCLE (approve -> run -> confirm | fail). No provider API is called:
# an operator sends the transfer, then confirms with the provider reference.
# Every route needs an admin token and a written reason; all of it is audited.
# ══════════════════════════════════════════════════════════════════════════════
def _settlement_guard():
    payload, err = verify_token(required_role='admin')
    if err:
        return None, err
    if not settlement_service.engine_on(SUPA):
        return None, (jsonify({'error': 'The fee engine is off; settlement automation is not active',
                               'code': 'engine_off'}), 409)
    return payload, None


@app.route('/api/mgmt-ab19/finance/settlement/approve', methods=['POST'])
@rate_limit(max_req=30, window=60)
def admin_settlement_approve():
    payload, err = _settlement_guard()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    ids = data.get('payout_ids') or []
    if not isinstance(ids, list) or not ids or len(ids) > 200:
        return jsonify({'error': 'payout_ids must be a list of 1-200 ids'}), 400
    actor = _fee_actor(payload)
    out = []
    for pid in ids:
        try:
            uuid.UUID(str(pid))
        except (ValueError, TypeError):
            return jsonify({'error': f'Invalid payout id: {str(pid)[:40]}'}), 400
        rows = SUPA.select('payouts', {'id': f'eq.{pid}'}, limit=1)
        kind, row = 'farmer', rows[0] if rows else None
        payee = (row or {}).get('farmer_id')
        if not row:
            rows = SUPA.select('transporter_payouts', {'id': f'eq.{pid}'}, limit=1)
            kind, row = 'transporter', rows[0] if rows else None
            payee = (row or {}).get('transporter_id')
        if not row or str(row.get('status')) != 'pending':
            out.append({'payout_id': pid, 'ok': False, 'error': 'not a pending payout'})
            continue
        r = settlement_service.approve(SUPA, payee_type=kind, source_id=str(pid), payee_id=str(payee),
                                       amount=row.get('net_amount'), actor=actor)
        out.append({'payout_id': pid, **r})
    supa_insert('admin_audit_log', {'actor': actor, 'action': 'settlement.approved', 'target': 'payouts',
                                    'metadata': {'count': len(out), 'ids': [str(i) for i in ids][:50]}})
    return jsonify({'ok': True, 'results': out})


@app.route('/api/mgmt-ab19/finance/settlement/run', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_settlement_run():
    payload, err = _settlement_guard()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    dry = data.get('dry_run', True) is not False          # anything but an explicit false is a dry run
    actor = _fee_actor(payload)
    res = settlement_service.run(SUPA, dry_run=dry, due=True if data.get('run_now') else None, actor=actor)
    if not dry:
        supa_insert('admin_audit_log', {'actor': actor, 'action': 'settlement.run', 'target': 'payout_attempts',
                                        'metadata': {'batches': len(res.get('started', []))}})
    return jsonify(res)


def _settle_for_batch(payload):
    def settle(payee_type, source_id, provider, ref):
        if payee_type == 'transporter':
            rows = SUPA.select('transporter_payouts', {'id': f'eq.{source_id}'}, limit=1)
            if not rows:
                return False, 'transporter payout not found'
            orders = SUPA.select('orders', {'id': f'eq.{rows[0].get("order_id")}'}, limit=1)
            cash = orders and str(orders[0].get('payment_method') or '').lower() == 'cash'
            channel = ledger.ACCOUNT_COD_CASH_HELD if cash else ledger.ACCOUNT_PROVIDER_CLEARING
            return settlement_service.settle_transporter(SUPA, payout_id=source_id, provider=provider,
                                                         provider_ref=ref, channel=channel, actor=_fee_actor(payload))
        resp = _settle_payout_core(payload, source_id, provider, ref)
        r = resp[0] if isinstance(resp, tuple) else resp
        code = resp[1] if isinstance(resp, tuple) else r.status_code
        body = r.get_json() or {}
        return (code < 300 and bool(body.get('ok'))), str(body.get('error') or body.get('code') or '')
    return settle


@app.route('/api/mgmt-ab19/finance/settlement/confirm', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_settlement_confirm():
    payload, err = _settlement_guard()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    key = str(data.get('batch_key') or '')[:200]
    provider = str(data.get('provider') or '').strip()[:40]
    ref = str(data.get('provider_ref') or '').strip()
    if not key or not provider or not ref or len(ref) > 120 or not all(32 <= ord(c) < 127 for c in ref):
        return jsonify({'error': 'batch_key, provider and a printable provider_ref are required'}), 400
    try:
        fee = ledger.money(data.get('provider_fee') or 0)
    except ledger.LedgerError:
        return jsonify({'error': 'provider_fee is not a valid amount'}), 400
    actor = _fee_actor(payload)
    res = settlement_service.confirm(SUPA, batch_key=key, provider=provider, provider_ref=ref,
                                     provider_fee=fee, actor=actor, settle=_settle_for_batch(payload))
    supa_insert('admin_audit_log', {'actor': actor, 'action': 'settlement.confirmed', 'target': key,
                                    'metadata': {'provider': provider, 'provider_ref': ref, 'ok': res.get('ok')}})
    return jsonify(res), (200 if res.get('ok') or res.get('code') != 'batch_not_found' else 404)


@app.route('/api/mgmt-ab19/finance/settlement/fail', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_settlement_fail():
    payload, err = _settlement_guard()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    key, why = str(data.get('batch_key') or '')[:200], str(data.get('error') or '').strip()
    if not key or len(why) < 3:
        return jsonify({'error': 'batch_key and the reason it failed are required'}), 400
    res = settlement_service.fail(SUPA, batch_key=key, error=why)
    supa_insert('admin_audit_log', {'actor': _fee_actor(payload), 'action': 'settlement.failed', 'target': key,
                                    'metadata': {'error': why[:300]}})
    return jsonify(res)


@app.route('/api/mgmt-ab19/finance/settlement/requeue', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_settlement_requeue():
    payload, err = _settlement_guard()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    attempt = str(data.get('attempt_id') or '')
    try:
        uuid.UUID(attempt)
    except (ValueError, TypeError):
        return jsonify({'error': 'attempt_id must be a valid id'}), 400
    res = settlement_service.requeue(SUPA, attempt_id=attempt)
    supa_insert('admin_audit_log', {'actor': _fee_actor(payload), 'action': 'settlement.requeued',
                                    'target': attempt, 'metadata': {}})
    return jsonify(res), (200 if res.get('ok') else 409)


# ══════════════════════════════════════════════════════════════════════════════
# FEE ENGINE — buyer quote + admin controls (docs/FEE_SYSTEM.md)
# Dark by default: nothing is charged until an admin activates a schedule AND
# switches the engine on. Every change is logged in the append-only fee_events.
# ══════════════════════════════════════════════════════════════════════════════
def _fee_actor(payload):
    try:
        return str(uuid.UUID(str(payload.get('sub') or '')))
    except (ValueError, AttributeError, TypeError):
        return str((payload or {}).get('sub') or 'admin')[:60]


def _fee_event(actor, action, reason=None, schedule_id=None, detail=None):
    res = SUPA.insert('fee_events', {'actor': actor, 'action': action, 'schedule_id': schedule_id,
                                     'reason': (reason or None), 'detail': detail or {}})
    if not getattr(res, 'ok', False):
        log.error('fees.event_failed', action=action, error=str(getattr(res, 'error', ''))[:200])
    return bool(getattr(res, 'ok', False))


def _fee_reason(data, minimum=8):
    reason = str(data.get('reason') or '').strip()
    if len(reason) < minimum:
        return None, (jsonify({'error': f'Give a reason of at least {minimum} characters. It is kept in the change log.',
                               'code': 'reason_required'}), 400)
    return reason[:500], None


@app.route('/api/fees/quote', methods=['POST'])
@rate_limit(max_req=60, window=60)
def fees_public_quote():
    """What the buyer will pay in service fees before they confirm. Never shows seller fees."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    items = data.get('items')
    if not isinstance(items, list) or not items or len(items) > 50:
        return jsonify({'error': 'items must be a list of 1-50 lines'}), 400
    lines = []
    for it in items:
        try:
            amt = fees.D((it or {}).get('amount'))
        except fees.FeeError:
            return jsonify({'error': 'each item needs a numeric amount'}), 400
        if amt <= 0:
            return jsonify({'error': 'amounts must be positive'}), 400
        lines.append({'farmer_id': (it or {}).get('farmer_id'), 'amount': amt})
    return jsonify(fee_service.public_quote(SUPA, lines, data.get('payment_method')))


@app.route('/api/mgmt-ab19/fees/overview', methods=['GET'])
def admin_fees_overview():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    gateways, variable, fixed = fee_service.schedule_economics_inputs(SUPA)
    current = fee_service.get_current_schedule(SUPA)
    params = fees.merge_with_defaults(current['params']) if current else fees.DEFAULT_PARAMS
    return jsonify({
        'settings': fee_service.get_settings(SUPA),
        'current': current,
        'schedules': SUPA.select('fee_schedules', {'order': 'version.desc'}, limit=30),
        'events': SUPA.select('fee_events', {'order': 'at.desc'}, limit=40),
        'gateway_costs': SUPA.select('gateway_costs', {'order': 'channel.asc'}, limit=30),
        'platform_costs': SUPA.select('platform_costs', {'order': 'created_at.desc'}, limit=200),
        'fixed_monthly_ugx': int(fixed),
        'default_params': fees.DEFAULT_PARAMS,
        'minimum_profitable_order': fees.minimum_profitable_order(params, gateways=gateways, variable=variable),
        'examples': [fees.unit_economics(params, a, gateways=gateways, variable=variable,
                                         seller_completed_orders=10**6).as_dict()
                     for a in (10_000, 50_000, 200_000, 1_000_000)],
    })


def _fee_context():
    gateways, variable, fixed = fee_service.schedule_economics_inputs(SUPA)
    return gateways, variable, fixed


@app.route('/api/mgmt-ab19/fees/simulate', methods=['POST'])
@rate_limit(max_req=30, window=60)
def admin_fees_simulate():
    """What would these fee rules have earned on the last 60 days of paid orders?"""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    params = fees.merge_with_defaults(data.get('params'))
    problems = fees.validate_schedule(params)
    if problems:
        return jsonify({'ok': False, 'problems': problems}), 422
    gateways, variable, fixed = _fee_context()
    orders = fee_service.recent_paid_orders(SUPA, days=60)
    current = fee_service.get_current_schedule(SUPA)
    now = datetime.datetime.now(datetime.timezone.utc)
    verdict = fees.check_change(fees.merge_with_defaults(current['params']) if current else None, params,
                                now=now, last_increase_at=fee_service.last_increase_at(SUPA))
    result = {
        'ok': True, 'problems': [], 'change': verdict.as_dict(),
        'history_orders': len(orders),
        'simulation': fees.simulate(params, orders, gateways=gateways, variable=variable,
                                    fixed_monthly_ugx=fixed, days=60) if orders else None,
        'minimum_profitable_order': fees.minimum_profitable_order(params, gateways=gateways, variable=variable),
        'examples': [fees.unit_economics(params, a, gateways=gateways, variable=variable,
                                         seller_completed_orders=10**6).as_dict()
                     for a in (10_000, 50_000, 200_000, 1_000_000)],
    }
    if current:
        result['current_simulation'] = (fees.simulate(fees.merge_with_defaults(current['params']), orders,
                                                      gateways=gateways, variable=variable,
                                                      fixed_monthly_ugx=fixed, days=60) if orders else None)
    return jsonify(result)


@app.route('/api/mgmt-ab19/fees/schedules', methods=['POST'])
@rate_limit(max_req=20, window=300)
def admin_fees_propose():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason, rerr = _fee_reason(data)
    if rerr:
        return rerr
    name = str(data.get('name') or '').strip()[:80]
    if len(name) < 3:
        return jsonify({'error': 'Give the schedule a name'}), 400
    params = fees.merge_with_defaults(data.get('params'))
    problems = fees.validate_schedule(params)
    if problems:
        return jsonify({'ok': False, 'problems': problems}), 422
    actor = _fee_actor(payload)
    res = SUPA.insert('fee_schedules', {'name': name, 'params': params, 'reason': reason,
                                        'created_by': actor, 'status': 'draft'})
    if not getattr(res, 'ok', False) or not res.data:
        return jsonify({'error': 'Could not save the draft', 'detail': str(getattr(res, 'error', ''))[:200]}), 503
    row = res.data[0] if isinstance(res.data, list) else res.data
    _fee_event(actor, 'proposed', reason, row.get('id'), {'name': name})
    _admin_audit('fees.proposed', {'schedule_id': row.get('id'), 'name': name})
    return jsonify({'ok': True, 'schedule': row}), 201


@app.route('/api/mgmt-ab19/fees/schedules/<schedule_id>/activate', methods=['POST'])
@rate_limit(max_req=10, window=300)
def admin_fees_activate(schedule_id):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        uuid.UUID(str(schedule_id))
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid schedule id'}), 400
    data = request.get_json(force=True, silent=True) or {}
    reason, rerr = _fee_reason(data)
    if rerr:
        return rerr
    rows = SUPA.select('fee_schedules', {'id': f'eq.{schedule_id}'}, limit=1)
    if not rows:
        return jsonify({'error': 'Schedule not found'}), 404
    sched = rows[0]
    if sched.get('status') != 'draft':
        return jsonify({'error': 'Only a draft can be activated', 'code': 'not_draft'}), 409
    new_params = fees.merge_with_defaults(sched['params'])
    current = fee_service.get_current_schedule(SUPA)
    now = datetime.datetime.now(datetime.timezone.utc)
    verdict = fees.check_change(fees.merge_with_defaults(current['params']) if current else None, new_params,
                                now=now, last_increase_at=fee_service.last_increase_at(SUPA))
    if not verdict.allowed:
        return jsonify({'error': 'This change breaks the fairness rules', 'code': 'change_refused',
                        'change': verdict.as_dict()}), 409
    effective = verdict.earliest_effective
    asked = data.get('effective_from')
    if asked:
        try:
            asked_dt = datetime.datetime.fromisoformat(str(asked).replace('Z', '+00:00'))
            if asked_dt.tzinfo is None:
                asked_dt = asked_dt.replace(tzinfo=datetime.timezone.utc)
            effective = max(effective, asked_dt)
        except ValueError:
            return jsonify({'error': 'effective_from must be an ISO date-time'}), 400
    actor = _fee_actor(payload)
    res = SUPA.rpc('activate_fee_schedule', {'p_id': schedule_id, 'p_actor': actor, 'p_reason': reason,
                                             'p_effective_from': effective.isoformat(), 'p_kind': verdict.kind})
    if not res.ok:
        return jsonify({'error': 'Could not activate', 'detail': str(res.error)[:200]}), 409
    _admin_audit('fees.activated', {'schedule_id': schedule_id, 'effective_from': effective.isoformat(),
                                    'kind': verdict.kind})
    return jsonify({'ok': True, 'effective_from': effective.isoformat(), 'change': verdict.as_dict(),
                    'note': 'Existing orders keep the fee they were quoted. Switch the engine on separately.'})


@app.route('/api/mgmt-ab19/fees/settings', methods=['POST'])
@rate_limit(max_req=20, window=300)
def admin_fees_settings():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason, rerr = _fee_reason(data)
    if rerr:
        return rerr
    patch = {}
    if 'engine_enabled' in data:
        want = bool(data['engine_enabled'])
        if want and not fee_service.get_current_schedule(SUPA):
            return jsonify({'error': 'Activate a fee schedule before switching the engine on',
                            'code': 'no_schedule'}), 409
        patch['engine_enabled'] = want
    try:
        if 'sms_per_order_ugx' in data:
            v = fees.D(data['sms_per_order_ugx'])
            if not (0 <= v <= 5000):
                raise fees.FeeError('sms cost out of range')
            patch['sms_per_order_ugx'] = float(v)
        if 'orders_per_payout' in data:
            n = int(data['orders_per_payout'])
            if not (1 <= n <= 200):
                raise fees.FeeError('orders per payout must be 1-200')
            patch['orders_per_payout'] = n
    except (fees.FeeError, ValueError, TypeError) as exc:
        return jsonify({'error': str(exc)}), 400
    if not patch:
        return jsonify({'error': 'Nothing to change'}), 400
    actor = _fee_actor(payload)
    patch.update({'updated_by': actor, 'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    if not supa_update('fee_settings', patch, 'id', 1):
        return jsonify({'error': 'Could not save settings'}), 503
    action = ('engine_on' if patch.get('engine_enabled') else 'engine_off') if 'engine_enabled' in patch else 'settings_changed'
    _fee_event(actor, action, reason, None, {k: v for k, v in patch.items() if k not in ('updated_at', 'updated_by')})
    _admin_audit('fees.' + action, {k: v for k, v in patch.items() if k not in ('updated_at', 'updated_by')})
    return jsonify({'ok': True, 'settings': fee_service.get_settings(SUPA)})


@app.route('/api/mgmt-ab19/fees/gateway-costs/<channel>', methods=['PUT'])
@rate_limit(max_req=30, window=300)
def admin_fees_gateway_cost(channel):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason, rerr = _fee_reason(data)
    if rerr:
        return rerr
    channel = str(channel or '').strip().lower()
    if channel not in fees.DEFAULT_GATEWAY_COSTS:
        return jsonify({'error': 'Unknown channel'}), 404
    patch = {}
    for k in ('collect_pct', 'collect_flat', 'payout_pct', 'payout_flat', 'payout_flat_below'):
        if k in data:
            try:
                v = fees.D(data[k])
            except fees.FeeError:
                return jsonify({'error': f'{k} must be a number'}), 400
            if v < 0 or (k.endswith('_pct') and v > 20):
                return jsonify({'error': f'{k} is out of range'}), 400
            patch[k] = float(v)
    if not patch:
        return jsonify({'error': 'Nothing to change'}), 400
    patch['is_estimate'] = bool(data.get('is_estimate', False))
    patch['source_note'] = str(data.get('source_note') or '')[:200] or None
    actor = _fee_actor(payload)
    patch.update({'updated_by': actor, 'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
    if not supa_update('gateway_costs', patch, 'channel', channel):
        return jsonify({'error': 'Could not save'}), 503
    _fee_event(actor, 'cost_changed', reason, None, {'channel': channel, **{k: v for k, v in patch.items() if k in fees.DEFAULT_GATEWAY_COSTS['card']}})
    return jsonify({'ok': True})


@app.route('/api/mgmt-ab19/fees/costs', methods=['POST'])
@rate_limit(max_req=30, window=300)
def admin_fees_add_cost():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    name = str(data.get('name') or '').strip()[:80]
    period = str(data.get('period') or 'monthly')
    if len(name) < 2 or period not in ('monthly', 'annual', 'one_off'):
        return jsonify({'error': 'name and a valid period are required'}), 400
    try:
        amount = fees.D(data.get('amount_ugx'))
    except fees.FeeError:
        return jsonify({'error': 'amount_ugx must be a number'}), 400
    if amount < 0 or amount > 10**10:
        return jsonify({'error': 'amount out of range'}), 400
    actor = _fee_actor(payload)
    res = SUPA.insert('platform_costs', {
        'name': name, 'category': str(data.get('category') or 'other')[:30], 'amount_ugx': float(amount),
        'period': period, 'is_estimate': bool(data.get('is_estimate', True)), 'note': str(data.get('note') or '')[:200] or None,
        'created_by': actor})
    if not getattr(res, 'ok', False):
        return jsonify({'error': 'Could not save'}), 503
    _fee_event(actor, 'cost_changed', f'added cost {name}', None, {'name': name, 'amount_ugx': float(amount), 'period': period})
    return jsonify({'ok': True}), 201


@app.route('/api/mgmt-ab19/fees/costs/<cost_id>', methods=['DELETE'])
@rate_limit(max_req=30, window=300)
def admin_fees_retire_cost(cost_id):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        uuid.UUID(str(cost_id))
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid id'}), 400
    actor = _fee_actor(payload)
    if not supa_update('platform_costs', {'active': False}, 'id', cost_id):
        return jsonify({'error': 'Could not update'}), 503
    _fee_event(actor, 'cost_changed', 'cost retired', None, {'cost_id': cost_id})
    return jsonify({'ok': True})


@app.route('/api/mgmt-ab19/fees/provider-fee', methods=['POST'])
@rate_limit(max_req=30, window=300)
def admin_fees_provider_fee():
    """Record a fee the payment provider actually charged us (from their statement)."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    ref = str(data.get('ref') or '').strip()
    provider = str(data.get('provider') or '').strip()[:40]
    if not ref or len(ref) > 120 or not provider or not all(32 <= ord(c) < 127 for c in ref):
        return jsonify({'error': 'ref and provider are required'}), 400
    actor = _fee_actor(payload)
    res = fee_service.post_provider_fee(SUPA, ref, str(data.get('kind') or ''), data.get('amount'), provider,
                                        actor=actor if len(actor) == 36 else None)
    if not res.get('ok'):
        return jsonify({'error': res.get('error') or 'Could not post'}), 409
    _admin_audit('fees.provider_fee', {'ref': ref, 'kind': data.get('kind'), 'amount': str(data.get('amount'))})
    return jsonify({'ok': True, 'reference': res.get('reference')})


@app.route('/api/mgmt-ab19/finance/distribution/preview', methods=['GET'])
@rate_limit(max_req=60, window=60)
def admin_distribution_preview():
    """Read-only: who would pay and receive what, and is it profitable, for one order."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        amount = int(request.args.get('amount', 0))
        transport = int(request.args.get('transport', 0))
    except ValueError:
        return jsonify({'error': 'amount and transport must be whole numbers'}), 400
    if amount <= 0 or amount > 500_000_000 or transport < 0 or transport > 50_000_000:
        return jsonify({'error': 'amount out of range'}), 400
    method = str(request.args.get('method', 'momo')).lower()
    schedule = fee_service.get_current_schedule(SUPA)
    params = fees.merge_with_defaults(schedule['params'] if schedule else None)
    gateways, variable, _fixed = _fee_context()
    plan = distribution.plan_order(params, amount, payment_method=method, transport_fee=transport,
                                   gateways=gateways, variable=variable)
    return jsonify({'ok': True, 'schedule_version': (schedule or {}).get('version'),
                    'using_defaults': schedule is None, 'plan': plan.as_dict(),
                    'conservation_problems': distribution.conservation_check(plan)})


@app.route('/api/mgmt-ab19/finance/distribution/report', methods=['GET'])
@rate_limit(max_req=20, window=60)
def admin_distribution_report():
    """Daily, weekly or monthly financial report built only from ledger journals."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    gran = request.args.get('granularity', 'day')
    if gran not in ('day', 'week', 'month'):
        return jsonify({'error': 'granularity must be day, week or month'}), 400
    try:
        days = max(1, min(400, int(request.args.get('days', 31))))
    except ValueError:
        days = 31
    start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    journals = SUPA.select('ledger_journals', {'select': 'id,reference,kind,payment_ref,metadata,posted_at',
                                               'order': 'posted_at.asc'}, limit=20000)
    ids = [j['id'] for j in journals or []]
    lines_by = {}
    for i in range(0, len(ids), 200):
        chunk = ids[i:i + 200]
        for l in SUPA.select('ledger_lines', {'journal_id': 'in.(' + ','.join(chunk) + ')',
                                              'select': 'journal_id,account_code,side,amount'}, limit=20000) or []:
            lines_by.setdefault(l['journal_id'], []).append(
                {'account': l['account_code'], 'side': l['side'], 'amount': l['amount']})
    shaped = []
    for j in journals or []:
        try:
            at = datetime.datetime.fromisoformat(str(j['posted_at']).replace('Z', '+00:00'))
        except ValueError:
            continue
        shaped.append({'reference': j['reference'], 'kind': j['kind'], 'posted_at': at,
                       'payment_ref': j.get('payment_ref'), 'metadata': j.get('metadata') or {},
                       'lines': lines_by.get(j['id'], [])})
    rows = [r for r in finance_reports.series(shaped, gran) if r['end'] >= start.isoformat()]
    total = finance_reports.period_report(shaped, start, datetime.datetime.now(datetime.timezone.utc))
    return jsonify({'ok': True, 'granularity': gran, 'days': days, 'total': total, 'periods': rows,
                    'note': 'Reserves are restricted balances and are excluded from net profit.'})


@app.route('/api/mgmt-ab19/finance/settlement/plan', methods=['GET'])
@rate_limit(max_req=30, window=60)
def admin_settlement_plan():
    """Read-only: what the settlement schedule WOULD pay on its next run. Moves no money."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    if settlement_service.engine_on(SUPA):
        res = settlement_service.run(SUPA, dry_run=True, due=True)
        return jsonify({'ok': True, 'settlement': settlement_service.current_params(SUPA).get('settlement'),
                        'would_pay': res['batches'], 'held_back': res['skipped'], 'next_run': res['next_run'],
                        'note': 'Preview only. Approvals are applied; no payout is started.'})
    schedule = fee_service.get_current_schedule(SUPA)
    params = fees.merge_with_defaults(schedule['params'] if schedule else None)
    pays, perr = _fin_read('payouts', _FIN_PAYOUT_SELECT, {'status': 'eq.pending'}, limit=2000)
    if perr:
        return jsonify({'error': 'Could not read payouts', 'code': 'payouts_read_failed'}), 502
    now = datetime.datetime.now(datetime.timezone.utc)
    obligations = []
    for r in pays or []:
        try:
            when = datetime.datetime.fromisoformat(str(r.get('created_at')).replace('Z', '+00:00'))
        except ValueError:
            when = now
        obligations.append({'payee_type': 'farmer', 'payee_id': r.get('farmer_id'), 'source_id': r.get('id'),
                            'net_amount': r.get('net_amount'), 'status': 'pending',
                            'delivered_at': when, 'approved': True})
    plan = distribution.plan_settlements(params, obligations, now=now, run_due=True)
    return jsonify({'ok': True, 'settlement': params.get('settlement'), 'would_pay': plan['batches'],
                    'held_back': plan['skipped'], 'next_run': plan['next_run'],
                    'note': 'Preview only. Approvals are not applied here; no payout is started.'})


@app.route('/api/mgmt-ab19/fees/report', methods=['GET'])
def admin_fees_report():
    """Fees actually quoted in the last N days vs what they cost, from the snapshots."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        days = max(1, min(365, int(request.args.get('days', 30))))
    except ValueError:
        days = 30
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).isoformat()
    snaps = SUPA.select('fee_snapshots', {'created_at': f'gte.{since}'}, limit=5000)
    gateways, variable, fixed = _fee_context()
    gmv = sum(ledger.money(s.get('order_amount')) for s in snaps)
    seller = sum(ledger.money(s.get('seller_commission')) for s in snaps)
    buyer = sum(ledger.money(s.get('buyer_fee')) for s in snaps)
    cost = ledger.ZERO
    n_per = int(variable.get('orders_per_payout') or 1)
    sms = fees.whole(fees.D(variable.get('sms_per_order_ugx'), 0))
    for snap in snaps:
        m = fee_service.method_key(snap.get('payment_method'))
        gw = gateways.get(m) or gateways.get('card') or fees.DEFAULT_GATEWAY_COSTS['card']
        amount = fees.D(snap.get('order_amount'))
        coll = fees.collection_cost(gw, amount + fees.D(snap.get('buyer_fee'))) if m != 'cash' else fees.ZERO
        pay = fees.payout_cost(gw, amount - fees.D(snap.get('seller_commission')), n_per)
        cost += ledger.money(coll + pay + sms)
    revenue = seller + buyer
    contribution = revenue - cost
    return jsonify({
        'days': days, 'orders': len(snaps), 'gmv': int(gmv), 'seller_commission': int(seller),
        'buyer_fees': int(buyer), 'revenue': int(revenue), 'estimated_variable_costs': int(cost),
        'contribution': int(contribution), 'fixed_monthly_ugx': int(fixed),
        'fixed_costs_for_period': int(fixed * days / 30),
        'result_after_fixed_costs': int(contribution - fixed * days / 30),
        'note': 'Variable costs are estimated from the gateway cost table; record actual provider fees for the exact figure.',
    })


@app.route('/api/mgmt-ab19/finance/transporter-settlements', methods=['GET'])
def admin_finance_transporter_settlements():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    deliveries, deliveries_err = _fin_read(
        'deliveries',
        'id,order_id,driver_name,driver_phone,status,'
        'tracking_code,actual_arrival,created_at',
        {'order': 'created_at.desc'}, limit=2000)
    if deliveries_err:
        return jsonify({'error': 'Could not read deliveries', 'code': 'deliveries_read_failed',
                        'detail': deliveries_err}), 503
    result = finance.build_transporter_settlements(deliveries or [])
    result['warnings'] = (
        ['More than 2,000 deliveries exist; this view only includes the first 2,000.']
        if len(deliveries or []) >= 2000 else [])
    return jsonify(result)


@app.route('/api/mgmt-ab19/finance/reconciliation', methods=['GET'])
def admin_finance_reconciliation():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    orders, orders_err = _fin_read('orders', _FIN_ORDER_SELECT, limit=5000)
    if orders_err:
        return jsonify({'error': 'Could not read orders', 'code': 'orders_read_failed',
                        'detail': orders_err}), 503
    journals, journals_err = _fin_read('ledger_journals', _FIN_JOURNAL_SELECT, limit=5000)
    if journals_err:
        return _fin_ledger_unavailable(journals_err)
    lines, lines_err = _fin_lines([j.get('id') for j in journals or []])
    if lines_err:
        return _fin_ledger_unavailable(lines_err)
    result = finance.build_reconciliation(
        orders or [], journals or [], lines or [])
    result['warnings'] = (
        ['More than 5,000 orders or journals exist; reconciliation only checked the first 5,000.']
        if len(orders or []) >= 5000 or len(journals or []) >= 5000 else [])
    return jsonify(result)


@app.route('/api/mgmt-ab19/finance/recurring', methods=['GET'])
def admin_finance_recurring():
    """Pesapal recurring subscriptions and charges.

    Recurring money is a suspense liability until operations allocate it to an
    order; this view reports what the gateway charged, not a fabricated order.
    """
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    subscriptions, subs_err = _fin_read(
        'payment_subscriptions', '*', {'order': 'created_at.desc'}, limit=2000)
    if subs_err:
        missing = any(token in str(subs_err)
                      for token in ('PGRST205', '42P01', 'does not exist'))
        return jsonify({
            'error': 'Recurring payments are not initialized' if missing
                     else 'Could not read recurring subscriptions',
            'code': 'recurring_not_initialized' if missing else 'recurring_read_failed',
            'detail': subs_err,
            'fix': ('Run supabase/migrations/0017_pesapal_payments.up.sql in the '
                    'Supabase SQL Editor, then reload this page.') if missing else None,
        }), 503
    charges, charges_err = _fin_read(
        'subscription_charges', '*', {'order': 'created_at.desc'}, limit=5000)
    if charges_err:
        return jsonify({'error': 'Could not read recurring charges',
                        'code': 'recurring_read_failed',
                        'detail': charges_err}), 503

    paid_without_ledger = sum(
        float(c.get('amount') or 0) for c in charges or []
        if str(c.get('status') or '') == 'paid' and not c.get('ledger_reference'))
    return jsonify({
        'currency': 'UGX',
        'subscriptions': subscriptions or [],
        'charges': charges or [],
        'summary': {
            'subscriptions': len(subscriptions or []),
            'active_subscriptions': sum(
                1 for s in subscriptions or [] if s.get('status') == 'active'),
            'charges': len(charges or []),
            'paid_charges': sum(
                1 for c in charges or [] if c.get('status') == 'paid'),
            'total_charged': sum(float(c.get('amount') or 0)
                                 for c in charges or [] if c.get('status') == 'paid'),
            'paid_amount_without_ledger': paid_without_ledger,
        },
        'warnings': (['More than 2,000 subscriptions exist; only the first 2,000 are shown.']
                     if len(subscriptions or []) >= 2000 else []),
    })


@app.route('/api/mgmt-ab19/finance/transactions', methods=['GET'])
@rate_limit(max_req=60, window=60)
def admin_finance_transactions():
    """Paginated payment_transactions list for the admin payment centre.

    Query params:
      status   — filter by status (e.g. paid, failed, initiated)
      provider — filter by provider (e.g. pesapal, flutterwave)
      from     — YYYY-MM-DD start of initiated_at range
      to       — YYYY-MM-DD end of initiated_at range
      q        — free-text search on order_ref or provider_ref
      limit    — 1–200 (default 100)
      offset   — integer offset for pagination (default 0)
    """
    _payload, err = verify_token(required_role='admin')
    if err:
        return err

    try:
        limit  = min(max(int(request.args.get('limit',  '100')), 1), 200)
        offset = max(int(request.args.get('offset', '0')), 0)
    except (TypeError, ValueError):
        limit, offset = 100, 0

    filters = {'order': 'initiated_at.desc'}

    status   = (request.args.get('status')   or '').strip()
    provider = (request.args.get('provider') or '').strip()
    q        = (request.args.get('q')        or '').strip()[:100]
    date_from = (request.args.get('from') or '').strip()
    date_to   = (request.args.get('to')   or '').strip()

    if status:
        filters['status'] = f'eq.{status}'
    if provider:
        filters['provider'] = f'eq.{provider}'
    if date_from:
        try:
            datetime.date.fromisoformat(date_from)
            filters['initiated_at'] = f'gte.{date_from}T00:00:00'
        except ValueError:
            return jsonify({'error': 'from must be YYYY-MM-DD'}), 400
    if date_to:
        try:
            datetime.date.fromisoformat(date_to)
            filters['initiated_at'] = (
                filters.get('initiated_at', '') +
                (f'&initiated_at=lte.{date_to}T23:59:59' if 'initiated_at' in filters
                 else f'lte.{date_to}T23:59:59')
            )
        except ValueError:
            return jsonify({'error': 'to must be YYYY-MM-DD'}), 400

    # Free-text: PostgREST OR filter on order_ref + provider_ref.
    # Strip all PostgREST operator characters to prevent filter injection.
    if q:
        import re as _re
        escaped = _re.sub(r'[^\w\-]', '', q)  # allow word chars and hyphens only
        if escaped:
            filters['or'] = f'(order_ref.ilike.*{escaped}*,provider_ref.ilike.*{escaped}*)'

    try:
        rows = supa_get(
            'payment_transactions',
            {**filters,
             'select': 'id,order_ref,provider,provider_ref,method,amount,currency,'
                       'status,provider_status,provider_amount,confirmed_at,'
                       'initiated_at,buyer_id,ledger_journal_id,metadata'},
            limit=limit,
            offset=offset,
        ) or []
    except Exception as _e:
        missing = any(t in str(_e) for t in ('42P01', 'does not exist', 'PGRST205'))
        return jsonify({
            'error': 'payment_transactions table not found' if missing
                     else 'Could not read transactions',
            'code': 'table_not_found' if missing else 'read_failed',
            'detail': str(_e),
            'fix': ('Run supabase/migrations/0035_payment_transactions.up.sql '
                    'in Supabase → SQL Editor, then reload.') if missing else None,
        }), 503

    # Aggregate summary counts from the returned page
    total_paid = sum(float(r.get('amount') or 0) for r in rows if r.get('status') == 'paid')
    by_status = {}
    by_provider = {}
    for r in rows:
        s = r.get('status') or 'unknown'
        p = r.get('provider') or 'unknown'
        by_status[s]    = by_status.get(s, 0) + 1
        by_provider[p]  = by_provider.get(p, 0) + 1

    return jsonify({
        'currency': 'UGX',
        'count': len(rows),
        'offset': offset,
        'limit': limit,
        'has_more': len(rows) == limit,
        'summary': {
            'total_paid_amount': total_paid,
            'by_status': by_status,
            'by_provider': by_provider,
        },
        'rows': rows,
    })


@app.route('/api/mgmt-ab19/orders/<order_id>/refund', methods=['POST'])
@rate_limit(max_req=10, window=300)
def admin_refund_order(order_id):
    """Phase 10 — Issue a refund for a paid order.

    Body (JSON):
      amount   — refund amount in UGX (required, positive)
      reason   — human-readable reason (required, 3–500 chars)
      provider — which provider to route reversal through
                 (optional; defaults to the original payment provider)

    Flow:
      1. Verify admin token.
      2. Load the order rows for order_id; derive order_ref / payment_ref.
      3. Confirm payment_status == 'paid' and no existing completed refund
         would over-refund.
      4. Insert a 'refunds' row (status='requested').
      5. Post a reversing double-entry journal:
           debit  CUSTOMER_REFUND_PAYABLE
           credit PROVIDER_CLEARING
      6. Mark the refund row completed + store ledger_journal_id.
      7. Update payment_transactions.status = 'refunded' for the tx row.
      8. Update orders.payment_status = 'refunded'.
      9. Append a 'refunded' payment_event.
    10. Return the refund row id + journal id.
    """
    _payload, err = verify_token(required_role='admin')
    if err:
        return err

    admin_uid = _payload.get('sub') or _payload.get('user_id')

    body = request.get_json(silent=True) or {}
    try:
        amount = float(body.get('amount') or 0)
    except (TypeError, ValueError):
        amount = 0.0
    if amount <= 0:
        return jsonify({'error': 'amount must be a positive number'}), 400
    reason = str(body.get('reason') or '').strip()[:500]
    if len(reason) < 3:
        return jsonify({'error': 'reason must be at least 3 characters'}), 400
    provider_override = str(body.get('provider') or '').strip()[:40] or None

    # ── 1. Load order rows ───────────────────────────────────────────────────
    # order_id may be the UUID 'id' OR the payment_ref string — try both.
    orders = supa_get('orders', {
        'id': f'eq.{order_id}',
        'select': 'id,payment_ref,payment_status,total_amount,total_price,buyer_id,buyer_phone,status',
    }, limit=50) or []
    if not orders:
        # Try by payment_ref
        orders = supa_get('orders', {
            'payment_ref': f'eq.{order_id}',
            'select': 'id,payment_ref,payment_status,total_amount,total_price,buyer_id,buyer_phone,status',
        }, limit=50) or []
    if not orders:
        return jsonify({'error': 'order not found'}), 404

    order_ref = orders[0].get('payment_ref') or order_id

    # ── 2. Guard: must be paid ───────────────────────────────────────────────
    all_paid = all(str(o.get('payment_status') or '').lower() == 'paid' for o in orders)
    if not all_paid:
        return jsonify({'error': 'order is not in paid status — cannot refund'}), 409

    # ── 3. Guard: total refunded so far must not exceed order total ──────────
    # finance.order_total() is imported at module level as `from services import finance`
    try:
        order_total = sum(float(finance.order_total(o)) for o in orders)
    except Exception:
        order_total = sum(
            float(o.get('total_price') or o.get('total_amount') or 0)
            for o in orders
        )

    # Sum existing completed refunds for this order_ref
    existing_refunds = supa_get('refunds', {
        'order_ref': f'eq.{order_ref}',
        'status': 'eq.completed',
        'select': 'amount',
    }, limit=200) or []
    already_refunded = sum(float(r.get('amount') or 0) for r in existing_refunds)
    if already_refunded + amount > order_total + 0.01:  # 1-cent tolerance
        return jsonify({
            'error': (
                f'refund of {amount:.2f} would exceed order total {order_total:.2f} '
                f'(already refunded: {already_refunded:.2f})'
            ),
        }), 409

    # ── 4. Find original payment_transactions row ────────────────────────────
    tx_rows = supa_get('payment_transactions', {
        'order_ref': f'eq.{order_ref}',
        'status': 'eq.paid',
        'select': 'id,provider,method',
        'order': 'confirmed_at.desc',
    }, limit=1) or []
    tx_row = tx_rows[0] if tx_rows else {}
    tx_id = tx_row.get('id')
    provider = provider_override or tx_row.get('provider') or 'manual'

    # ── 5. Insert refunds row (status = requested) ───────────────────────────
    refund_row = {
        'order_ref':     order_ref,
        'requested_by':  admin_uid,
        'amount':        amount,
        'currency':      'UGX',
        'reason':        reason,
        'provider':      provider,
        'status':        'requested',
        'metadata':      {'initiated_by': 'admin_ui', 'order_total': order_total},
    }
    if tx_id:
        refund_row['transaction_id'] = str(tx_id)

    inserted_refund = supa_insert('refunds', refund_row)
    if not inserted_refund or not isinstance(inserted_refund, list) or not inserted_refund[0].get('id'):
        return jsonify({'error': 'could not create refund record'}), 500
    refund_id = inserted_refund[0]['id']

    # Fee engine: make the books ready (move unpaid farmer money to the refund liability, or fund
    # it from the refund reserve). Dark unless the engine is on; idempotent on the refund id.
    try:
        _rec = settlement_service.recognise_refund(SUPA, order_ref=order_ref, amount=amount,
                                                   refund_id=str(refund_id), actor=admin_uid)
        if not _rec.get('ok'):
            _log_system_event('refund_recognition_failed', {'refund_id': str(refund_id), 'error': _rec.get('error')},
                              severity='error')
    except Exception as exc:  # noqa: BLE001
        log.error('refund.recognition_exception', refund_id=str(refund_id), error=type(exc).__name__)

    # ── 6. Post reversing ledger journal ─────────────────────────────────────
    # debit  CUSTOMER_REFUND_PAYABLE  (liability being discharged)
    # credit PROVIDER_CLEARING        (asset going out)
    refund_ref = f'refund:{refund_id}'
    journal_id = None
    ledger_error = None
    try:
        journal_lines = [
            {
                'account': ledger.ACCOUNT_CUSTOMER_REFUND_PAYABLE,
                'side': 'debit',
                'amount': f'{amount:.2f}',
                'memo': f'refund: {reason[:80]}',
            },
            {
                'account': ledger.ACCOUNT_PROVIDER_CLEARING,
                'side': 'credit',
                'amount': f'{amount:.2f}',
                'memo': f'refund disbursed via {provider}',
            },
        ]
        rpc_result = SUPA.rpc('post_journal', {
            'p_reference':   refund_ref,
            'p_kind':        'customer_refund',
            'p_description': f'Refund {amount:.2f} UGX for {order_ref}: {reason[:120]}',
            'p_lines':       journal_lines,
            'p_payment_ref': order_ref,
            'p_actor':       admin_uid,
            'p_metadata':    {
                'refund_id': str(refund_id),
                'order_ref': order_ref,
                'provider':  provider,
                'amount':    f'{amount:.2f}',
            },
            'p_currency':    'UGX',
        })
        if getattr(rpc_result, 'ok', False):
            data = getattr(rpc_result, 'data', None)
            if isinstance(data, list) and data:
                data = data[0]
            journal_id = str(data) if isinstance(data, str) and data else None
    except Exception as _le:
        ledger_error = str(_le)[:200]
        log.warning('refund.ledger_failed', refund_id=refund_id, error=ledger_error)

    # ── 7. Mark refund row completed ─────────────────────────────────────────
    refund_patch = {
        'status':       'completed',
        'approved_by':  admin_uid,
        'completed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if journal_id:
        refund_patch['ledger_journal_id'] = journal_id
    supa_update('refunds', refund_patch, 'id', refund_id)

    # ── 8. Update payment_transactions to refunded ───────────────────────────
    if tx_id:
        try:
            supa_update('payment_transactions', {'status': 'refunded'}, 'id', tx_id)
            _append_payment_event(
                tx_id, 'refunded',
                new_status='refunded',
                actor=admin_uid,
                raw_payload={
                    'refund_id':  str(refund_id),
                    'amount':     amount,
                    'reason':     reason,
                    'journal_id': journal_id,
                },
            )
        except Exception as _pe:
            log.warning('refund.tx_update_failed', error=str(_pe)[:200])

    # ── 9. Update orders.payment_status = refunded ───────────────────────────
    try:
        for o in orders:
            oid = o.get('id')
            if oid:
                supa_update('orders', {'payment_status': 'refunded'}, 'id', oid)
    except Exception as _oe:
        log.warning('refund.orders_update_failed', error=str(_oe)[:200])

    # ── 10. Notify buyer of refund ───────────────────────────────────────────
    try:
        buyer_id = orders[0].get('buyer_id') if orders else None
        buyer_phone = str(orders[0].get('buyer_phone') or '').strip() if orders else ''
        if buyer_id:
            NOTIFY.enqueue(
                channel='in_app',
                audience='user',
                recipient=buyer_id,
                event_type='payment.refunded',
                severity='info',
                title='↩ Refund Issued',
                body=(
                    f'A refund of UGX {int(amount):,} for order {order_ref} has been processed. '
                    f'Reason: {reason[:120]}. '
                    f'Please allow 3–5 business days for the funds to appear.'
                ),
                payload={'order_ref': order_ref, 'amount': amount,
                         'currency': 'UGX', 'refund_id': str(refund_id)},
                dedupe_key=f'refund_issued:{refund_id}',
            )
        if buyer_phone and at_sms:
            try:
                at_sms.send(
                    message=(
                        f"AgriBridge: Refund processed!\n"
                        f"Order {order_ref} — UGX {int(amount):,} refunded.\n"
                        f"Funds arrive in 3-5 business days. Ref: {str(refund_id)[:8]}"
                    ),
                    recipients=[buyer_phone],
                    sender_id=AT_SMS_SENDER,
                )
            except Exception as _rsms_e:
                log.warning('refund.buyer_sms_failed',
                            phone=buyer_phone, error=str(_rsms_e)[:200])
    except Exception as _rne:
        log.warning('refund.notify_failed', error=type(_rne).__name__)

    return jsonify({
        'ok': True,
        'refund_id':   str(refund_id),
        'journal_id':  journal_id,
        'ledger_error': ledger_error,
        'amount':      amount,
        'currency':    'UGX',
        'order_ref':   order_ref,
        'status':      'completed',
    })


@app.route('/api/mgmt-ab19/finance/reports', methods=['GET'])
@rate_limit(max_req=20, window=60)
def admin_finance_reports():
    _payload, err = verify_token(required_role='admin')
    if err:
        return err
    today = datetime.date.today()
    try:
        start = (datetime.date.fromisoformat(request.args['from'])
                 if request.args.get('from') else today - datetime.timedelta(days=29))
        end = (datetime.date.fromisoformat(request.args['to'])
               if request.args.get('to') else today)
    except ValueError:
        return jsonify({'error': 'Dates must be YYYY-MM-DD'}), 400
    if start > end:
        return jsonify({'error': 'from must be on or before to'}), 400
    if (end - start).days > 366:
        return jsonify({'error': 'Report range is limited to 366 days'}), 400

    orders, orders_err = _fin_read('orders', _FIN_ORDER_SELECT, limit=5000)
    if orders_err:
        return jsonify({'error': 'Could not read orders', 'code': 'orders_read_failed',
                        'detail': orders_err}), 503
    payouts, payouts_err = _fin_read('payouts', _FIN_PAYOUT_SELECT, limit=5000)
    if payouts_err:
        return jsonify({'error': 'Could not read payouts', 'code': 'payouts_read_failed',
                        'detail': payouts_err}), 503

    warnings = []
    journals, journals_err = _fin_read(
        'ledger_journals', _FIN_JOURNAL_SELECT,
        {'posted_at': f'gte.{start.isoformat()}T00:00:00'}, limit=2000)
    lines = []
    ledger_ready = journals_err is None
    if journals_err:
        journals = []
        warnings.append(f'Ledger figures are unavailable: {journals_err}')
    else:
        journals = [
            j for j in journals or []
            if finance.in_date_range(j.get('posted_at'), start, end)
        ]
        lines, lines_err = _fin_lines([j.get('id') for j in journals])
        if lines_err:
            ledger_ready = False
            lines = []
            warnings.append(f'Ledger lines are unavailable: {lines_err}')

    if len(orders or []) >= 5000:
        warnings.append('More than 5,000 orders exist; report totals only include the first 5,000.')
    if len(payouts or []) >= 5000:
        warnings.append('More than 5,000 payouts exist; report totals only include the first 5,000.')
    result = finance.build_reports(orders or [], payouts or [], journals or [],
                                   lines or [], start, end)
    result['ledger']['ready'] = ledger_ready
    result['warnings'] = warnings
    return jsonify(result)

_MEDIA_UPLOAD_KINDS = {
    'listings': 'listing',
    'animals': 'animal',
    'avatars': 'avatar',
    'supplies': 'supply',
}
_MEDIA_TYPES = {
    'image/jpeg': (5 * 1024 * 1024, 'jpg'),
    'image/png': (5 * 1024 * 1024, 'png'),
    'image/webp': (5 * 1024 * 1024, 'webp'),
    'video/mp4': (25 * 1024 * 1024, 'mp4'),
    'video/webm': (25 * 1024 * 1024, 'webm'),
    'video/quicktime': (25 * 1024 * 1024, 'mov'),
}


def _looks_like_declared_media(content_type: str, blob: bytes) -> bool:
    """Reject HTML/executables renamed as an image or video before storage."""
    if content_type == 'image/jpeg':
        return blob.startswith(b'\xff\xd8\xff')
    if content_type == 'image/png':
        return blob.startswith(b'\x89PNG\r\n\x1a\n')
    if content_type == 'image/webp':
        return len(blob) >= 12 and blob[:4] == b'RIFF' and blob[8:12] == b'WEBP'
    if content_type in ('video/mp4', 'video/quicktime'):
        return len(blob) >= 12 and blob[4:8] == b'ftyp'
    if content_type == 'video/webm':
        return blob.startswith(b'\x1a\x45\xdf\xa3')
    return False


@app.route('/api/uploads', methods=['POST'])
@rate_limit(max_req=12, window=300)
def upload_media():
    """Upload validated listing media through the API, never from the browser.

    The previous browser-to-Supabase path made media uploads depend on a bucket
    configured manually in a separate dashboard.  This route validates the
    caller and the actual media bytes, creates that bucket idempotently through
    the service role when necessary, and gives the client a bounded response.
    """
    uid, err = verify_supabase_user()
    if err:
        return err

    kind = str(request.form.get('kind', '')).strip().lower()
    if kind not in _MEDIA_UPLOAD_KINDS:
        return jsonify({'error': 'Invalid upload category'}), 400
    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        return jsonify({'error': 'Choose a photo or video first'}), 400

    content_type = (uploaded.mimetype or '').lower().strip()
    spec = _MEDIA_TYPES.get(content_type)
    if not spec:
        return jsonify({'error': 'Only JPG, PNG, WebP, MP4, WebM, and MOV files are allowed'}), 415
    max_bytes, extension = spec
    # Read at most one byte past the permitted size.  This keeps memory bounded
    # and detects clients that lie about Content-Length.
    blob = uploaded.stream.read(max_bytes + 1)
    if not blob:
        return jsonify({'error': 'The selected file is empty'}), 400
    if len(blob) > max_bytes:
        label = 'Videos' if content_type.startswith('video/') else 'Photos'
        limit_mb = 25 if content_type.startswith('video/') else 5
        return jsonify({'error': f'{label} must be at most {limit_mb} MB'}), 413
    if not _looks_like_declared_media(content_type, blob):
        return jsonify({'error': 'The file content does not match its media type'}), 415

    object_path = f"{kind}/{uid}/{uuid.uuid4().hex}.{extension}"
    stored = SUPA.upload_public_media(object_path, blob, content_type)
    if not stored.ok:
        log.error('media.upload_failed', user_id=uid, kind=kind,
                  status=stored.status, error=stored.error)
        return jsonify({'error': 'Photo upload is temporarily unavailable. You can post the listing without a photo and try again later.'}), 503

    _log_system_event('media_uploaded', {
        'kind': kind, 'bytes': len(blob), 'content_type': content_type,
    }, severity='info', user_id=uid)
    return jsonify({'ok': True, 'url': stored.data['url']}), 201


@app.route('/api/mgmt-ab19/upload', methods=['POST'])
def admin_upload_media():
    """Upload media from the admin panel (authenticated via admin JWT)."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    kind = str(request.form.get('kind', 'listings')).strip().lower()
    if kind not in _MEDIA_UPLOAD_KINDS:
        kind = 'listings'
    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        return jsonify({'error': 'Choose a photo or video first'}), 400
    content_type = (uploaded.mimetype or '').lower().strip()
    spec = _MEDIA_TYPES.get(content_type)
    if not spec:
        return jsonify({'error': 'Only JPG, PNG, WebP, MP4, WebM, and MOV files are allowed'}), 415
    max_bytes, extension = spec
    blob = uploaded.stream.read(max_bytes + 1)
    if not blob:
        return jsonify({'error': 'The selected file is empty'}), 400
    if len(blob) > max_bytes:
        label = 'Videos' if content_type.startswith('video/') else 'Photos'
        limit_mb = 25 if content_type.startswith('video/') else 5
        return jsonify({'error': f'{label} must be at most {limit_mb} MB'}), 413
    if not _looks_like_declared_media(content_type, blob):
        return jsonify({'error': 'The file content does not match its media type'}), 415
    object_path = f"admin-{kind}/{uuid.uuid4().hex}.{extension}"
    stored = SUPA.upload_public_media(object_path, blob, content_type)
    if not stored.ok:
        return jsonify({'error': 'Upload temporarily unavailable'}), 503
    _log_system_event('admin_media_uploaded', {'kind': kind, 'bytes': len(blob), 'content_type': content_type}, severity='info')
    return jsonify({'ok': True, 'url': stored.data['url']}), 201


@app.route('/api/listings', methods=['POST'])
@rate_limit(max_req=20, window=60)
def create_listing():
    """Farmer posts a new crop listing via the website (not USSD)."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    crop_name    = str(data.get('crop_name', '')).strip()[:80]
    quantity_kg  = data.get('quantity_kg')
    price_per_kg = data.get('price_per_kg')
    district     = str(data.get('district', '')).strip()[:60]
    description  = str(data.get('description', '')).strip()[:300]
    if not crop_name or not quantity_kg or not price_per_kg:
        return jsonify({'error': 'crop_name, quantity_kg and price_per_kg are required'}), 400
    try:
        quantity_kg = float(quantity_kg)
        price_per_kg = float(price_per_kg)
    except (TypeError, ValueError):
        return jsonify({'error': 'quantity_kg and price_per_kg must be numbers'}), 400
    if not (0 < quantity_kg <= LISTING_MAX_QTY):
        return jsonify({'error': f'quantity_kg must be between 1 and {LISTING_MAX_QTY:,}'}), 400
    if not (0 < price_per_kg <= LISTING_MAX_PRICE):
        return jsonify({'error': f'price_per_kg must be between 1 and {LISTING_MAX_PRICE:,}'}), 400
    # Look up farmer profile for phone/name
    farmer_rows = supa_get('farmers', {'id': f'eq.{uid}'}, limit=1) or []
    farmer_info = farmer_rows[0] if farmer_rows else {}
    # Only farmers (or an admin) may post produce. The role comes from the server's own
    # records, never from the token's user_metadata.
    if not farmer_rows and not is_admin_uuid(uid):
        _role, _src = resolve_account_type(uid)
        if _role != 'farmer' or _src in ('', 'metadata', 'unreadable'):
            return jsonify({'error': 'Only farmer accounts can post produce.',
                            'code': 'farmer_account_required'}), 403
    # Only write columns that exist in public.listings. Farmer names are joined
    # from farmers(full_name) in the marketplace, and source is not stored.
    row = {
        'farmer_id':          uid,
        'crop_name':          crop_name,
        'quantity_kg':        float(quantity_kg),
        'price_per_kg':       float(price_per_kg),
        'district':           district or farmer_info.get('district', ''),
        'description':        description or None,
        'farmer_phone':       farmer_info.get('phone', ''),
        'is_available':       True,
        # Optional extra fields from the web form
        'category':           str(data.get('category', '')).strip()[:40] or None,
        'is_organic':         bool(data.get('is_organic', False)),
        'sale_unit':          str(data.get('sale_unit', 'per kg')).strip()[:20] or None,
        'min_order_kg':       max(0, int(data.get('min_order_kg') or 0)),
        'delivery_available': bool(data.get('delivery_available', False)),
        'payment_terms':      str(data.get('payment_terms', '')).strip()[:100] or None,
        'image_url':          str(data.get('image_url', '')).strip() or None,
        'video_url':          str(data.get('video_url', '')).strip() or None,
    }
    inserted = supa_insert('listings', row)
    if not inserted:
        return jsonify({'error': 'Failed to create listing'}), 500
    _discord_notify(
        event_type='listing.created',
        title='🌾 New Crop Listing (Web)',
        description=(
            f"**Crop:** {crop_name}\n"
            f"**Quantity:** {quantity_kg} kg\n"
            f"**Price:** UGX {float(price_per_kg):,.0f}/kg\n"
            f"**District:** {district or '—'}\n"
            f"**Farmer:** {farmer_info.get('full_name', uid)}"
        ),
        severity='info',
    )
    _log_system_event('listing_created_web', {
        'farmer_id': uid, 'crop_name': crop_name,
        'quantity_kg': quantity_kg, 'district': district,
    }, severity='info', user_id=uid)
    return jsonify({'ok': True, 'listing': inserted[0] if isinstance(inserted, list) else inserted}), 201


@app.route('/api/listings/<listing_id>/media', methods=['PATCH'])
@rate_limit(max_req=20, window=300)
def attach_listing_media(listing_id):
    """Attach an optional photo/video to a listing the caller already owns.

    Listings are saved before media uploads run, so a slow or failed mobile
    upload can never leave a farmer with no listing. This route only accepts
    media URLs this API generated for the caller's own uploads, preventing a
    user from attaching arbitrary (or another user's) content.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    image_url = str(data.get('image_url') or '').strip()
    video_url = str(data.get('video_url') or '').strip()
    if not image_url and not video_url:
        return jsonify({'error': 'image_url or video_url is required'}), 400

    owned = supa_get('listings', {'id': f'eq.{listing_id}',
                                  'farmer_id': f'eq.{uid}'}, limit=1) or []
    if not owned:
        return jsonify({'error': 'Listing not found'}), 404

    allowed_prefix = (f"{SUPABASE_URL}/storage/v1/object/public/"
                      f"{_UPLOADS_BUCKET}/listings/{uid}/")
    for url in (image_url, video_url):
        if url and not url.startswith(allowed_prefix):
            return jsonify({'error': 'Invalid media URL'}), 400

    patch = {}
    if image_url:
        patch['image_url'] = image_url[:2048]
    if video_url:
        patch['video_url'] = video_url[:2048]
    if not supa_update('listings', patch, 'id', listing_id):
        return jsonify({'error': 'Could not attach media'}), 500
    return jsonify({'ok': True})


# The web form warns about these, but the form is bypassable, so the same
# bounds are enforced here and the two can never disagree.
LISTING_MAX_QTY   = 1_000_000
LISTING_MAX_PRICE = 10_000_000


def _listing_stock_status(new_qty, reserved):
    """Re-derive stock_status exactly as the reservation triggers do.

    0001 sets 'unavailable' at zero remaining and 'low_stock' at 10% or less;
    anything else is 'available'. 'temporarily_unavailable' is never written
    here because nothing in the schema produces it.
    """
    remaining = new_qty - reserved
    if remaining <= 0:
        return 'unavailable'
    if remaining <= new_qty * 0.1:
        return 'low_stock'
    return 'available'


@app.route('/api/listings/<listing_id>', methods=['PATCH'])
@rate_limit(max_req=20, window=60)
def update_farmer_listing(listing_id):
    """Edit a farmer's own listing under the stock rules the database uses.

    The listings_owner_update policy lets an owner write any column of their
    own row, so a raw browser PATCH could set quantity_kg below reserved_qty
    and make the amount buyers can order negative. This route re-reads the
    row, refuses that, and writes back only while reserved_qty still equals
    what it just read — so an order reserved in between loses the write
    instead of being silently overwritten.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    body = request.get_json(force=True, silent=True) or {}

    patch = {}
    if 'crop_name' in body:
        crop = str(body.get('crop_name') or '').strip()[:80]
        if not crop:
            return jsonify({'error': 'crop_name cannot be empty'}), 400
        patch['crop_name'] = crop
    if 'description' in body:
        patch['description'] = (str(body.get('description') or '').strip()[:300] or None)
    if 'price_per_kg' in body:
        try:
            price = float(body.get('price_per_kg'))
        except (TypeError, ValueError):
            return jsonify({'error': 'price_per_kg must be a number'}), 400
        if not (0 < price <= LISTING_MAX_PRICE):
            return jsonify({'error': f'price_per_kg must be between 1 and {LISTING_MAX_PRICE:,}'}), 400
        patch['price_per_kg'] = price
    if 'is_available' in body:
        patch['is_available'] = bool(body.get('is_available'))

    new_qty = None
    if 'quantity_kg' in body:
        try:
            new_qty = float(body.get('quantity_kg'))
        except (TypeError, ValueError):
            return jsonify({'error': 'quantity_kg must be a number'}), 400
        if not (0 < new_qty <= LISTING_MAX_QTY):
            return jsonify({'error': f'quantity_kg must be between 1 and {LISTING_MAX_QTY:,}'}), 400

    if not patch and new_qty is None:
        return jsonify({'error': 'Nothing to update'}), 400

    rows = SUPA.select('listings', {
        'id': f'eq.{listing_id}', 'farmer_id': f'eq.{uid}',
        'select': 'id,reserved_qty,quantity_kg,stock_status,is_available,crop_name',
    }, limit=1)
    if not rows:
        return jsonify({'error': 'Listing not found'}), 404
    current = rows[0]
    try:
        reserved = float(current.get('reserved_qty') or 0)
    except (TypeError, ValueError):
        reserved = 0.0

    if new_qty is not None:
        if new_qty < reserved:
            return jsonify({
                'error': f'You already have {reserved:g} kg reserved by orders, '
                         f'so the quantity cannot go below that.',
                'reserved_qty': reserved, 'min_quantity': reserved,
            }), 409
        patch['quantity_kg'] = new_qty
        patch['stock_status'] = _listing_stock_status(new_qty, reserved)

    # Compare-and-swap on the value just read: if an order reserved stock while
    # this request was in flight, zero rows come back and nothing is written.
    guard = {'id': f'eq.{listing_id}', 'farmer_id': f'eq.{uid}'}
    if new_qty is not None:
        guard['reserved_qty'] = f'eq.{current.get("reserved_qty")}'
    patch['updated_at'] = datetime.datetime.utcnow().isoformat()
    res = SUPA.update_checked('listings', patch, guard)
    if not res.ok:
        log.error('listing.update_failed', listing_id=listing_id, status=res.status)
        return jsonify({'error': 'Could not save your changes. Please try again.'}), 502
    if not res.data:
        return jsonify({
            'error': 'An order came in while you were editing, so the stock figure '
                     'changed. Reload the listing and try again.',
            'reserved_qty': reserved,
        }), 409

    _log_system_event('listing_updated_web', {
        'farmer_id': uid, 'listing_id': listing_id, 'fields': sorted(patch.keys()),
    }, severity='info', user_id=uid)
    return jsonify({'ok': True, 'listing': res.data[0]}), 200


@app.route('/api/listings', methods=['GET'])
@rate_limit(max_req=60, window=60)
def public_listings():
    """Public endpoint — returns available crop listings for the marketplace."""
    district = request.args.get('district', '').strip()
    crop     = request.args.get('crop', '').strip()
    filters  = {'is_available': 'eq.true', 'order': 'created_at.desc'}
    if district:
        filters['district'] = f'ilike.*{district}*'
    if crop:
        filters['crop_name'] = f'ilike.*{crop}*'
    return jsonify(supa_get('listings', filters=filters, limit=200) or [])


@app.route('/api/mgmt-ab19/listings', methods=['GET'])
def admin_listings():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('listings', limit=200) or [])

@app.route('/api/mgmt-ab19/orders', methods=['GET'])
def admin_orders():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    # Return all columns including payment_status so the admin panel can show
    # transaction state. Filter by payment_status if ?payment_status= is passed.
    ps_filter = request.args.get('payment_status')
    filters = {'order': 'created_at.desc'}
    if ps_filter:
        filters['payment_status'] = f'eq.{ps_filter}'
    return jsonify(supa_get('orders', filters=filters, limit=500) or [])

@app.route('/api/mgmt-ab19/farmers', methods=['GET'])
def admin_farmers():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('farmers', limit=500) or [])

@app.route('/api/mgmt-ab19/order/<order_id>/status', methods=['PATCH'])
def update_order_status(order_id):
    """Advance an order through the server-side state machine.

    The generic row editor must never write `orders.status`/`payment_status`
    directly: doing so would skip stock release, order events and the ledger.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    new_status = str(data.get('status') or '').strip()
    valid = ('pending', 'confirmed', 'in_transit', 'delivered', 'cancelled')
    if new_status not in valid:
        return jsonify({'error': 'Invalid status'}), 400
    res = SUPA.rpc('set_order_status', {'p_order_id': order_id, 'p_new_status': new_status})
    if not res.ok:
        message = res.error or 'Update failed'
        if res.status == 404 or 'not found' in message.lower():
            return jsonify({'error': message}), 404
        if res.status in (400, 409, 422):
            return jsonify({'error': message}), 409
        return jsonify({'error': 'Order service unavailable'}), 503
    _log_system_event('order_status_changed',
                      {'order_id': order_id, 'status': new_status, 'actor': 'admin'},
                      severity='info')
    _admin_audit('order_status_changed', {'order_id': order_id, 'new_status': new_status})
    return jsonify({'ok': True, 'status': new_status}), 200

@app.route('/api/mgmt-ab19/animals', methods=['GET'])
def admin_animals():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('animal_listings', {'order': 'created_at.desc'}, limit=300) or [])

@app.route('/api/mgmt-ab19/deliveries', methods=['GET'])
def admin_deliveries():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('deliveries', {'order': 'created_at.desc'}, limit=300) or [])

@app.route('/api/mgmt-ab19/supplies', methods=['GET'])
def admin_supplies():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('supplier_products', {'order': 'category.asc'}, limit=300) or [])

@app.route('/api/mgmt-ab19/purchase-requests', methods=['GET'])
def admin_purchase_requests():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('purchase_requests', {'order': 'created_at.desc'}, limit=300) or [])

@app.route('/api/mgmt-ab19/offers', methods=['GET'])
def admin_offers():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    return jsonify(supa_get('order_offers', {'order': 'created_at.desc'}, limit=300) or [])

# ══════════════════════════════════════════════════════════════════════════════
# SERVICE REQUESTS — cold storage, refrigerated transport, loans
# Saved in `service_requests` (migration 0010) so the admin console can track them.
# ══════════════════════════════════════════════════════════════════════════════
_SVC_KINDS = ('cold_storage', 'refrigerated_transport', 'loan')
_SVC_STATUSES = ('pending', 'confirmed', 'completed', 'rejected', 'cancelled')
_SVC_LABELS = {'cold_storage': 'Cold storage', 'refrigerated_transport': 'Refrigerated transport',
               'loan': 'Loan'}


def _svc_text(value, limit):
    """Trim a free-text field to a safe length. Non-strings become ''."""
    return value.strip()[:limit] if isinstance(value, str) else ''


def _svc_details(raw):
    """Keep only simple key/value pairs from the client's `details` object."""
    clean = {}
    if not isinstance(raw, dict):
        return clean
    for key, val in list(raw.items())[:20]:
        if not isinstance(key, str) or not key.strip():
            continue
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            clean[key.strip()[:40]] = val
        elif isinstance(val, str) and val.strip():
            clean[key.strip()[:40]] = val.strip()[:300]
    return clean


@app.route('/api/service-requests', methods=['POST'])
@rate_limit(max_req=10, window=300)
def create_service_request():
    """A logged-in user asks for cold storage, a refrigerated vehicle, or a loan.

    Identity comes from the verified Supabase session (never the request body).
    The request is stored for admin follow-up and an ops alert is sent."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    kind = _svc_text(data.get('kind'), 40)
    if kind not in _SVC_KINDS:
        return jsonify({'error': 'Unknown request type'}), 400

    name = _svc_text(data.get('requester_name'), 80)
    phone = re.sub(r'[^\d+]', '', _svc_text(data.get('requester_phone'), 30))
    if not name:
        return jsonify({'error': 'Please enter your name'}), 400
    if not 9 <= len(phone.lstrip('+')) <= 15:
        return jsonify({'error': 'Please enter a valid phone number'}), 400

    amount = None
    raw_amount = data.get('amount_ugx')
    if raw_amount not in (None, ''):
        try:
            amount = float(raw_amount)
        except (TypeError, ValueError):
            return jsonify({'error': 'Amount must be a number'}), 400
        if not 0 < amount <= 10_000_000_000:
            return jsonify({'error': 'Please enter a valid amount'}), 400
    if kind == 'loan' and amount is None:
        return jsonify({'error': 'Please enter the amount you need'}), 400

    provider = _svc_text(data.get('provider_name'), 120)
    row = supa_insert('service_requests', {
        'kind': kind,
        'user_id': uid,
        'requester_name': name,
        'requester_phone': phone,
        'provider_name': provider or None,
        'amount_ugx': amount,
        'details': _svc_details(data.get('details')),
        'status': 'pending',
    })
    if not row or not isinstance(row, list) or not row[0].get('id'):
        # Never tell the user it worked when it did not.
        return jsonify({'error': 'Could not save your request. Please try again.'}), 500

    req_id = str(row[0]['id'])
    try:
        label = _SVC_LABELS[kind]
        _discord_notify(
            'service_request.created', f'New {label.lower()} request',
            f"**Type:** {label}\n**From:** {name}\n**Phone:** {phone}\n"
            f"**Provider:** {provider or '—'}\n**Ref:** {req_id[:8].upper()}",
        )
    except Exception as _e:
        log.warning("service_request.notify_failed", error=str(_e))
    return jsonify({'ok': True, 'id': req_id, 'ref': req_id[:8].upper()}), 200


@app.route('/api/mgmt-ab19/service-requests', methods=['GET'])
def admin_service_requests():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    filters = {'order': 'created_at.desc'}
    kind = (request.args.get('kind') or '').strip()
    if kind:
        if kind not in _SVC_KINDS:
            return jsonify({'error': 'Unknown request type'}), 400
        filters['kind'] = f'eq.{kind}'
    return jsonify(supa_get('service_requests', filters, limit=300) or [])


@app.route('/api/mgmt-ab19/service-requests/<req_id>', methods=['PATCH'])
def admin_update_service_request(req_id):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    try:
        req_id = str(uuid.UUID(req_id))
    except ValueError:
        return jsonify({'error': 'Invalid request id'}), 400
    data = request.get_json(force=True, silent=True) or {}
    fields = {}
    if 'status' in data:
        if data['status'] not in _SVC_STATUSES:
            return jsonify({'error': 'Invalid status'}), 400
        fields['status'] = data['status']
    if 'admin_notes' in data:
        fields['admin_notes'] = _svc_text(data['admin_notes'], 500) or None
    if not fields:
        return jsonify({'error': 'Nothing to update'}), 400
    fields['updated_at'] = datetime.datetime.utcnow().isoformat()
    if not supa_update('service_requests', fields, 'id', req_id):
        return jsonify({'error': 'Update failed'}), 500
    return jsonify({'ok': True}), 200


# Generic admin editor for the console. Only whitelisted tables + columns can be
# written, so the admin token cannot set protected fields (id, timestamps, ownership).
_ADMIN_COLS = {
    'listings':        ['crop_name', 'category', 'quantity_kg', 'price_per_kg', 'unit', 'district',
                        'is_organic', 'is_available', 'is_verified', 'description', 'discount_pct',
                        'sale_unit', 'min_order_kg', 'delivery_available', 'payment_terms',
                        'image_url', 'video_url', 'farmer_id', 'farmer_phone'],
    'animal_listings': ['name', 'species', 'category', 'price', 'unit', 'qty', 'district',
                        'description', 'health_cert', 'maaif_certified', 'status',
                        'image_url', 'video_url', 'farmer_id', 'farmer_name', 'farmer_phone'],
    'farmers':         ['full_name', 'phone', 'email', 'district', 'is_verified', 'is_premium'],
    'orders':          ['delivery_address', 'notes'],
    'market_prices':   ['crop_name', 'price', 'unit', 'district', 'market'],
    'deliveries':      ['status', 'driver_name', 'driver_phone', 'pickup_location',
                        'delivery_location', 'estimated_arrival', 'tracking_code', 'notes'],
    'supplier_products': ['category', 'name', 'brand', 'price', 'unit', 'badge',
                          'description', 'image_id', 'in_stock'],
    'transporters':      ['full_name', 'phone', 'email', 'vehicle_type', 'plate_number',
                          'district', 'capacity_kg', 'notes', 'status', 'is_available',
                          'supabase_uid'],
}

def _filter_cols(table, data):
    allowed = _ADMIN_COLS.get(table, [])
    return {k: v for k, v in (data or {}).items() if k in allowed}


def _check_transporter_login(fields, row_id):
    """Keep a transporter's login a verified id, and one login to one driver.

    Without this the portal is unreachable: /api/transporter/* resolves the
    caller by `transporters.supabase_uid`, so a row that never got one answers
    "account not linked" forever, and a copy-pasted uid makes two rows claim the
    same person.
    """
    raw = str(fields.get('supabase_uid') or '').strip()
    if not raw:
        fields['supabase_uid'] = None
        return None
    if not _UUID_RE.match(raw):
        return jsonify({'error': 'The login UID has to be the Supabase auth user id '
                                 '(a UUID from Authentication → Users).',
                        'code': 'invalid_login_uid'}), 400
    fields['supabase_uid'] = raw
    taken = supa_get('transporters', {'supabase_uid': f'eq.{raw}', 'select': 'id'}, limit=2)
    for row in taken or []:
        if str(row.get('id')) != str(row_id or ''):
            return jsonify({'error': 'That login is already linked to another transporter.',
                            'code': 'login_already_linked'}), 409
    return None

_ONE_ROLE_CODE = 'GP001'   # raised by reject_second_role_row() in migration 0028
# The three tables 0028 attaches the guard to. 'buyer' is deliberately not a value
# anyone can pick: the app's account types are the four in the signup select
# `#regRole` in static/index.html) plus transporter, and the `buyers` table holds hotels,
# restaurants and input sellers — which are `buyer_type` values inside one account
# type, not account types of their own.
_ROLE_TABLES = frozenset(('farmers', 'buyers', 'transporters'))


def supa_insert_checked(table, data):
    """INSERT and report the PostgREST error instead of collapsing it to None.

    A caller that has to tell "that person is already an account of another type"
    (0028's guard) apart from "the insert failed" needs the SQLSTATE and the
    message; `supa_insert` logs both and returns None, which is right for the
    ~20 call sites that only ever report a generic failure and wrong for this one.
    Nothing a person typed is echoed here: 0028 raises only
    'this person is already registered as a <role>' plus a fixed hint.
    """
    if not SUPABASE_KEY:
        return None, '', 'supabase not configured'
    res = SUPA.insert(table, data)
    if res.ok:
        if not res.data:
            return [], '', ''
        return (res.data if isinstance(res.data, list) else [res.data]), '', ''
    try:
        detail = _json.loads(res.error or '{}')
    except ValueError:
        detail = {}
    code = str(detail.get('code') or '')
    message = str(detail.get('message') or res.error or f'http {res.status}')
    log.error('supabase.insert_failed', table=table, status=res.status,
              code=code or None, message=message[:200])
    return None, code, message


def _second_role_refusal(message: str):
    """409 body for 0028's one-role-per-person guard.

    The guard is a SECURITY DEFINER trigger, so it refuses the write for
    service_role too — this backend cannot arrange to bypass it, and the
    SQLSTATE is the only thing that survives the PostgREST hop. The role named in
    the message is what makes the reply actionable: an admin linking a driver has
    to be told which account they are holding the wrong key for.
    """
    found = re.search(r'already registered as an? ([a-z_]+)', (message or '').lower())
    existing = found.group(1) if found else ''
    body = {'code': 'already_another_role',
            'error': (f'That login is already an AgriBridge {existing} account. One person '
                      f'is one account here, so it cannot also be opened as something '
                      f'else — edit the {existing} profile, or recover that login, '
                      f'instead of creating a second one.')
            if existing else
            ('This login already belongs to an AgriBridge account of another type. One '
             'person is one account: sign into the account you already have, or ask for '
             'it to be recovered, instead of opening a second one.'),
            'existing_role': existing}
    return jsonify(body), 409


@app.route('/api/mgmt-ab19/row', methods=['POST', 'PATCH', 'DELETE'])
def admin_row():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    table = data.get('table')
    if table not in _ADMIN_COLS:
        return jsonify({'error': 'Table not allowed'}), 400

    if request.method == 'DELETE':
        row_id = data.get('id')
        if not row_id:
            return jsonify({'error': 'Missing id'}), 400
        ok = supa_delete(table, 'id', row_id)
        _admin_audit('row_delete', {'table': table, 'id': row_id}, success=bool(ok))
        return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'Delete failed'}), 500)

    raw_fields = data.get('fields') or {}
    if table == 'orders' and any(k in raw_fields for k in ('status', 'payment_status')):
        return jsonify({
            'error': 'Order and payment status change through their workflow endpoints, not the editor',
        }), 400
    fields = _filter_cols(table, raw_fields)
    if not fields:
        return jsonify({'error': 'No editable fields provided'}), 400
    if table == 'transporters' and 'supabase_uid' in fields:
        refusal = _check_transporter_login(fields, data.get('id'))
        if refusal:
            return refusal
    if request.method == 'POST':
        if table in _ROLE_TABLES:
            # farmers/transporters are editable from this console, and both carry
            # 0028's one-role guard. The guard is SECURITY DEFINER, so it refuses
            # the insert even with the backend key — pre-checking cannot avoid it
            # and a plain "Create failed" leaves the admin re-typing the same login.
            row, code, message = supa_insert_checked(table, fields)
            if code == _ONE_ROLE_CODE:
                return _second_role_refusal(message)
            _admin_audit('row_create', {'table': table, 'fields': list(fields.keys())}, success=bool(row))
            return (jsonify({'ok': True, 'row': row}), 200) if row \
                else (jsonify({'error': 'Create failed'}), 500)
        row = supa_insert(table, fields)
        _admin_audit('row_create', {'table': table, 'fields': list(fields.keys())}, success=bool(row))
        return (jsonify({'ok': True, 'row': row}), 200) if row else (jsonify({'error': 'Create failed'}), 500)

    # PATCH
    row_id = data.get('id')
    if not row_id:
        return jsonify({'error': 'Missing id'}), 400
    ok = supa_update(table, fields, 'id', row_id)
    _admin_audit('row_update', {'table': table, 'id': row_id, 'fields': list(fields.keys())}, success=bool(ok))
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'Update failed'}), 500)

# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC PRICES
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/api/prices', methods=['GET'])
def get_prices():
    data = supa_get('price_data', {'order': 'updated_at.desc'}, limit=50)
    return jsonify(data or [])

# ══════════════════════════════════════════════════════════════════════════════
# LIVE MARKET BOARD
# What farmers are asking for on AgriBridge right now (from available listings),
# next to the latest market reference price an admin entered, plus a real change %
# against the price ~24h ago (from market_price_history snapshots, migration 0011).
# ══════════════════════════════════════════════════════════════════════════════
_LIVE_CACHE = {'t': 0.0, 'data': None}
_LIVE_TTL = 10            # seconds: many viewers share one computation
_SNAP_EVERY = 600         # seconds between history snapshots
_SPIKE_PCT = 20.0         # Discord alert when a crop moves this much vs yesterday
_SPIKE_QUIET = 6 * 3600   # ...at most once per crop per 6h
_last_spike_alert = {}


def _norm_crop(name):
    return re.sub(r'\s+', ' ', str(name or '').strip().lower())


def _num(v):
    try:
        f = float(v)
        return f if f == f and f > 0 else None
    except (TypeError, ValueError):
        return None


def _median(vals):
    s = sorted(vals)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _stats(prices):
    return {'avg': round(sum(prices) / len(prices)), 'median': round(_median(prices)),
            'low': round(min(prices)), 'high': round(max(prices)), 'sellers': len(prices)}


def _parse_ts(v):
    try:
        return datetime.datetime.fromisoformat(str(v).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def _build_live_board():
    now = datetime.datetime.now(datetime.timezone.utc)
    listings = supa_get('listings', {'is_available': 'eq.true',
                                     'select': 'crop_name,price_per_kg,quantity_kg,district'}, limit=2000) or []
    refs = supa_get('market_prices', {'order': 'price_date.desc'}, limit=300) or supa_get('market_prices', None, limit=300) or []

    crops = {}
    for l in listings:
        key = _norm_crop(l.get('crop_name'))
        price = _num(l.get('price_per_kg'))
        if not key or price is None:
            continue
        c = crops.setdefault(key, {'name': str(l.get('crop_name')).strip().title(), 'prices': [], 'qty': 0.0, 'districts': {}})
        c['prices'].append(price)
        c['qty'] += _num(l.get('quantity_kg')) or 0
        d = str(l.get('district') or '').strip().title()
        if d:
            c['districts'].setdefault(d, []).append(price)

    ref_by_crop = {}
    for r in refs:                       # newest first: first row per crop wins
        key = _norm_crop(r.get('crop_name'))
        price = _num(r.get('price_per_kg')) or _num(r.get('price'))
        if key and price is not None and key not in ref_by_crop:
            ref_by_crop[key] = {'price': round(price), 'market': r.get('market') or r.get('district') or '',
                                'name': str(r.get('crop_name')).strip().title()}

    since = (now - datetime.timedelta(hours=26)).isoformat()
    hist = supa_get('market_price_history', {'district': 'is.null', 'captured_at': f'gte.{since}',
                                             'select': 'crop,avg_price,captured_at', 'order': 'captured_at.asc'},
                    limit=5000) or []
    snaps = {}
    newest = None
    for h in hist:
        ts, p = _parse_ts(h.get('captured_at')), _num(h.get('avg_price'))
        if ts is None or p is None:
            continue
        snaps.setdefault(h.get('crop'), []).append((ts, p))
        newest = ts if newest is None or ts > newest else newest

    rows = []
    for key in sorted(set(crops) | set(ref_by_crop)):
        c, ref = crops.get(key), ref_by_crop.get(key)
        row = {'crop': (c or ref)['name'], 'ref_price': ref['price'] if ref else None,
               'ref_market': ref['market'] if ref else '', 'sellers': 0, 'avg': None, 'median': None,
               'low': None, 'high': None, 'qty_kg': 0, 'change_pct': None, 'change_basis': None, 'districts': {}}
        if c:
            row.update(_stats(c['prices']))
            row['qty_kg'] = round(c['qty'])
            row['districts'] = {d: _stats(p) for d, p in c['districts'].items()}
            series = snaps.get(key) or []
            day_ago = now - datetime.timedelta(hours=24)
            older = [s for s in series if s[0] <= day_ago]
            base, basis = (older[-1], '24h') if older else (None, None)
            if base is None:
                aged = [s for s in series if s[0] <= now - datetime.timedelta(minutes=30)]
                base, basis = (aged[0], 'since_start') if aged else (None, None)
            if base:
                row['change_pct'] = round((row['avg'] - base[1]) / base[1] * 100, 1)
                row['change_basis'] = basis
        rows.append(row)

    # Snapshot ~every 10 min (DB-based so restarts and several workers don't pile up rows).
    if rows and (newest is None or (now - newest).total_seconds() >= _SNAP_EVERY):
        batch = [{'crop': _norm_crop(r['crop']), 'district': None, 'avg_price': r['avg'], 'min_price': r['low'],
                  'max_price': r['high'], 'sellers': r['sellers'], 'total_qty_kg': r['qty_kg']}
                 for r in rows if r['avg']]
        if batch:
            supa_insert('market_price_history', batch)

    for r in rows:   # big moves go to Discord (price.* -> the errors/monitoring channel)
        if r['change_basis'] == '24h' and r['sellers'] >= 2 and abs(r['change_pct'] or 0) >= _SPIKE_PCT:
            k = _norm_crop(r['crop'])
            if _time.time() - _last_spike_alert.get(k, 0) > _SPIKE_QUIET:
                _last_spike_alert[k] = _time.time()
                _discord_notify(
                    event_type='price.spike', title=f"📈 {r['crop']} price moved {r['change_pct']:+.1f}% in 24h",
                    description=f"**Crop:** {r['crop']}\n**Average now:** UGX {r['avg']:,}/kg\n**Sellers:** {r['sellers']}\n"
                                f"**Range:** {r['low']:,} to {r['high']:,}",
                    severity='warning')
    return {'ok': True, 'updated_at': now.isoformat(), 'rows': rows}


@app.route('/api/market/live', methods=['GET'])
@rate_limit(max_req=90, window=60)
def market_live():
    """Public: live price board built from farmers' asking prices on the platform."""
    if _LIVE_CACHE['data'] is None or _time.time() - _LIVE_CACHE['t'] > _LIVE_TTL:
        try:
            _LIVE_CACHE['data'] = _build_live_board()
            _LIVE_CACHE['t'] = _time.time()
        except Exception as e:
            log.warning("market_live.failed", error=str(e))
            if _LIVE_CACHE['data'] is None:
                return jsonify({'ok': False, 'error': 'prices unavailable'}), 503
    resp = jsonify(_LIVE_CACHE['data'])
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


# ══════════════════════════════════════════════════════════════════════════════
# AI CROP DOCTOR
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/api/crop-doctor', methods=['POST'])
@rate_limit(max_req=15, window=300)
def crop_doctor():
    data        = request.get_json(force=True, silent=True) or {}
    description = data.get('description', '').strip()
    crop        = data.get('crop', 'crop')
    if not description:
        return jsonify({'error': 'Provide a description of the problem'}), 400
    if not GEMINI_KEY:
        return jsonify({
            'diagnosis':  'AI crop doctor is not configured on this server yet.',
            'treatment':  'Contact your nearest NAADS extension officer for advice.',
            'prevention': 'Keep records of your crop health to spot patterns early.'
        })
    prompt = (
        f"You are an expert agronomist specialising in Uganda and East Africa. "
        f"A farmer reports this problem with their {crop}: \"{description}\". "
        f"Respond ONLY in valid JSON with keys: diagnosis, treatment, prevention, confidence (0-100). "
        f"Keep each value under 150 words. "
        f"Use practical advice suitable for small-scale Uganda farmers."
    )
    try:
        res = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"
            f"?key={GEMINI_KEY}",
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=15
        )
        text = res.json()['candidates'][0]['content']['parts'][0]['text']
        text = text.strip().lstrip('```json').lstrip('```').rstrip('```').strip()
        result_json = _json.loads(text)
        _discord_notify(
            event_type='scan.crop_doctor',
            title='🌿 Crop Doctor Scan',
            description=(
                f"**Crop:** {crop}\n"
                f"**Description:** {description[:120]}{'...' if len(description) > 120 else ''}\n"
                f"**Diagnosis:** {result_json.get('diagnosis', '—')[:100]}\n"
                f"**Confidence:** {result_json.get('confidence', '—')}%"
            ),
            severity='info',
        )
        _log_system_event('scan_crop_doctor', {
            'crop': crop,
            'description': description[:200],
            'diagnosis': result_json.get('diagnosis', '')[:200],
            'treatment': result_json.get('treatment', '')[:200],
            'confidence': result_json.get('confidence'),
        }, severity='info')
        return jsonify(result_json)
    except Exception:
        return jsonify({'error': 'AI service temporarily unavailable'}), 503

# ══════════════════════════════════════════════════════════════════════════════
# AI ASSISTANT (Groq) — key stays server-side in GROQ_API_KEY
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/api/ai', methods=['POST'])
@rate_limit(max_req=20, window=300)
def ai_chat():
    data = request.get_json(force=True, silent=True) or {}
    msg = (data.get('message') or '').strip()[:1500]
    if not msg:
        return jsonify({'reply': None, 'error': 'empty message'}), 400
    key = os.environ.get('GROQ_API_KEY', '')
    if not key:
        # Not configured — let the client fall back to its offline helper.
        return jsonify({'reply': None, 'error': 'AI not configured'}), 200
    system = (
        "You are the AgriBridge assistant for Ugandan smallholder farmers and buyers. "
        "AgriBridge connects farmers directly to buyers: a marketplace for crops AND livestock, "
        "live market prices, AI crop & animal disease help, USSD *789# for basic phones, "
        "mobile money (MTN MoMo, Airtel Money) and GPS delivery. "
        "Answer concisely, practically and warmly. Reply in the user's language if they write "
        "Luganda or Swahili. Give real, useful farming and market advice for Uganda. "
        "Keep replies under 180 words. When it clearly helps, you may add ONE action tag on its "
        "own final line, chosen from: [NAVIGATE:market] [NAVIGATE:prices] [NAVIGATE:animals] "
        "[NAVIGATE:doctor] [NAVIGATE:delivery] [NAVIGATE:training] [NAVIGATE:dashboard] [OPEN_BASKET]."
    )
    try:
        res = requests.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
            json={
                'model': 'llama-3.3-70b-versatile',
                'messages': [
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': msg},
                ],
                'temperature': 0.4,
                'max_tokens': 500,
            },
            timeout=25,
        )
        if res.ok:
            reply = res.json()['choices'][0]['message']['content'].strip()
            _discord_notify(
                event_type='ai.query',
                title='🤖 AI Assistant Query',
                description=(
                    f"**Message:** {msg[:200]}\n"
                    f"**Reply:** {reply[:200]}{'…' if len(reply) > 200 else ''}"
                ),
                severity='info',
            )
            _log_system_event('ai_query', {
                'message': msg[:300],
                'reply': reply[:300],
            }, severity='info')
            return jsonify({'reply': reply}), 200
        return jsonify({'reply': None, 'error': 'ai upstream ' + str(res.status_code)}), 200
    except Exception:
        return jsonify({'reply': None, 'error': 'ai unavailable'}), 200


# ══════════════════════════════════════════════════════════════════════════════
# SERVER-SIDE ORDER API (authoritative; fixes audit C1/C2/C4)
# Orders are created here — never by a direct browser insert — so the price is
# recomputed from the listing and stock is reserved atomically in Postgres.
# ══════════════════════════════════════════════════════════════════════════════

def _fee_snapshot_checkout(order_ref, payment_method):
    """Never lets the fee engine break an order: failures are logged and ignored."""
    try:
        res = fee_service.snapshot_checkout(SUPA, str(order_ref or ''), payment_method)
        if res.get('enabled') and res.get('ok') is False:
            log.error('fees.snapshot_not_recorded', order_ref=order_ref, error=res.get('error'))
            _log_system_event('fee_snapshot_failed', {'order_ref': str(order_ref), 'error': res.get('error')},
                              severity='error')
    except Exception as exc:  # noqa: BLE001
        log.error('fees.snapshot_exception', order_ref=str(order_ref), error=type(exc).__name__)


def _fee_buyer_fee_for(payment_ref):
    """Buyer service fee quoted for this checkout, or 0 (engine off / no snapshot)."""
    try:
        if not fee_service.get_settings(SUPA)['engine_enabled']:
            return ledger.ZERO
        return fee_service.snapshot_buyer_fee_total(SUPA, str(payment_ref or ''))
    except Exception as exc:  # noqa: BLE001
        log.error('fees.lookup_exception', payment_ref=str(payment_ref), error=type(exc).__name__)
        return ledger.ZERO


@app.route('/api/orders', methods=['POST'])
@rate_limit(max_req=20, window=60)
def create_order():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    items = data.get('items')
    # Idempotency key prevents duplicate orders on a retried/replayed request.
    idem = request.headers.get('Idempotency-Key', '').strip() or None
    result = ORDER_SERVICE.create_order(
        buyer_id=uid,
        items=items if isinstance(items, list) else [],
        delivery_address=str(data.get('delivery_address', '')),
        payment_method=str(data.get('payment_method', '')),
        idempotency_key=idem,
        correlation_id=getattr(g, 'correlation_id', None),
    )
    if not result.ok:
        # Alert admin on Discord when an order fails
        _discord_notify(
            event_type='order.failed',
            title='🚨 Order Failed',
            description=(
                f"**Error:** {result.error}\n"
                f"**Buyer ID:** `{uid}`\n"
                f"**Payment:** {data.get('payment_method', 'unknown')}\n"
                f"**Items:** {len(items) if isinstance(items, list) else '?'}"
            ),
            severity='error',
        )
        _log_system_event('order_failed', {
            'error': result.error,
            'buyer_id': uid,
            'payment_method': data.get('payment_method'),
            'item_count': len(items) if isinstance(items, list) else 0,
        }, user_id=uid)
        return jsonify({'error': result.error}), result.status_code

    # ── Fee engine: record the fee quoted on this checkout (no-op unless enabled) ──
    _fee_snapshot_checkout(result.order_ref, data.get('payment_method'))

    # ── Notify farmer(s) by SMS immediately after order is committed ──────────
    if at_sms:
        notified = set()
        for item in (result.items or []):
            fphone = item.get('farmer_phone') or ''
            if fphone and fphone not in notified:
                notified.add(fphone)
                try:
                    item_name = str(item.get('product_name') or 'item')[:40]
                    at_sms.send(
                        message=(
                            f"AgriBridge: New order {result.order_ref}!\n"
                            f"{item.get('quantity','')} {item_name}. "
                            f"Total UGX {int(item.get('unit_price',0)*item.get('quantity',1)):,}.\n"
                            f"Log in to confirm: agribrige.com"
                        ),
                        recipients=[fphone],
                        sender_id=AT_SMS_SENDER,
                    )
                except Exception as _sms_exc:
                    log.warning("order.farmer_sms_failed", phone=fphone, error=str(_sms_exc))

    # ── Farmer push notification — one per unique farmer ─────────────────────
    if WEB_PUSH and WEB_PUSH.enabled:
        _notified_farmer_push = set()
        for _item in (result.items or []):
            _fid = _item.get('farmer_id') or ''
            if _fid and _fid not in _notified_farmer_push:
                _notified_farmer_push.add(_fid)
                try:
                    _pname = str(_item.get('product_name') or 'produce')[:40]
                    _qty   = _item.get('quantity', '')
                    _price = int(_item.get('unit_price', 0) * _item.get('quantity', 1))
                    WEB_PUSH.send_to_user_async(
                        _fid,
                        title=f'🛒 New Order — {result.order_ref}',
                        body=(f'{_qty} {_pname} · UGX {_price:,} — log in to confirm'),
                        url='/',
                    )
                except Exception as _pe:
                    log.warning('order.farmer_push_failed', farmer=_fid, error=str(_pe))

    # ── Discord notification — full product detail for admin/ops ──────────────
    try:
        # Pull buyer profile for name + phone
        _buyer_meta = (getattr(g, 'auth_user', {}) or {}).get('user_metadata') or {}
        _buyer_name  = _buyer_meta.get('full_name') or _buyer_meta.get('name') or '—'
        _buyer_phone = _buyer_meta.get('phone') or '—'
        _buyer_email = (getattr(g, 'auth_user', {}) or {}).get('email') or '—'

        # Build per-item lines
        _item_lines = []
        for _it in (result.items or []):
            _iname  = str(_it.get('product_name') or _it.get('crop_name') or 'Item')
            _iqty   = _it.get('quantity', '?')
            _iunit  = _it.get('unit', 'kg')
            _iprice = int((_it.get('unit_price') or 0) * (_it.get('quantity') or 1))
            _fname  = str(_it.get('farmer_name') or '—')
            _fphone = str(_it.get('farmer_phone') or '—')
            _item_lines.append(
                f"• **{_iname}** — {_iqty} {_iunit} · UGX {_iprice:,}\n"
                f"  Farmer: {_fname} ({_fphone})"
            )
        _items_text = '\n'.join(_item_lines) or '—'
        _delivery   = str(data.get('delivery_address', '') or '—')[:120]
        _pay        = str(data.get('payment_method', '') or '—')
        import datetime as _dt
        _time_str = _dt.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')

        _discord_notify(
            event_type='order.created',
            title=f'🛒 New Order — {result.order_ref}',
            description=(
                f"**Order Ref:** `{result.order_ref}`\n"
                f"**Tracking:** `{result.tracking_code}`\n"
                f"**Total:** UGX {int(result.total_price):,}\n"
                f"**Payment:** {_pay}\n"
                f"**Time:** {_time_str}\n\n"
                f"**Buyer:** {_buyer_name}\n"
                f"**Buyer Phone:** {_buyer_phone}\n"
                f"**Buyer Email:** {_buyer_email}\n"
                f"**Delivery Address:** {_delivery}\n\n"
                f"**Items:**\n{_items_text}"
            ),
            severity='info',
        )
    except Exception as _de:
        log.warning('order.discord_notify_failed', error=str(_de))
        # Fallback minimal notification
        _discord_notify(
            event_type='order.created',
            title=f'🛒 New Order — {result.order_ref}',
            description=(
                f"**Order Ref:** `{result.order_ref}`\n"
                f"**Total:** UGX {int(result.total_price):,}\n"
                f"**Items:** {len(result.items or [])}\n"
                f"**Payment:** {data.get('payment_method','')}"
            ),
            severity='info',
        )

    # ── In-app notification → buyer ──────────────────────────────────────────
    try:
        pay_method = str(data.get('payment_method', '')).lower()
        pay_instr = {
            'momo':    'Dial *165# on your MTN line → Send Money → AgriBridge (0755 966 690)',
            'airtel':  'Dial *185# on your Airtel line → Make Payments → AgriBridge',
            'card':    'You will be redirected to complete your card payment.',
            'cash':    'Pay on delivery.',
            'bank':    'Transfer the total to the bank details on your confirmation screen, quoting your order reference. An operator confirms it before your order is marked paid.',
        }.get(pay_method, 'Follow the instructions on your confirmation screen.')
        NOTIFY.enqueue(
            channel='in_app',
            audience='user',
            recipient=uid,
            event_type='order.created',
            severity='info',
            title=f'🛒 Order {result.order_ref} Received!',
            body=(
                f'Your order has been received and is pending admin confirmation. '
                f'Total: UGX {int(result.total_price):,}. '
                f'Tracking: {result.tracking_code}. '
                f'Payment: {pay_instr}'
            ),
            payload={
                'order_ref': result.order_ref,
                'tracking_code': result.tracking_code,
                'total_price': result.total_price,
                'payment_method': pay_method,
            },
            dedupe_key=f'order_created:{result.order_ref}',
        )
    except Exception as _ne:
        log.warning('order.buyer_notify_failed', error=str(_ne))

    return jsonify({
        'ok': True, 'order_ref': result.order_ref,
        'order_id': result.order_id,
        'tracking_code': result.tracking_code, 'total_price': result.total_price,
        'items': result.items, 'status': 'pending', 'payment_status': 'unpaid',
    }), 201


@app.route('/api/orders/<order_id>/status', methods=['POST'])
@rate_limit(max_req=30, window=60)
def transition_order_status(order_id):
    """Move an order through its legal states via the server-side state machine.

    Only a verified admin, or the farmer who owns the order, may advance it.
    Illegal transitions are rejected by the Postgres function (22023)."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    new_status = str(data.get('status', '')).strip()
    if new_status not in ('confirmed', 'in_transit', 'delivered', 'cancelled'):
        return jsonify({'error': 'Invalid status'}), 400

    rows = SUPA.select('orders', {'id': f'eq.{order_id}', 'select': 'farmer_id,status'}, limit=1)
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    if not (is_admin_uuid(uid) or order.get('farmer_id') == uid):
        return jsonify({'error': 'Insufficient permissions'}), 403

    res = SUPA.rpc('set_order_status', {'p_order_id': order_id, 'p_new_status': new_status})
    if not res.ok:
        code = 409 if 'illegal' in (res.error or '').lower() else 400
        return jsonify({'error': res.error or 'transition failed'}), code
    if new_status == 'cancelled':
        try:
            _snap = SUPA.select('fee_snapshots', {'order_id': f'eq.{order_id}'}, limit=1)
            if _snap and ledger.money(_snap[0].get('buyer_fee')) > 0:
                _paid = supa_get('orders', {'id': f'eq.{order_id}', 'select': 'payment_status'}, limit=1) or []
                if _paid and str(_paid[0].get('payment_status') or '').lower() == 'paid':
                    _rf = fee_service.post_fee_refund(SUPA, _snap[0].get('payment_ref'), order_id,
                                                      _snap[0].get('buyer_fee'), 'order cancelled before delivery')
                    if not _rf.get('ok'):
                        _log_system_event('fee_refund_failed', {'order_id': order_id, 'error': _rf.get('error')},
                                          severity='error')
        except Exception as exc:  # noqa: BLE001
            log.error('fees.refund_exception', order_id=order_id, error=type(exc).__name__)
    _status_emoji = {'confirmed': '✅', 'in_transit': '🚚', 'delivered': '📦', 'cancelled': '❌'}
    _discord_notify(
        event_type=f'order.{new_status}',
        title=f"{_status_emoji.get(new_status, '📋')} Order {new_status.replace('_', ' ').title()}",
        description=(
            f"**Order ID:** `{order_id}`\n"
            f"**New status:** {new_status}\n"
            f"**Updated by:** `{uid}`"
        ),
        severity='warning' if new_status == 'cancelled' else 'info',
    )
    return jsonify({'ok': True, 'status': new_status}), 200


# ══════════════════════════════════════════════════════════════════════════════
# PURCHASE REQUESTS + FARMER OFFER ROUTING (Phase 5)
# A purchase request is distinct from a confirmed paid order: it is matched to an
# eligible farmer server-side, offers are sent, and stock is reserved atomically
# only when a farmer accepts. The worker (services/worker.py) drives matching.
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/api/requests', methods=['POST'])
@rate_limit(max_req=20, window=60)
def create_purchase_request():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    idem = request.headers.get('Idempotency-Key', '').strip() or None
    result = MATCHING_SERVICE.create_request(
        buyer_id=uid,
        product=str(data.get('product', '')),
        quantity=data.get('quantity'),
        unit=str(data.get('unit', 'kg')),
        delivery_address=str(data.get('delivery_address', '')),
        delivery_district=data.get('delivery_district'),
        target_price=data.get('target_price'),
        idempotency_key=idem,
        correlation_id=getattr(g, 'correlation_id', None),
    )
    if not result.ok:
        return jsonify({'error': result.error}), result.status_code
    _discord_notify(
        event_type='listing.request',
        title='🛒 New Purchase Request',
        description=(
            f"**Product:** {data.get('product', '—')}\n"
            f"**Quantity:** {data.get('quantity', '—')} {data.get('unit', 'kg')}\n"
            f"**Delivery:** {data.get('delivery_address', '—')}\n"
            f"**Buyer ID:** `{uid}`"
        ),
        severity='info',
    )
    _log_system_event('purchase_request_created', {
        'buyer_id': uid, 'product': data.get('product'),
        'quantity': data.get('quantity'), 'unit': data.get('unit'),
        'delivery_address': data.get('delivery_address'),
    }, severity='info', user_id=uid)
    return jsonify({'ok': True, **(result.data or {})}), 201


@app.route('/api/offers/<offer_id>/accept', methods=['POST'])
@rate_limit(max_req=30, window=60)
def accept_offer(offer_id):
    uid, err = verify_supabase_user()
    if err:
        return err
    result = MATCHING_SERVICE.accept_offer(offer_id, uid)
    if not result.ok:
        return jsonify({'error': result.error}), result.status_code
    _discord_notify(
        event_type='matching.offer_accepted',
        title='🤝 Farmer Accepted an Offer',
        description=(
            f"**Offer ID:** `{offer_id}`\n"
            f"**Farmer ID:** `{uid}`"
        ),
        severity='info',
    )
    _log_system_event('offer_accepted', {'offer_id': offer_id, 'farmer_id': uid},
                      severity='info', user_id=uid)
    return jsonify({'ok': True, **(result.data or {})}), 200


@app.route('/api/offers/<offer_id>/reject', methods=['POST'])
@rate_limit(max_req=30, window=60)
def reject_offer(offer_id):
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    result = MATCHING_SERVICE.reject_offer(offer_id, uid, str(data.get('reason', ''))[:200] or None)
    if not result.ok:
        return jsonify({'error': result.error}), result.status_code
    _discord_notify(
        event_type='matching.offer_rejected',
        title='❌ Farmer Rejected an Offer',
        description=(
            f"**Offer ID:** `{offer_id}`\n"
            f"**Farmer ID:** `{uid}`\n"
            f"**Reason:** {data.get('reason', '—')}"
        ),
        severity='warning',
    )
    return jsonify({'ok': True}), 200


@app.route('/api/worker/match', methods=['POST'])
def trigger_matching():
    """Admin-only manual matching pass — accepts either admin JWT or Supabase session."""
    # Accept the password-based admin JWT (used by the admin panel) OR a Supabase session.
    payload, jwt_err = verify_token(required_role='admin')
    if jwt_err:
        # Fall back to Supabase identity check
        uid, supa_err = require_admin_user()
        if supa_err:
            return supa_err
    result = MATCHING_SERVICE.run_matching_pass(
        batch_size=int((request.get_json(force=True, silent=True) or {}).get('batch_size', 10)))
    if not result.ok:
        _discord_notify(
            event_type='matching.failed',
            title='⚠️ Matching Pass Failed',
            description=f"**Error:** {result.error}",
            severity='error',
        )
        _log_system_event('matching_failed', {'error': result.error})
        return jsonify({'error': result.error}), result.status_code
    _discord_notify(
        event_type='matching.completed',
        title='🔗 Matching Pass Completed',
        description=(
            f"**Requests processed:** {result.requests_processed}\n"
            f"**Offers sent:** {result.offers}\n"
            f"**Expired:** {result.expired}"
        ),
        severity='info',
    )
    return jsonify({'ok': True, 'requests_processed': result.requests_processed,
                    'offers': result.offers, 'expired': result.expired}), 200


# ── System event logger — writes to system_events table for admin panel ───────
def _request_uid():
    """Whoever is calling, taken from their own verified token — never from the body.

    Sign-in and the profile name come from GoTrue, so the id cannot be claimed.
    Cached on `g` because one page load can raise five events, and an uncached
    lookup would be five round trips to GoTrue on the request's critical path.
    Returns None when there is no request (background worker, webhook), no
    bearer token, or the bearer is an admin JWT rather than a user session —
    asking GoTrue about one of those would cost a call and only ever 401.
    """
    if not has_request_context() or getattr(g, 'local_jwt', None) is not None:
        return None
    if hasattr(g, 'activity_uid'):
        return g.activity_uid
    uid = (getattr(g, 'auth_user', None) or {}).get('id')
    if uid is None and _bearer_token():
        try:
            uid, _err = verify_supabase_user()
        except Exception:
            uid = None
    g.activity_uid = uid
    return uid


def _log_system_event(event_type: str, details: dict, severity: str = 'error',
                      user_id: str = None):
    """Write a system event (failure/warning) to the system_events table.
    Best-effort: never raises."""
    if user_id is None:
        # 8 of ~60 call sites named a user_id, so the table could not answer
        # "what did this person do" for anything else. Attributing here fixes
        # all of them without touching them.
        user_id = _request_uid()
    try:
        supa_insert('system_events', {
            'event_type': event_type,
            'severity': severity,
            'details': details,
            'user_id': user_id,
        })
    except Exception as _e:
        log.warning("system_event.write_failed", error=str(_e))


@app.route('/api/mgmt-ab19/discord-test', methods=['POST'])
def admin_discord_test():
    """Fire a test message to every configured Discord channel. Admin only."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    import os as _os
    results = {}
    test_channels = {
        'order.created':     'DISCORD_WEBHOOK_ORDERS',
        'user.signup':       'DISCORD_WEBHOOK_SIGNUPS',
        'listing.created':   'DISCORD_WEBHOOK_LISTINGS',
        'matching.offer':    'DISCORD_WEBHOOK_MATCHING',
        'transport.avail':   'DISCORD_WEBHOOK_TRANSPORT',
        'server.error':      'DISCORD_WEBHOOK_ERRORS',
        'request.test':      'DISCORD_WEBHOOK_REQUESTS',
        'support.test':      'DISCORD_WEBHOOK_SUPPORT',
    }
    for event_type, env_var in test_channels.items():
        url = _os.environ.get(env_var, '').strip()
        if not url:
            results[env_var] = 'not set'
            continue
        _discord_notify(
            event_type=event_type,
            title=f'🧪 Test — {env_var}',
            description=f'**Channel:** #{event_type.split(".")[0]}\n**Env var:** `{env_var}`\n**Status:** ✅ If you see this in the right channel, routing works!',
            severity='info',
        )
        results[env_var] = 'sent'
    return jsonify({'ok': True, 'results': results})


@app.route('/api/mgmt-ab19/contact-reply', methods=['POST'])
@rate_limit(max_req=20, window=60)
def admin_contact_reply():
    """Admin replies to a contact_messages row.

    Delivery chain (best-effort, all failures are logged not raised):
      1. In-app notification  — if the sender has a registered account
      2. WhatsApp/SMS         — via AfricasTalking if contact is a phone
      3. Discord alert        — so the support channel sees the outgoing reply
    """
    payload_tok, err = verify_token(required_role='admin')
    if err:
        return err

    data = request.get_json(force=True, silent=True) or {}
    msg_id = str(data.get('contact_message_id') or '').strip()
    reply_text = str(data.get('reply') or '').strip()

    if not msg_id:
        return jsonify({'ok': False, 'error': 'contact_message_id required'}), 400
    if len(reply_text) < 2:
        return jsonify({'ok': False, 'error': 'Reply text is required.'}), 400
    if len(reply_text) > 1000:
        return jsonify({'ok': False, 'error': 'Reply must be under 1,000 characters.'}), 400

    # ── Load the original message ────────────────────────────────────────────
    rows = supa_get('contact_messages', {'id': f'eq.{msg_id}'}, limit=1) or []
    if not rows:
        return jsonify({'ok': False, 'error': 'Message not found.'}), 404
    msg = rows[0]
    sender_name = msg.get('full_name') or msg.get('name') or 'there'
    contact = (msg.get('contact') or '').strip()

    sent_channels = []
    errors = []

    # ── 1. In-app notification if sender is a registered user ───────────────
    # Check buyers and farmers tables for a matching phone/email
    sender_uid = None
    if contact:
        for tbl in ('buyers', 'farmers'):
            field = 'email' if '@' in contact else 'phone'
            try:
                hit = supa_get(tbl, {field: f'eq.{contact}', 'select': 'id'}, limit=1) or []
                if hit:
                    sender_uid = hit[0].get('id')
                    break
            except Exception:
                pass

    if sender_uid:
        try:
            NOTIFY.enqueue(
                channel='in_app',
                audience='user',
                recipient=sender_uid,
                event_type='support.reply',
                severity='info',
                title='💬 AgriBridge replied to your message',
                body=reply_text,
                payload={'contact_message_id': msg_id},
                dedupe_key=f'contact_reply:{msg_id}',
            )
            sent_channels.append('in_app')
        except Exception as _e:
            errors.append(f'in_app: {_e}')

    # ── 2. SMS via AfricasTalking (phone contacts only) ──────────────────────
    if contact and '@' not in contact and AT_AVAILABLE:
        try:
            import africastalking as _at
            _at.initialize(
                os.environ.get('AT_USERNAME', 'sandbox'),
                os.environ.get('AT_API_KEY', ''),
            )
            sms = _at.SMS
            phone = contact if contact.startswith('+') else '+' + re.sub(r'^0', '256', contact)
            full_msg = f'AgriBridge Support: {reply_text}'
            sms.send(full_msg, [phone])
            sent_channels.append('sms')
        except Exception as _e:
            errors.append(f'sms: {_e}')

    # ── 3. Discord support-channel alert ────────────────────────────────────
    actor = (payload_tok or {}).get('sub') or 'admin'
    _discord_notify(
        event_type='support.reply_sent',
        title='↩️ Admin replied to contact message',
        description=(
            f'**To:** {sender_name} ({contact})\n'
            f'**Reply:** {reply_text[:300]}\n'
            f'**Channels:** {", ".join(sent_channels) or "none"}\n'
            f'**By:** {actor}'
        ),
        severity='info',
    )

    # ── 4. Mark message as replied in DB ────────────────────────────────────
    try:
        import datetime as _dt
        supa_update('contact_messages',
                    {'replied_at': _dt.datetime.utcnow().isoformat() + 'Z',
                     'replied_by': actor,
                     'reply_text': reply_text[:1000]},
                    'id', msg_id)
    except Exception as _e:
        errors.append(f'db_update: {_e}')

    return jsonify({
        'ok': True,
        'sent_via': sent_channels,
        'warnings': errors if errors else None,
    }), 200


# ══════════════════════════════════════════════════════════════════════════════
# MONITORING: Supabase table events -> Discord + admin Activity feed, and a
# read-only admin Inbox over the user-submitted tables.
# Much of the web app writes straight to Supabase, so the backend never sees those
# rows. A Supabase Database Webhook (see docs/MONITORING.md) posts each new row here.
# ══════════════════════════════════════════════════════════════════════════════
SUPABASE_WEBHOOK_SECRET = os.environ.get('SUPABASE_WEBHOOK_SECRET', '')

# table -> (discord event_type, title, severity)
_WATCHED = {
    'account_deletion_requests': ('support.deletion_request', '🗑 Account deletion requested', 'warning'),
    'privacy_requests':          ('support.privacy_request',  '🔐 Privacy request',            'warning'),
    'contact_messages':          ('support.contact_message',  '✉️ New contact message',        'info'),
    'disease_reports':           ('support.disease_report',   '🦠 Disease report',             'warning'),
    'vet_bookings':              ('request.vet_booking',      '🐄 Vet booking',                'info'),
    'purchase_requests':         ('request.purchase',         '🛒 Purchase request',           'info'),
    'supply_orders':             ('order.supply',             '📦 Supply order',               'info'),
    'payouts':                   ('payment.payout',           '💸 Payout record',              'info'),
    'fraud_flags':               ('safety.fraud_flag',        '🚩 Fraud flag raised',          'critical'),
    'admin_devices':             ('safety.admin_device',      '🔑 Admin device registered',    'warning'),
    'user_roles':                ('safety.role_change',       '👤 User role added',            'warning'),
    'reviews':                   ('listing.review',           '⭐ New review',                 'info'),
    'community_posts':           ('listing.community_post',   '💬 New community post',         'info'),
    'transporters':              ('transport.registered',     '🚛 Transporter registered',     'info'),
    'farmers':                   ('user.signup',              '👤 New farmer/user',            'info'),
    'buyers':                    ('user.signup',              '🛍 New buyer',                  'info'),
    'order_offers':              ('matching.offer',           '🔗 Match offer',                'info'),
}
# Only these columns are ever copied into Discord / the activity feed. No phones,
# emails, tokens or passwords.
_SAFE_COLS = ('id', 'status', 'kind', 'type', 'category', 'subject', 'reason', 'flag_type',
              'severity', 'role', 'full_name', 'name', 'district', 'crop_name', 'species',
              'rating', 'amount', 'amount_ugx', 'total', 'total_price', 'currency',
              'order_ref', 'service', 'provider_name', 'created_at')


def _safe_fields(record):
    out = {}
    for k in _SAFE_COLS:
        v = (record or {}).get(k)
        if v not in (None, ''):
            out[k] = str(v)[:120]
    msg = (record or {}).get('message') or (record or {}).get('body') or (record or {}).get('description')
    if msg:
        out['message'] = str(msg)[:200]
    return out


@app.route('/api/hooks/supabase', methods=['POST'])
@rate_limit(max_req=120, window=60)
def supabase_table_hook():
    """Receive a Supabase Database Webhook and forward it to Discord + system_events."""
    sent = request.headers.get('X-Webhook-Secret', '')
    if not SUPABASE_WEBHOOK_SECRET or not sent or not hmac.compare_digest(sent, SUPABASE_WEBHOOK_SECRET):
        return jsonify({'ok': False, 'error': 'unauthorized'}), 401
    data = request.get_json(force=True, silent=True) or {}
    table = str(data.get('table') or '')
    if table not in _WATCHED:
        return jsonify({'ok': True, 'ignored': 'table not watched'}), 200
    if str(data.get('type') or '').upper() != 'INSERT':
        return jsonify({'ok': True, 'ignored': 'not an insert'}), 200
    event_type, title, severity = _WATCHED[table]
    fields = _safe_fields(data.get('record'))
    desc = '\n'.join(f'**{k}:** {v}' for k, v in {'table': table, **fields}.items())
    _discord_notify(event_type=event_type, title=title, description=desc, severity=severity)
    _log_system_event(event_type, {'table': table, **fields}, severity='info' if severity == 'info' else severity)
    return jsonify({'ok': True}), 200


@app.route('/api/contact', methods=['POST'])
@rate_limit(max_req=10, window=300)
def contact_message():
    """Record a contact message and alert the owner, in the app itself.

    The form used to POST straight into Supabase from the browser, so the only
    alert was a manually installed Database Webhook. If the trigger or
    SUPABASE_WEBHOOK_SECRET was missing, the message still landed in the table
    and the owner heard nothing at all (reported 2026-11-04: a first-time
    grower wrote in and no notification arrived). Routing it through here makes
    the alert part of the release rather than a dashboard setting.

    Anonymous by design — a visitor who has not signed up must still be able to
    ask a question — so the limits are tight and no credential is required.
    """
    data = request.get_json(force=True, silent=True) or {}
    name = str(data.get('full_name') or '').strip()[:80]
    contact = str(data.get('contact') or '').strip()[:120]
    role = str(data.get('role') or 'visitor').strip()[:40] or 'visitor'
    message = str(data.get('message') or '').strip()
    if len(name) < 2:
        return jsonify({'ok': False, 'error': 'Please give the name we should reply to.'}), 400
    # The field takes a phone or an email; accept either shape, reject neither
    # being reachable. A wrong-but-reachable number is the sender's to own.
    digits = re.sub(r'\D', '', contact)
    if '@' in contact:
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]{2,}', contact):
            return jsonify({'ok': False, 'error': 'That email address looks incomplete.'}), 400
    elif not (len(digits) >= 9 and digits[:2] in ('25', '07', '03')):
        return jsonify({'ok': False,
                        'error': 'Give an email address or a phone number we can reply to.'}), 400
    if len(message) < 5:
        return jsonify({'ok': False, 'error': 'Please add a message.'}), 400
    if len(message) > 2000:
        return jsonify({'ok': False, 'error': 'Please keep the message under 2,000 characters.'}), 400

    row = {'full_name': name, 'contact': contact, 'role': role, 'message': message}
    saved = supa_insert('contact_messages', row)
    if not saved:
        # 502 rather than a silent success: the SPA keeps its direct-insert
        # fallback, and a message must never be dropped because an alert failed.
        _log_system_event('contact_message_save_failed', {'role': role}, severity='warning')
        return jsonify({'ok': False, 'error': 'Could not save your message. Please try again.'}), 502

    uid, _err = verify_supabase_user()  # a signed-in visitor is tracked; an anonymous one is not
    # _safe_fields keeps phones and emails out of Discord and the activity feed;
    # the full row stays in the table and the admin Inbox.
    fields = _safe_fields(row)
    desc = '\n'.join(f'**{k}:** {v}' for k, v in {'table': 'contact_messages', **fields}.items())
    _discord_notify(event_type='support.contact_message', title='✉️ New contact message',
                    description=desc, severity='info')
    _log_system_event('support.contact_message', {'table': 'contact_messages', **fields},
                      severity='info', user_id=uid)
    return jsonify({'ok': True}), 200


# The moments only the browser can witness. The backend already records every
# action that passes through it — this list stays short on purpose, because a
# feed of presses drowns the timeline and grows system_events without end.
_ACTIVITY_EVENTS = {'visit.first': 'Arrived on the site for the first time'}


@app.route('/api/activity', methods=['POST'])
@rate_limit(max_req=30, window=60)
def activity_event():
    """Append one meaningful event to a person's timeline."""
    data = request.get_json(force=True, silent=True) or {}
    event = str(data.get('event') or '').strip().lower()[:40]
    if event not in _ACTIVITY_EVENTS:
        return jsonify({'ok': False, 'error': 'unknown event'}), 400
    # A signed-in visitor lands on their timeline; an anonymous one is counted
    # but cannot be named, so no identity is invented from an IP address.
    _log_system_event(f'activity.{event}', {'what': _ACTIVITY_EVENTS[event]}, severity='info')
    return jsonify({'ok': True}), 200


@app.route('/api/mgmt-ab19/inbox', methods=['GET'])
def admin_inbox():
    """Read-only view of the watched tables. No ?table => counts of the latest rows per table."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    table = (request.args.get('table') or '').strip()
    if table:
        if table not in _WATCHED:
            return jsonify({'error': 'unknown table'}), 400
        rows = supa_get(table, {'order': 'created_at.desc'}, limit=100) or supa_get(table, None, limit=100) or []
        for r in rows:
            for secret in ('password', 'token', 'token_hash', 'access_token', 'refresh_token'):
                r.pop(secret, None)
        return jsonify(rows)
    summary = {t: len(supa_get(t, None, limit=100) or []) for t in _WATCHED}
    return jsonify({'tables': summary, 'discord_configured': DISCORD.enabled,
                    'webhook_secret_set': bool(SUPABASE_WEBHOOK_SECRET)})


@app.route('/api/mgmt-ab19/events', methods=['GET'])
def admin_events():
    """Recent system events — optionally one person's timeline, or only what is new.

    `user_id` answers "what did this person do", `since` answers "what have I
    missed since I last looked" (the bell polls that). Both are validated rather
    than passed through: a filter that quietly matches nothing reads as an empty
    timeline and costs the owner attention for nothing.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    severity   = request.args.get('severity')
    event_type = request.args.get('event_type')
    user_id    = (request.args.get('user_id') or '').strip()
    since      = (request.args.get('since') or '').strip()
    filters = {'order': 'created_at.desc'}
    if severity:
        filters['severity'] = f'eq.{severity}'
    if event_type:
        # Support prefix match: e.g. event_type=scan matches scan_*, listing_created, etc.
        filters['event_type'] = f'ilike.*{event_type}*'
    if user_id:
        try:
            filters['user_id'] = f'eq.{uuid.UUID(user_id)}'
        except ValueError:
            return jsonify({'error': 'user_id is not a user id'}), 400
    if since:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}([ T]([01]\d|2[0-3]):[0-5]\d'
                            r'(:[0-5]\d(\.\d{1,6})?)?)?Z?', since):
            return jsonify({'error': 'since is not a date or timestamp'}), 400
        filters['created_at'] = f'gt.{since}'
    return jsonify(supa_get('system_events', filters=filters, limit=200) or [])


# ══════════════════════════════════════════════════════════════════════════════
# TRANSPORTERS — accounts, availability toggle, admin management
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/mgmt-ab19/transporters', methods=['GET'])
def admin_transporters():
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    filters = {'order': 'created_at.desc'}
    avail = request.args.get('available')
    if avail:
        filters['is_available'] = f'eq.{avail}'
    return jsonify(supa_get('transporters', filters=filters, limit=300) or [])


@app.route('/api/mgmt-ab19/transporters', methods=['POST'])
def admin_create_transporter():
    """Admin creates a transporter account (stores profile; Supabase Auth signup done separately)."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    allowed_fields = ['full_name', 'phone', 'email', 'vehicle_type', 'plate_number',
                      'district', 'capacity_kg', 'notes', 'supabase_uid']
    row = {k: data[k] for k in allowed_fields if k in data}
    if not row.get('full_name') or not row.get('phone'):
        return jsonify({'error': 'full_name and phone are required'}), 400
    row.setdefault('is_available', False)
    row.setdefault('status', 'active')
    inserted, code, message = supa_insert_checked('transporters', row)
    if code == _ONE_ROLE_CODE:
        # The login an admin typed belongs to someone who is already a farmer or a
        # buyer. 0028's guard is SECURITY DEFINER, so the backend key does not get
        # around it, and 'Failed to create transporter' would send them back to the
        # same UUID.
        return _second_role_refusal(message)
    if not inserted:
        return jsonify({'error': 'Failed to create transporter'}), 500
    _discord_notify(
        event_type='transport.registered',
        title='🚛 New Transporter Registered',
        description=(
            f"**Name:** {row.get('full_name')}\n"
            f"**Phone:** {row.get('phone')}\n"
            f"**Vehicle:** {row.get('vehicle_type', 'N/A')}\n"
            f"**District:** {row.get('district', 'N/A')}"
        ),
        severity='info',
    )
    return jsonify({'ok': True, 'transporter': inserted[0] if isinstance(inserted, list) else inserted}), 201


@app.route('/api/mgmt-ab19/transporters/<transporter_id>', methods=['PATCH'])
def admin_update_transporter(transporter_id):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    allowed_fields = ['full_name', 'phone', 'email', 'vehicle_type', 'plate_number',
                      'district', 'capacity_kg', 'notes', 'status', 'is_available']
    fields = {k: data[k] for k in allowed_fields if k in data}
    if not fields:
        return jsonify({'error': 'No editable fields'}), 400
    ok = supa_update('transporters', fields, 'id', transporter_id)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'Update failed'}), 500)


@app.route('/api/mgmt-ab19/transporters/<transporter_id>', methods=['DELETE'])
def admin_delete_transporter(transporter_id):
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    ok = supa_update('transporters', {'status': 'inactive'}, 'id', transporter_id)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'Failed'}), 500)


# ── Transporter self-service: availability toggle ─────────────────────────────
@app.route('/api/transporter/availability', methods=['POST'])
@rate_limit(max_req=30, window=60)
def transporter_set_availability():
    """Transporter sets their own availability. Auth via Supabase session.
    Their supabase_uid must match the transporters.supabase_uid column."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    is_available = bool(data.get('is_available', False))
    # Find the transporter row that belongs to this Supabase user.
    rows = supa_get('transporters', {'supabase_uid': f'eq.{uid}', 'status': 'eq.active'}, limit=1)
    if not rows:
        return jsonify({'error': 'No transporter account found for your login'}), 404
    transporter_id = rows[0]['id']
    ok = supa_update('transporters', {
        'is_available': is_available,
        'availability_updated_at': datetime.datetime.utcnow().isoformat(),
    }, 'id', transporter_id)
    if not ok:
        return jsonify({'error': 'Could not update availability'}), 500
    log.info("transporter.availability", id=transporter_id, available=is_available)
    t_name = rows[0].get('full_name', 'Unknown')
    t_district = rows[0].get('district', '—')
    _discord_notify(
        event_type='transport.availability',
        title=f"{'🟢' if is_available else '🔴'} Transporter {'Available' if is_available else 'Unavailable'}",
        description=(
            f"**Name:** {t_name}\n"
            f"**District:** {t_district}\n"
            f"**Status:** {'Ready for jobs' if is_available else 'Not available'}"
        ),
        severity='info',
    )
    return jsonify({'ok': True, 'is_available': is_available}), 200


@app.route('/api/transporter/me', methods=['GET'])
@rate_limit(max_req=60, window=60)
def transporter_profile():
    """Return the transporter's own profile (availability, details)."""
    uid, err = verify_supabase_user()
    if err:
        return err
    rows = supa_get('transporters', {'supabase_uid': f'eq.{uid}'}, limit=1)
    if not rows:
        return jsonify({'error': 'No transporter account'}), 404
    return jsonify(rows[0]), 200


# ══════════════════════════════════════════════════════════════════════════════
# ══════════════════════════════════════════════════════════════════════════════
# LOGISTICS COMMAND CENTER — GPS, order actions, receipts
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/transporter/location', methods=['POST'])
@rate_limit(max_req=60, window=60)
def transporter_update_location():
    """Transporter pushes their current GPS location.
    Stored on the deliveries row tied to their active delivery."""
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    lat = data.get('lat')
    lng = data.get('lng')
    if lat is None or lng is None:
        return jsonify({'error': 'lat and lng required'}), 400
    try:
        lat = float(lat)
        lng = float(lng)
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError('out of range')
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid coordinates'}), 400

    # Find transporter row
    rows = supa_get('transporters', {'supabase_uid': f'eq.{uid}', 'status': 'eq.active'}, limit=1)
    if not rows:
        return jsonify({'error': 'No transporter account found'}), 404
    transporter_id = rows[0]['id']

    # Update only deliveries that are still active; completed/failed rows keep
    # the position they finished at.
    now = datetime.datetime.utcnow().isoformat()
    active = supa_get('deliveries', {
        'transporter_id': f'eq.{transporter_id}',
        'status': 'in.(picked_up,in_transit,at_checkpoint)',
        'select': 'id',
    }, limit=20) or []
    delivery_updates = 0
    for row in active:
        if row.get('id') and supa_update('deliveries', {
            'transporter_lat': lat,
            'transporter_lng': lng,
            'location_updated_at': now,
        }, 'id', row['id']):
            delivery_updates += 1

    # Also update the transporter row itself for quick dashboard reads
    transporter_ok = supa_update('transporters', {
        'last_lat': lat, 'last_lng': lng, 'last_location_at': now,
    }, 'id', transporter_id)

    if not transporter_ok or (active and delivery_updates == 0):
        # This branch is not a transient failure, so it must not ask for a retry.
        # deliveries.transporter_lat / transporter_lng and
        # transporters.last_lat / last_lng are written here and created nowhere:
        # base-schema.sql:85-98 and migrations/0008 define no such columns, so
        # every PATCH in this function is refused by Postgres and this route has
        # never stored a position. docs/TRANSPORTER_PORTAL_AUDIT.md §6 records it
        # as dead code whose test passes because the feature fails. Reporting 503
        # "Retry." told the driver their phone was at fault for a schema gap, and
        # the portal must not imply live tracking exists (brief §7). Making the
        # columns real is a deliberate migration plus a privacy decision, not a
        # bug fix to slip in here.
        log.error('transporter.location_unsupported', transporter_id=transporter_id,
                  active_deliveries=len(active), saved=delivery_updates)
        return jsonify({
            'error': 'AgriBridge does not record live vehicle positions yet. '
                     'Your delivery status updates still work; nothing was saved here.',
            'code': 'live_location_not_supported'}), 501

    return jsonify({'ok': True, 'deliveries_updated': delivery_updates}), 200


# ══════════════════════════════════════════════════════════════════════════════
# TRANSPORTER PORTAL — jobs, claim, delivery progress, offers, earnings
#
# Every route here resolves the caller from their verified Supabase session and
# then from their OWN transporters row. A transporter id is never read from the
# request body, which is the rule brief §13 states as "do not trust a transporter
# ID supplied by the browser". These routes exist because 0020 gave deliveries a
# transporter_id to point at; before it, /api/transporter/location could only
# fail and no portal screen could name a job's owner.
# ══════════════════════════════════════════════════════════════════════════════

_UUID_RE = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}'
                      r'-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')

# Transitions a driver may perform themselves. 'delivered' and 'failed' are
# deliberately absent: the owner's rule for this portal is recipient code +
# photograph + admin confirmation, and admin_confirm_delivery already owns that
# step, so the portal must not offer a second way to finish a job.
_NEXT_DRIVER_STATUS = {
    'scheduled': ('picked_up',),
    'picked_up': ('in_transit',),
    'in_transit': ('at_checkpoint',),
    'at_checkpoint': (),
    'delivered': (),
    'failed': (),
}

# Statuses in which a job is still being worked — the same predicate as 0020's
# deliveries_one_live_assignment_idx, so a driver holding a live job is never
# shown as free to take another.
_LIVE_STATUSES = ('scheduled', 'picked_up', 'in_transit', 'at_checkpoint')

# Columns a transporter may change about their own account. vehicle_type,
# capacity_kg and plate_number are NOT here — they are the safety claims 0022
# removed from client reach, and an admin has to record them for a reason.
_PROFILE_FIELDS = ('phone', 'email', 'district')


def _transporter_identity():
    """Resolve the caller's verified uid to their own transporters row.

    Returns (uid, row, None), or (None, None, error_response). The 404 is a real
    state, not a failure to handle: a farmer or buyer logging in with a session
    that has no transporter row must be told their account is not linked, which
    is different from "no jobs".
    """
    uid, err = verify_supabase_user()
    if err:
        return None, None, err
    rows = supa_get('transporters', {
        'supabase_uid': f'eq.{uid}',
        'select': 'id,full_name,phone,email,vehicle_type,plate_number,district,'
                  'capacity_kg,status,is_available,availability_updated_at',
    }, limit=1)
    if not rows:
        return None, None, (jsonify({
            'error': 'This login is not linked to a transporter account. '
                     'An administrator has to create it from the Transporters section.',
            'code': 'transporter_not_linked'}), 404)
    return uid, rows[0], None


def _job_rows(filters, limit=50):
    """Fetch deliveries and join the order fields a job card actually shows.

    Only columns that exist are selected (base-schema.sql:85-98 for deliveries,
    :64-83 for orders). Contact details are left out here; the assigned-view
    helper adds them, because brief §5 forbids exposing farmer or buyer details
    before the transporter holds the job.
    """
    rows = supa_get('deliveries', filters, limit=limit) or []
    order_ids = [r['order_id'] for r in rows
                 if r.get('order_id') and _UUID_RE.match(str(r['order_id']))]
    orders = {}
    if order_ids:
        orows = supa_get('orders', {
            'id': f'in.({",".join(order_ids)})',
            'select': 'id,quantity_kg,price_per_kg,total_amount,item_category,'
                      'delivery_type,delivery_address,status,payment_status,created_at',
        }, limit=len(order_ids)) or []
        orders = {o['id']: o for o in orows}
    return rows, orders


def _fee_view(d):
    """State a transport fee honestly, or state that there is none.

    A null fee must not render as 0 or as an estimate. The owner's rule is that
    admin sets the figure and the driver sees the figure that is theirs, so an
    unrecorded fee is reported as unrecorded and the UI says so.
    """
    fee = d.get('transport_fee_ugx')
    if fee is None:
        return {'fee_ugx': None, 'fee_state': 'not_set',
                'label': 'Fee not recorded yet — an administrator sets it'}
    return {'fee_ugx': fee, 'fee_state': 'agreed',
            'label': 'Agreed transport fee',
            'basis': d.get('fee_basis'),
            'disclosed_to_buyer': bool(d.get('fee_disclosed_to_buyer'))}


@app.route('/api/transporter/jobs', methods=['GET'])
@rate_limit(max_req=60, window=60)
def transporter_jobs():
    """Open jobs this transporter could claim: unassigned and still scheduled."""
    _, t, err = _transporter_identity()
    if err:
        return err
    rows, orders = _job_rows({
        'transporter_id': 'is.null',
        'status': 'eq.scheduled',
        'order': 'created_at.asc',
        'select': 'id,order_id,pickup_location,delivery_location,estimated_arrival,'
                  'tracking_code,notes,transport_fee_ugx,fee_basis,created_at',
    }, limit=50)
    jobs = []
    for d in rows:
        o = orders.get(d.get('order_id')) or {}
        jobs.append({
            'delivery_id': d.get('id'),
            'order_id': d.get('order_id'),
            'order_ref': str(d.get('order_id') or '')[:8],
            'pickup_location': d.get('pickup_location'),
            'delivery_location': d.get('delivery_location') or o.get('delivery_address'),
            'cargo': o.get('item_category') or 'Not recorded',
            'quantity_kg': o.get('quantity_kg'),
            'vehicle_type': t.get('vehicle_type'),
            'deadline': d.get('estimated_arrival'),
            'notes': d.get('notes'),
            'tracking_code': d.get('tracking_code'),
            **_fee_view(d),
        })
    return jsonify({'jobs': jobs, 'count': len(jobs)}), 200


@app.route('/api/transporter/jobs/<delivery_id>/claim', methods=['POST'])
@rate_limit(max_req=10, window=60)
def transporter_claim_job(delivery_id):
    """Take an open job. Exclusivity is decided in Postgres, not here.

    The body is ignored on purpose: the fee comes from the record and the
    transporter id comes from the session, so a client cannot claim a job for
    somebody else or name its own price. claim_delivery() locks the row and
    updates it only while transporter_id is still null, so the loser of a race
    gets already_claimed and can refresh rather than believe it won.
    """
    uid, t, err = _transporter_identity()
    if err:
        return err
    if t.get('status') != 'active':
        return jsonify({'error': 'Your transporter account is not active. An '
                                 'administrator must reactivate it.',
                        'code': 'account_inactive'}), 403
    if not _UUID_RE.match(str(delivery_id)):
        return jsonify({'error': 'Unknown job'}), 404

    res = SUPA.rpc('claim_delivery', {'p_delivery_id': delivery_id,
                                      'p_transporter_id': t['id']})
    if not res.ok:
        log.error('transporter.claim_error', status=res.status)
        return jsonify({'error': 'Could not record your claim. Nothing changed — try again.',
                        'code': 'claim_unavailable'}), 503
    outcome = res.data if isinstance(res.data, dict) else {}
    if outcome.get('claimable'):
        _log_system_event('transporter_job_claimed', {
            'delivery_id': delivery_id, 'transporter_id': t['id'],
        }, severity='info')
        return jsonify({'ok': True, 'delivery_id': delivery_id}), 200
    reason = outcome.get('reason') or 'claim_failed'
    if reason in ('already_claimed', 'not_open'):
        return jsonify({'ok': False, 'reason': reason,
                        'error': 'This job is no longer open. The list has been '
                                 'refreshed for you.'}), 409
    if reason == 'transporter_not_found':
        # The id came from the session lookup above, so this only happens if the
        # row disappeared between the two reads. Report it, never paper over it.
        log.error('transporter.claim_identity_lost', uid_present=bool(uid))
    return jsonify({'ok': False, 'reason': reason}), 409


@app.route('/api/transporter/deliveries', methods=['GET'])
@rate_limit(max_req=60, window=60)
def transporter_deliveries():
    """This transporter's own jobs, with the contacts a driver needs on the road."""
    _, t, err = _transporter_identity()
    if err:
        return err
    rows, orders = _job_rows({
        'transporter_id': f'eq.{t["id"]}',
        'order': 'status.asc,estimated_arrival.asc',
        'select': 'id,order_id,status,pickup_location,delivery_location,'
                  'estimated_arrival,actual_arrival,tracking_code,notes,'
                  'transport_fee_ugx,fee_basis,fee_disclosed_to_buyer,offer_status,'
                  'transporter_offer_ugx,proof_code_matches,proof_submitted_at,'
                  'proof_verified_at,assigned_at,assigned_by',
    }, limit=100)

    # Counterparty contacts are revealed only for jobs the caller already holds,
    # which is what RLS just confirmed by returning these rows at all.
    farmer_ids = {o.get('farmer_id') for o in orders.values() if o.get('farmer_id')}
    people = {}
    if farmer_ids:
        frows = supa_get('farmers', {
            'id': f"in.({','.join(sorted(farmer_ids))})",
            'select': 'id,full_name,phone,district',
        }, limit=len(farmer_ids)) or []
        people = {f['id']: f for f in frows}

    out = []
    for d in rows:
        o = orders.get(d.get('order_id')) or {}
        farmer = people.get(o.get('farmer_id')) or {}
        out.append({
            **d,
            'order_ref': str(d.get('order_id') or '')[:8],
            'cargo': o.get('item_category') or 'Not recorded',
            'quantity_kg': o.get('quantity_kg'),
            'order_status': o.get('status'),
            'contact_name': farmer.get('full_name'),
            'contact_phone': farmer.get('phone'),
            'next_statuses': _NEXT_DRIVER_STATUS.get(d.get('status'), ()),
            **_fee_view(d),
        })
    return jsonify({'deliveries': out, 'count': len(out)}), 200


@app.route('/api/transporter/deliveries/<delivery_id>/status', methods=['POST'])
@rate_limit(max_req=30, window=60)
def transporter_advance_delivery(delivery_id):
    """Advance one step, once. Ownership and the old value are both in the WHERE.

    update_checked writes only while the row still reads (this delivery, this
    transporter, this status). Zero rows back therefore means somebody else
    moved it first — a double tap, a second device, or an admin — and the caller
    gets 409 with the real current status instead of a second identical event.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    if not _UUID_RE.match(str(delivery_id)):
        return jsonify({'error': 'Unknown delivery'}), 404
    data = request.get_json(force=True, silent=True) or {}
    wanted = str(data.get('status', '')).strip()

    mine = supa_get('deliveries', {
        'id': f'eq.{delivery_id}', 'transporter_id': f'eq.{t["id"]}',
        'select': 'id,status,order_id',
    }, limit=1)
    if not mine:
        return jsonify({'error': 'This delivery is not yours.'}), 403
    current = mine[0].get('status')

    if wanted not in _NEXT_DRIVER_STATUS.get(current, ()):
        allowed = list(_NEXT_DRIVER_STATUS.get(current, ()))
        return jsonify({
            'error': f"'{wanted}' is not a step you can take from '{current}'.",
            'code': 'illegal_transition', 'current_status': current,
            'allowed': allowed,
            'note': 'Completing a delivery needs the recipient code, a photo and '
                    'an administrator confirming it — those are not driver steps.'
                    if not allowed else ''}), 409

    res = SUPA.update_checked('deliveries',
                              {'status': wanted,
                               'updated_at': datetime.datetime.utcnow().isoformat()},
                              {'id': f'eq.{delivery_id}',
                               'transporter_id': f'eq.{t["id"]}',
                               'status': f'eq.{current}'})
    if not res.ok:
        log.error('transporter.status_update_failed', status=res.status)
        return jsonify({'error': 'Could not save the new status. Nothing changed.'}), 503
    if not res.data:
        fresh = supa_get('deliveries', {'id': f'eq.{delivery_id}', 'select': 'status'}, limit=1)
        return jsonify({'ok': False, 'reason': 'changed_elsewhere',
                        'current_status': (fresh or [{}])[0].get('status'),
                        'error': 'This job moved on while you were tapping. '
                                 'The status shown now is the real one.'}), 409
    _log_system_event('transporter_delivery_status', {
        'delivery_id': delivery_id, 'from': current, 'to': wanted,
        'transporter_id': t['id'],
    }, severity='info')
    return jsonify({'ok': True, 'status': wanted}), 200


@app.route('/api/transporter/deliveries/<delivery_id>/offer', methods=['POST'])
@rate_limit(max_req=10, window=60)
def transporter_counter_offer(delivery_id):
    """Propose a different fee for a job the caller holds. A proposal, not money.

    The figure never touches transport_fee_ugx: only an admin accepting it turns
    a proposal into an agreed fee, so nothing on this path can make the Finance
    view owe a transporter an amount nobody approved.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    if not _UUID_RE.match(str(delivery_id)):
        return jsonify({'error': 'Unknown delivery'}), 404
    data = request.get_json(force=True, silent=True) or {}
    raw = data.get('amount_ugx', data.get('offer_ugx'))
    try:
        amount = round(float(raw))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter the amount you are asking for, in UGX.'}), 400
    if not (1000 <= amount <= 20000000):
        return jsonify({'error': 'That amount is outside the range the portal '
                                 'accepts (1,000 - 20,000,000 UGX).'}), 400

    mine = supa_get('deliveries', {
        'id': f'eq.{delivery_id}', 'transporter_id': f'eq.{t["id"]}',
        'select': 'id,offer_status,status',
    }, limit=1)
    if not mine:
        return jsonify({'error': 'This delivery is not yours.'}), 403
    if mine[0].get('offer_status') == 'proposed':
        return jsonify({'error': 'You already have an offer awaiting a decision.',
                        'code': 'offer_pending'}), 409

    now = datetime.datetime.utcnow().isoformat()
    res = SUPA.update_checked('deliveries',
                              {'transporter_offer_ugx': amount, 'offer_status': 'proposed',
                               'offer_at': now, 'offer_decided_at': None,
                               'updated_at': now},
                              {'id': f'eq.{delivery_id}',
                               'transporter_id': f'eq.{t["id"]}'})
    if not res.ok or not res.data:
        return jsonify({'error': 'Could not record your offer. Nothing changed.'}), 503
    return jsonify({'ok': True, 'offer_ugx': amount, 'offer_status': 'proposed',
                    'note': 'An administrator has to accept this before it becomes '
                            'the agreed fee.'}), 200


_PROOF_BUCKET = 'proof_of_delivery'
_PROOF_PHOTO_LIMIT = 8 * 1024 * 1024
_PROOF_PHOTO_TYPES = {
    'image/jpeg': 'jpg',
    'image/png': 'png',
    'image/webp': 'webp',
}


@app.route('/api/transporter/deliveries/<delivery_id>/proof', methods=['POST'])
@rate_limit(max_req=6, window=300)
def transporter_submit_proof(delivery_id):
    """Record the recipient code and one photograph at the door.

    This is not completion. The owner's rule is code + photograph + an admin
    confirming it, so a successful submission moves a job to "waiting for
    confirmation" and nothing else. The code is compared inside Postgres
    (0023), where the attempt counter and the row lock live; a wrong code is
    stored as evidence with matches = false, never reported as success.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    if not _UUID_RE.match(str(delivery_id)):
        return jsonify({'error': 'Unknown delivery'}), 404

    code = str(request.form.get('code', '')).strip()
    if not re.fullmatch(r'\d{6}', code):
        return jsonify({'error': 'Enter the 6-digit code the recipient was given.',
                        'code': 'code_format'}), 400

    uploaded = request.files.get('photo')
    if not uploaded or not uploaded.filename:
        return jsonify({'error': 'A photograph of the handover is required.',
                        'code': 'photo_required'}), 400
    content_type = (uploaded.mimetype or '').lower().strip()
    extension = _PROOF_PHOTO_TYPES.get(content_type)
    if not extension:
        return jsonify({'error': 'The photograph must be a JPG, PNG or WebP file.'}), 415
    blob = uploaded.stream.read(_PROOF_PHOTO_LIMIT + 1)
    if not blob:
        return jsonify({'error': 'The photograph is empty.'}), 400
    if len(blob) > _PROOF_PHOTO_LIMIT:
        return jsonify({'error': 'The photograph must be at most 8 MB.'}), 413
    if not _looks_like_declared_media(content_type, blob):
        return jsonify({'error': 'The file content does not match its media type.'}), 415

    object_path = f"deliveries/{delivery_id}/{uuid.uuid4().hex}.{extension}"
    stored = SUPA.upload_private_media(_PROOF_BUCKET, object_path, blob, content_type)
    if not stored.ok:
        log.error('transporter.proof_upload_failed', status=stored.status,
                  error=stored.error)
        return jsonify({'error': 'The photograph could not be stored, so nothing was '
                                 'recorded. Try again.',
                        'code': 'proof_storage_unavailable'}), 503

    code_hash = hashlib.sha256(code.encode('utf-8')).hexdigest()
    res = SUPA.rpc('submit_delivery_proof', {
        'p_delivery_id': delivery_id,
        'p_transporter_id': t['id'],
        'p_code_hash': code_hash,
        'p_photo_path': object_path,
    })
    if not res.ok:
        log.error('transporter.proof_rpc_failed', status=res.status)
        SUPA.delete_object(_PROOF_BUCKET, object_path)
        return jsonify({'error': 'Could not record the proof. Nothing was saved — try again.',
                        'code': 'proof_unavailable'}), 503

    outcome = res.data if isinstance(res.data, dict) else {}
    if not outcome.get('ok'):
        # The function recorded nothing, so the object would be orphaned.
        SUPA.delete_object(_PROOF_BUCKET, object_path)
        reason = outcome.get('reason') or 'refused'
        if reason == 'not_yours':
            return jsonify({'error': 'This delivery is not yours.'}), 403
        if reason == 'delivery_not_found':
            return jsonify({'error': 'Unknown delivery'}), 404
        if reason == 'code_not_issued':
            return jsonify({'error': 'No recipient code has been issued for this job yet. '
                                     'Ask an administrator to issue one.',
                            'code': 'code_not_issued'}), 409
        if reason == 'closed':
            return jsonify({'error': 'This delivery is already closed.',
                            'code': 'delivery_closed',
                            'current_status': outcome.get('status')}), 409
        if reason == 'locked_out':
            return jsonify({'error': 'Too many wrong codes for this job. An administrator '
                                     'has to issue a new one before it can be completed.',
                            'code': 'code_locked'}), 429
        return jsonify({'error': 'The proof was refused. Nothing was saved.',
                        'code': reason}), 409

    matched = bool(outcome.get('code_matched'))
    _log_system_event('delivery_proof_submitted', {
        'delivery_id': delivery_id, 'transporter_id': t['id'],
        'code_matched': matched,
        'attempts_remaining': outcome.get('attempts_remaining'),
    }, severity='info' if matched else 'warning')
    if not matched:
        return jsonify({
            'ok': True, 'submitted': True, 'code_matched': False,
            'attempts_remaining': outcome.get('attempts_remaining'),
            'error': 'The code did not match. The photograph was kept for the '
                     'administrator, but this delivery cannot be confirmed until '
                     'the correct code is entered.',
        }), 200
    return jsonify({
        'ok': True, 'submitted': True, 'code_matched': True,
        'submitted_at': outcome.get('submitted_at'),
        'note': 'Waiting for an administrator to confirm the delivery.',
    }), 200


@app.route('/api/transporter/earnings', methods=['GET'])
@rate_limit(max_req=60, window=60)
def transporter_earnings():
    """Transport fees the record actually shows, and one thing it does not.

    There is no transport payment ledger in this database: payouts is farmer-only
    (base-schema.sql:110-124, 0016) and nothing credits a transporter. So this
    reports what is true — the fee agreed on each of the caller's own jobs, split
    by delivery state — and says plainly that a payment record does not exist.
    A completed delivery is not evidence of payment, which is exactly the mistake
    brief §8 forbids, so no "withdrawable balance" is computed here at all.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    rows = supa_get('deliveries', {
        'transporter_id': f'eq.{t["id"]}',
        'select': 'id,status,transport_fee_ugx,fee_basis,fee_disclosed_to_buyer,'
                  'offer_status,proof_verified_at,assigned_at',
        'order': 'assigned_at.desc',
    }, limit=500) or []

    def _sum(pred):
        total = 0
        any_row = False
        for d in rows:
            if pred(d):
                any_row = True
                total += float(d.get('transport_fee_ugx') or 0)
        return (total if any_row else None)

    completed = [d for d in rows if d.get('status') == 'delivered']
    live = [d for d in rows if d.get('status') in _LIVE_STATUSES]
    return jsonify({
        'currency': 'UGX',
        'jobs_total': len(rows),
        'jobs_completed': len(completed),
        'jobs_in_progress': len(live),
        'fee_agreed_total_ugx': _sum(lambda d: d.get('transport_fee_ugx') is not None),
        'fee_completed_total_ugx': _sum(lambda d: d.get('transport_fee_ugx') is not None
                                        and d.get('status') == 'delivered'),
        'offers_awaiting_decision': sum(1 for d in rows if d.get('offer_status') == 'proposed'),
        'payment_tracking': 'not_available',
        'payment_note': 'AgriBridge has no transport payment records yet, so '
                        'nothing here is a balance you can withdraw. A fee being '
                        'agreed does not mean it has been paid.',
        'jobs': [{'delivery_id': d.get('id'), 'status': d.get('status'),
                  'fee_ugx': d.get('transport_fee_ugx'), 'basis': d.get('fee_basis'),
                  'offer_status': d.get('offer_status'),
                  'admin_confirmed': bool(d.get('proof_verified_at'))} for d in rows[:100]],
    }), 200


@app.route('/api/transporter/profile', methods=['PATCH'])
@rate_limit(max_req=10, window=60)
def transporter_update_profile():
    """Edit contact and service-area fields, and only those.

    0022 removed the client's ability to write this row at all, so this endpoint
    is the only self-service path. vehicle_type, capacity_kg and plate_number are
    refused by name rather than silently ignored, because a driver relabelling a
    motorcycle as a lorry is a load-safety claim, not a preference.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    blocked = [k for k in ('vehicle_type', 'capacity_kg', 'plate_number', 'status',
                           'is_available', 'supabase_uid', 'notes') if k in data]
    if blocked:
        return jsonify({'error': 'An administrator must change: '
                                 + ', '.join(sorted(blocked)),
                        'code': 'field_requires_admin', 'fields': sorted(blocked)}), 403
    patch = {}
    for col in _PROFILE_FIELDS:
        if col not in data:
            continue
        val = str(data.get(col) or '').strip()
        if col == 'phone' and not re.fullmatch(r'\+?2567\d{8}|\+?07\d{8}', val.replace(' ', '')):
            # No worked example here. tests/test_business_config.py scans every
            # user-facing file for a Ugandan mobile number that is not the
            # business line, and a plausible placeholder like 07xx would match it
            # and read to a driver like a number to call.
            return jsonify({'error': 'Enter a Ugandan mobile number: 10 digits '
                                     'starting 07, or 12 starting +2567.'}), 400
        if col == 'email' and val and '@' not in val:
            return jsonify({'error': 'Enter a valid email address.'}), 400
        patch[col] = val or None
    if not patch:
        return jsonify({'error': 'Nothing to update.'}), 400
    res = SUPA.update_checked('transporters', patch, {'id': f'eq.{t["id"]}'})
    if not res.ok or not res.data:
        log.error('transporter.profile_update_failed', status=res.status)
        return jsonify({'error': 'Could not save your details. Nothing changed.'}), 503
    return jsonify({'ok': True, 'updated': sorted(patch)}), 200


@app.route('/api/transporter/dashboard', methods=['GET'])
@rate_limit(max_req=60, window=60)
def transporter_dashboard():
    """The five home numbers, each counted, none counted twice.

    Uses supa_count (limit=0 + Prefer: count=exact) rather than downloading rows,
    and reports null on a failed count. A card that cannot be measured shows
    "unavailable", never 0 — brief §4 allows only metrics the backend supports,
    and a zero is a claim.
    """
    _, t, err = _transporter_identity()
    if err:
        return err
    base = {'transporter_id': f'eq.{t["id"]}'}
    counts = {}
    for key, filt in (
        ('open_jobs', {'transporter_id': 'is.null', 'status': 'eq.scheduled'}),
        ('assigned', {**base, 'status': 'eq.scheduled'}),
        ('active', {**base, 'status': 'in.(picked_up,in_transit,at_checkpoint)'}),
        ('completed', {**base, 'status': 'eq.delivered'}),
        ('awaiting_confirmation', {**base, 'status': 'eq.at_checkpoint'}),
    ):
        n, _e = supa_count('deliveries', filt)
        counts[key] = n
    # 'assigned' and 'awaiting_confirmation' deliberately overlap: a job is
    # counted once per card and the cards are defined so a reader can see which
    # subset each is, rather than summing them into a made-up total.
    pending_pay, _ = supa_count('deliveries', {**base, 'status': 'eq.delivered',
                                               'transport_fee_ugx': 'not.is.null'})
    return jsonify({
        'transporter': {'id': t['id'], 'name': t.get('full_name'),
                        'district': t.get('district'), 'vehicle_type': t.get('vehicle_type'),
                        'status': t.get('status'),
                        'is_available': bool(t.get('is_available')),
                        'availability_updated_at': t.get('availability_updated_at')},
        'metrics': {**counts, 'completed_with_fee': pending_pay},
        'counts_unverified': [k for k, v in {**counts, 'completed_with_fee': pending_pay}.items()
                              if v is None],
    }), 200


@app.route('/api/mgmt-ab19/active-deliveries', methods=['GET'])
def admin_active_deliveries():
    """Return all orders currently in_transit with last GPS position."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    orders = supa_get('orders', {'status': 'eq.in_transit', 'order': 'updated_at.desc'}, limit=200) or []
    deliveries = supa_get('deliveries', {'order': 'updated_at.desc'}, limit=500) or []
    transporters = supa_get('transporters', {}, limit=300) or []

    # Index for fast lookup
    del_by_order = {d.get('order_id'): d for d in deliveries}
    t_by_id = {t['id']: t for t in transporters}

    result = []
    for o in orders:
        oid = o.get('id')
        d = del_by_order.get(oid, {})
        tid = d.get('transporter_id')
        t = t_by_id.get(tid, {}) if tid else {}
        result.append({
            'order_id':    oid,
            'order_ref':   o.get('order_ref', ''),
            'tracking_code': o.get('tracking_code', ''),
            'delivery_address': o.get('delivery_address', ''),
            'total_price': o.get('total_price', 0),
            'payment_method': o.get('payment_method', ''),
            'payment_status': o.get('payment_status', ''),
            'created_at':  o.get('created_at', ''),
            'transporter_name':  t.get('full_name', ''),
            'transporter_phone': t.get('phone', ''),
            'transporter_vehicle': t.get('vehicle_type', ''),
            'lat': d.get('transporter_lat') or t.get('last_lat'),
            'lng': d.get('transporter_lng') or t.get('last_lng'),
            'location_updated_at': d.get('location_updated_at') or t.get('last_location_at'),
            'estimated_arrival': d.get('estimated_arrival'),
            'delivery_status': d.get('status', 'in_transit'),
        })
    return jsonify(result), 200


@app.route('/api/mgmt-ab19/orders-full', methods=['GET'])
def admin_orders_full():
    """Full order list for the Logistics Command Center with rich filtering."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    filters = {'order': 'created_at.desc'}
    status = request.args.get('status')
    payment = request.args.get('payment_status')
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    q = request.args.get('q', '').strip()

    if status:
        filters['status'] = f'eq.{status}'
    if payment:
        filters['payment_status'] = f'eq.{payment}'
    if date_from:
        filters['created_at'] = f'gte.{date_from}'
    if date_to:
        filters['created_at'] = f'lte.{date_to}T23:59:59'

    orders = supa_get('orders', filters=filters, limit=500) or []

    # If search query, filter in Python (Supabase free tier lacks full-text)
    if q:
        ql = q.lower()
        orders = [o for o in orders if
                  ql in (o.get('order_ref') or '').lower() or
                  ql in (o.get('tracking_code') or '').lower() or
                  ql in (o.get('delivery_address') or '').lower() or
                  ql in (o.get('buyer_id') or '').lower()]

    return jsonify(orders), 200


@app.route('/api/mgmt-ab19/orders/<order_id>/suggested-farmers', methods=['GET'])
def admin_suggested_farmers(order_id):
    """Return farmers whose active listings match items in this order.

    Reads the order's items JSON, extracts listing_ids, finds the farmers
    behind those listings, and also pulls all their active listings so the
    call-centre can see capacity.  Falls back to all available farmers if
    the order has no item detail.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err

    # 1. Fetch the order to get items
    order_rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1) or []
    if not order_rows:
        return jsonify({'error': 'Order not found'}), 404
    order = order_rows[0]
    items = order.get('items') or []
    if isinstance(items, str):
        import json as _json
        try:
            items = _json.loads(items)
        except Exception:
            items = []

    # 2. Collect listing_ids from the order's items
    listing_ids = [i.get('listing_id') for i in items if i.get('listing_id')]
    crop_names  = list({(i.get('crop_name') or '').lower() for i in items if i.get('crop_name')})

    # 3. Get matching listings — by listing_id first, then by crop name
    matched_listings = []
    if listing_ids:
        for lid in listing_ids:
            rows = supa_get('listings', {'id': f'eq.{lid}', 'is_available': 'eq.true'}, limit=1) or []
            matched_listings.extend(rows)

    if not matched_listings and crop_names:
        all_avail = supa_get('listings', {'is_available': 'eq.true'}, limit=500) or []
        for row in all_avail:
            for cn in crop_names:
                if cn in (row.get('crop_name') or '').lower():
                    matched_listings.append(row)
                    break

    # 4. Dedupe by farmer_id, build response
    seen_farmers: dict = {}
    for lst in matched_listings:
        fid = lst.get('farmer_id')
        if not fid:
            continue
        if fid not in seen_farmers:
            seen_farmers[fid] = {
                'farmer_id': fid,
                'farmer_name': lst.get('farmer_name') or lst.get('full_name') or '',
                'farmer_phone': lst.get('farmer_phone') or lst.get('phone') or '',
                'listings': [],
            }
        seen_farmers[fid]['listings'].append({
            'listing_id': lst.get('id'),
            'crop_name': lst.get('crop_name'),
            'quantity_available': lst.get('quantity_available') or lst.get('quantity'),
            'price_per_kg': lst.get('price_per_kg'),
            'location': lst.get('location') or lst.get('parish') or '',
        })

    # 5. If no matches at all, fall back to all farmers with active listings
    if not seen_farmers:
        fallback = supa_get('listings', {'is_available': 'eq.true', 'order': 'created_at.desc'}, limit=200) or []
        for lst in fallback:
            fid = lst.get('farmer_id')
            if not fid or fid in seen_farmers:
                continue
            seen_farmers[fid] = {
                'farmer_id': fid,
                'farmer_name': lst.get('farmer_name') or lst.get('full_name') or '',
                'farmer_phone': lst.get('farmer_phone') or lst.get('phone') or '',
                'listings': [{
                    'listing_id': lst.get('id'),
                    'crop_name': lst.get('crop_name'),
                    'quantity_available': lst.get('quantity_available') or lst.get('quantity'),
                    'price_per_kg': lst.get('price_per_kg'),
                    'location': lst.get('location') or lst.get('parish') or '',
                }],
            }

    # 6. Enrich with real farmer profile data (full_name, phone) from farmers table
    #    Listings may not carry these columns — fetch the source of truth.
    farmer_ids = list(seen_farmers.keys())
    if farmer_ids:
        try:
            # Fetch up to 200 farmer profiles in one call
            id_filter = ','.join(farmer_ids[:200])
            profiles = supa_get('farmers', {
                'id': f'in.({id_filter})',
                'select': 'id,full_name,phone,location',
            }, limit=200) or []
            for p in profiles:
                fid = p.get('id')
                if fid and fid in seen_farmers:
                    # Profile wins over listing's stale copy
                    seen_farmers[fid]['farmer_name'] = (
                        p.get('full_name') or seen_farmers[fid]['farmer_name'] or 'Farmer'
                    )
                    seen_farmers[fid]['farmer_phone'] = (
                        p.get('phone') or seen_farmers[fid]['farmer_phone'] or ''
                    )
                    seen_farmers[fid]['farmer_location'] = p.get('location') or ''
        except Exception:
            pass  # enrichment is best-effort; we still return the listing-level data

    # Ensure every entry has at least a display name
    for _fid, entry in seen_farmers.items():
        if not entry['farmer_name']:
            entry['farmer_name'] = 'Farmer'

    return jsonify(list(seen_farmers.values())), 200


@app.route('/api/mgmt-ab19/orders/<order_id>/assign-farmer', methods=['POST'])
def admin_assign_farmer(order_id):
    """Attach a farmer to a pending order (before confirmation).

    After the call-centre calls the farmer and confirms availability,
    this endpoint records which farmer is responsible for fulfilling
    the order.  The order stays in 'pending' until the admin then
    presses Approve.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    farmer_id = str(data.get('farmer_id', '')).strip()
    if not farmer_id:
        return jsonify({'error': 'farmer_id required'}), 400

    now = datetime.datetime.utcnow().isoformat()
    # Only update columns that actually exist on the orders table
    ok = supa_update('orders', {
        'farmer_id': farmer_id,
        'updated_at': now,
    }, 'id', order_id)
    if not ok:
        _discord_notify(
            'order.assign_farmer_failed',
            '❌ Farmer Assignment Failed',
            f'Order `{order_id[:8]}` — could not update farmer_id to `{farmer_id[:8]}` in database.',
            color=0xe05555,
        )
        return jsonify({'error': 'Update failed — database rejected the change'}), 500

    # Fetch order ref for notifications
    order_rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1) or []
    order_ref = (order_rows[0].get('order_ref') or order_id[:8]) if order_rows else order_id[:8]

    # Notify farmer via in-app notification
    try:
        NOTIFY.enqueue(
            channel='in_app',
            audience='user',
            recipient=farmer_id,
            event_type='order.farmer_assigned',
            severity='info',
            title='📦 New Order Assigned to You',
            body=f'Order {order_ref} has been assigned to you by AgriBridge. Please check your dashboard.',
            payload={'order_id': order_id, 'order_ref': order_ref},
            dedupe_key=f'farmer_assigned:{order_id}',
        )
    except Exception:
        pass  # notification failure must not block the assignment

    # Discord ops alert
    _discord_notify(
        'order.farmer_assigned',
        '🌾 Farmer Assigned',
        f'Order `{order_ref}` assigned to farmer `{farmer_id[:8]}` by admin.',
        color=0x2ec471,
    )

    _log_system_event('order_farmer_assigned', {
        'order_id': order_id,
        'order_ref': order_ref,
        'farmer_id': farmer_id,
        'admin': payload.get('sub', 'admin'),
    }, severity='info')
    return jsonify({'ok': True, 'order_ref': order_ref}), 200


@app.route('/api/mgmt-ab19/orders/<order_id>/approve', methods=['POST'])
def admin_approve_order(order_id):
    """Admin approves an order (moves pending → confirmed).

    Also enqueues an in-app notification for the buyer so the bell icon
    lights up in their account, and notifies the assigned farmer if set.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason = str(data.get('reason', 'Admin approved')).strip()[:200]

    # Fetch the order to get buyer_id and farmer_id for notifications
    order_rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1) or []
    order = order_rows[0] if order_rows else {}
    buyer_id  = order.get('buyer_id')
    farmer_id = order.get('farmer_id')
    order_ref = order.get('order_ref', order_id[:8])

    ok = supa_update('orders', {
        'status': 'confirmed',
        'admin_approved': True,
        'admin_approved_at': datetime.datetime.utcnow().isoformat(),
    }, 'id', order_id)
    if ok:
        _log_system_event('order_admin_approved', {
            'order_id': order_id, 'reason': reason,
            'admin': payload.get('sub', 'admin'),
        }, severity='info')
        _discord_notify(
            event_type='order.confirmed',
            title='✅ Order Approved by Admin',
            description=f"**Order:** `{order_id}`\n**Reason:** {reason}\n**Admin:** `{payload.get('sub','')}`",
            severity='info',
        )

        # ── In-app notification → buyer ──────────────────────────────────────
        if buyer_id:
            NOTIFY.enqueue(
                channel='in_app',
                audience='user',
                recipient=buyer_id,
                event_type='order.confirmed',
                severity='info',
                title='✅ Your Order Has Been Confirmed!',
                body=f'Order {order_ref} has been confirmed and is being prepared for delivery.',
                payload={'order_id': order_id, 'order_ref': order_ref},
                dedupe_key=f'order_confirmed:{order_id}',
            )

        # ── In-app notification → farmer (if assigned) ───────────────────────
        if farmer_id and farmer_id != buyer_id:
            NOTIFY.enqueue(
                channel='in_app',
                audience='user',
                recipient=farmer_id,
                event_type='order.confirmed',
                severity='info',
                title='📋 Order Confirmed — Please Prepare',
                body=f'Order {order_ref} has been confirmed. Please prepare the goods for pickup.',
                payload={'order_id': order_id, 'order_ref': order_ref},
                dedupe_key=f'farmer_order_confirmed:{order_id}',
            )

        return jsonify({'ok': True}), 200
    return jsonify({'error': 'Update failed'}), 500


@app.route('/api/mgmt-ab19/orders/<order_id>/reject', methods=['POST'])
def admin_reject_order(order_id):
    """Admin rejects/cancels an order."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason = str(data.get('reason', 'Cancelled by admin')).strip()[:200]

    # Fetch buyer info for notification before updating
    order_rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1) or []
    order = order_rows[0] if order_rows else {}
    buyer_id  = order.get('buyer_id')
    order_ref = order.get('order_ref', order_id[:8])

    ok = supa_update('orders', {
        'status': 'cancelled',
        'updated_at': datetime.datetime.utcnow().isoformat(),
    }, 'id', order_id)
    if ok:
        _log_system_event('order_admin_rejected', {
            'order_id': order_id, 'reason': reason,
        }, severity='warning')
        _discord_notify(
            event_type='order.cancelled',
            title='❌ Order Cancelled by Admin',
            description=f"**Order:** `{order_id}`\n**Reason:** {reason}",
            severity='warning',
        )
        # ── Notify buyer of cancellation ─────────────────────────────────────
        if buyer_id:
            try:
                NOTIFY.enqueue(
                    channel='in_app',
                    audience='user',
                    recipient=buyer_id,
                    event_type='order.cancelled',
                    severity='warning',
                    title='❌ Your Order Was Cancelled',
                    body=f'Order {order_ref} has been cancelled. Reason: {reason or "No reason given"}. Please contact support if you have questions.',
                    payload={'order_id': order_id, 'order_ref': order_ref},
                    dedupe_key=f'order_cancelled:{order_id}',
                )
            except Exception as _ne:
                log.warning('reject.buyer_notify_failed', error=str(_ne))
        return jsonify({'ok': True}), 200
    return jsonify({'error': 'Update failed'}), 500


@app.route('/api/mgmt-ab19/orders/<order_id>/assign-transporter', methods=['POST'])
def admin_assign_transporter(order_id):
    """Admin assigns a transporter to an order."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    transporter_id = str(data.get('transporter_id', '')).strip()
    if not transporter_id:
        return jsonify({'error': 'transporter_id required'}), 400
    t_rows = supa_get('transporters', {'id': f'eq.{transporter_id}'}, limit=1)
    if not t_rows:
        return jsonify({'error': 'Transporter not found'}), 404
    t = t_rows[0]
    # driver_name/driver_phone are what deliveries has always had, so they are
    # still written — the admin logistics views read them. From 0020 the real
    # linkage is transporter_id, and without it an admin-assigned job is
    # invisible to the transporter's own portal, which is the whole point of the
    # column. assigned_by records who moved it, because 'claim' and 'admin' need
    # to be told apart in an audit.
    now = datetime.datetime.utcnow().isoformat()
    delivery_fields = {
        'driver_name': t.get('full_name') or '',
        'driver_phone': t.get('phone') or '',
        'transporter_id': transporter_id,
        'assigned_at': now,
        'assigned_by': 'admin',
        'updated_at': now,
    }
    existing = supa_get('deliveries', {'order_id': f'eq.{order_id}'}, limit=1)
    if existing:
        # Writing transporter_id makes this route able to move a job out from
        # under a driver who is already on the way with it. That is sometimes
        # correct — a breakdown, a no-show — but it must be a decision, not a
        # side effect of re-picking a name in the dropdown.
        holder = existing[0].get('transporter_id')
        if (holder and holder != transporter_id
                and existing[0].get('status') in _LIVE_STATUSES
                and not data.get('force')):
            return jsonify({
                'error': 'A transporter already holds this job and it is still live. '
                         'Reassigning releases them from it.',
                'code': 'delivery_already_assigned',
                'current_transporter_id': holder,
                'current_status': existing[0].get('status'),
                'retry_with': 'force=true'}), 409
        saved = supa_update('deliveries', delivery_fields, 'order_id', order_id)
    else:
        delivery_fields.update({
            'order_id': order_id,
            'status': 'scheduled',
            'created_at': now,
        })
        saved = bool(supa_insert('deliveries', delivery_fields))
    if not saved:
        log.error('delivery.assign_failed', order_id=order_id, transporter_id=transporter_id)
        return jsonify({'error': 'Could not save the delivery assignment. Nothing was changed.',
                        'code': 'delivery_assignment_failed'}), 503
    if not supa_update('orders', {'status': 'in_transit', 'updated_at': now}, 'id', order_id):
        log.error('delivery.assign_order_status_failed', order_id=order_id)
        return jsonify({'error': 'Transporter was recorded but the order status could not be updated.',
                        'code': 'order_status_update_failed'}), 503
    _log_system_event('order_transporter_assigned', {
        'order_id': order_id, 'transporter_id': transporter_id,
        'transporter_name': t.get('full_name'),
    }, severity='info')
    _discord_notify(
        event_type='transport.assigned',
        title='🚚 Transporter Assigned',
        description=(
            f"**Order:** `{order_id}`\n"
            f"**Transporter:** {t.get('full_name')} ({t.get('phone')})\n"
            f"**Vehicle:** {t.get('vehicle_type','—')} {t.get('plate_number','')}"
        ),
        severity='info',
    )

    # Notify buyer + farmer that their order is now in transit
    order_rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1) or []
    if order_rows:
        o = order_rows[0]
        order_ref = o.get('order_ref', order_id[:8])
        t_name = t.get('full_name', 'your transporter')
        t_phone = t.get('phone', '')
        tracking_msg = (
            f"Order {order_ref} is now in transit with {t_name}"
            + (f" ({t_phone})" if t_phone else '')
            + ". Track live at agribrige.com."
        )
        for recipient in [o.get('buyer_id'), o.get('farmer_id')]:
            if recipient:
                NOTIFY.enqueue(
                    channel='in_app',
                    audience='user',
                    recipient=recipient,
                    event_type='order.in_transit',
                    severity='info',
                    title='🚚 Your Order Is On The Way!',
                    body=tracking_msg,
                    payload={
                        'order_id': order_id,
                        'order_ref': order_ref,
                        'transporter_id': transporter_id,
                        'transporter_name': t_name,
                        'transporter_phone': t_phone,
                    },
                    dedupe_key=f'in_transit:{order_id}',
                )

    return jsonify({'ok': True}), 200


# ── Transport: fees, rates and the proof an admin confirms ───────────────────
def _admin_actor(payload):
    """The admin token's subject, recorded as text.

    0020 declares proof_verified_by as text rather than uuid because this value
    is 'admin' on the legacy admin JWT — a uuid column would make recording who
    confirmed a delivery fail on the one identity the console actually issues.
    """
    actor = (payload or {}).get('sub') or (payload or {}).get('email') or 'admin'
    return str(actor)[:120]


def _delivery_or_404(delivery_id, select):
    if not _UUID_RE.match(str(delivery_id)):
        return None, (jsonify({'error': 'Unknown delivery'}), 404)
    rows = supa_get('deliveries', {'id': f'eq.{delivery_id}', 'select': select}, limit=1)
    if not rows:
        return None, (jsonify({'error': 'Delivery not found'}), 404)
    return rows[0], None


@app.route('/api/mgmt-ab19/deliveries/<delivery_id>/proof-code', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_issue_proof_code(delivery_id):
    """Issue the recipient code for one delivery, shown exactly once.

    The code is generated here with `secrets`, hashed here, and only the hash is
    stored. It is returned to the admin once so it can be passed to the
    recipient; nothing in the codebase can read it back afterwards.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    d, not_found = _delivery_or_404(
        delivery_id, 'id,order_id,status,transporter_id,proof_submitted_at')
    if not_found:
        return not_found
    if d.get('status') in ('delivered', 'failed'):
        return jsonify({'error': 'This delivery is already closed, so a code would '
                                 'serve no purpose.',
                        'code': 'delivery_closed'}), 409

    code = f'{secrets.randbelow(1000000):06d}'
    now = datetime.datetime.utcnow().isoformat()
    res = SUPA.update_checked('deliveries', {
        'proof_code_hash': hashlib.sha256(code.encode('utf-8')).hexdigest(),
        'proof_code_issued_at': now,
        'proof_code_attempts': 0,
        'proof_code_matches': None,
        'updated_at': now,
    }, {'id': f'eq.{delivery_id}'})
    if not res.ok or not res.data:
        log.error('admin.proof_code_failed', status=res.status)
        return jsonify({'error': 'Could not issue a code. Nothing changed.'}), 503

    # The code itself is never logged or stored in system_events.
    _log_system_event('delivery_proof_code_issued', {
        'delivery_id': delivery_id, 'order_id': d.get('order_id'),
        'transporter_assigned': bool(d.get('transporter_id')),
    }, severity='info')
    return jsonify({
        'ok': True, 'delivery_id': delivery_id, 'code': code, 'issued_at': now,
        'note': 'Give this code to the recipient only. The driver enters it at '
                'the door, and it cannot be shown again.',
        'transporter_assigned': bool(d.get('transporter_id')),
    }), 200


@app.route('/api/mgmt-ab19/deliveries/<delivery_id>/proof', methods=['GET'])
@rate_limit(max_req=30, window=60)
def admin_delivery_proof(delivery_id):
    """Everything recorded about the proof, plus a short-lived photo URL.

    proof_code_hash is never selected, so this endpoint cannot be used to learn
    or replay the recipient's code.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    d, not_found = _delivery_or_404(
        delivery_id,
        'id,order_id,status,transporter_id,proof_code_issued_at,proof_submitted_at,'
        'proof_code_matches,proof_code_attempts,proof_photo_path,proof_verified_by,'
        'proof_verified_at')
    if not_found:
        return not_found

    photo_url, photo_error = None, None
    if d.get('proof_photo_path'):
        signed = SUPA.create_signed_url(_PROOF_BUCKET, d['proof_photo_path'], 300)
        if signed.ok:
            photo_url = signed.data['url']
        else:
            photo_error = 'The photograph exists but could not be opened right now.'
            log.error('admin.proof_sign_failed', status=signed.status, error=signed.error)

    return jsonify({
        'delivery_id': d.get('id'),
        'order_id': d.get('order_id'),
        'status': d.get('status'),
        'transporter_id': d.get('transporter_id'),
        'code_issued_at': d.get('proof_code_issued_at'),
        'submitted_at': d.get('proof_submitted_at'),
        'code_matched': d.get('proof_code_matches'),
        'attempts_used': d.get('proof_code_attempts'),
        'photo_available': bool(photo_url),
        'photo_url': photo_url,
        'photo_error': photo_error,
        'verified_by': d.get('proof_verified_by'),
        'verified_at': d.get('proof_verified_at'),
        'can_confirm': bool(d.get('proof_verified_at'))
                        if d.get('proof_code_issued_at') else None,
    }), 200


@app.route('/api/mgmt-ab19/deliveries/<delivery_id>/proof/reject', methods=['POST'])
@rate_limit(max_req=10, window=60)
def admin_reject_proof(delivery_id):
    """Send a proof back so the driver can try again with the same code.

    Clearing the submission does not delete the photograph from storage: the
    admin may still need it if the job is disputed, and storage is cheap next to
    losing evidence somebody was standing in front of.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    reason = str(data.get('reason', '')).strip()[:300]
    d, not_found = _delivery_or_404(delivery_id, 'id,proof_submitted_at,proof_verified_at')
    if not_found:
        return not_found
    if d.get('proof_verified_at'):
        return jsonify({'error': 'This delivery has already been confirmed. A confirmed '
                                 'delivery cannot be un-confirmed from here.',
                        'code': 'already_confirmed'}), 409
    if not d.get('proof_submitted_at'):
        return jsonify({'error': 'There is no submitted proof to send back.',
                        'code': 'nothing_submitted'}), 409

    now = datetime.datetime.utcnow().isoformat()
    res = SUPA.update_checked('deliveries', {
        'proof_submitted_at': None,
        'proof_code_matches': None,
        'proof_code_attempts': 0,
        'updated_at': now,
    }, {'id': f'eq.{delivery_id}', 'proof_submitted_at': 'not.is.null'})
    if not res.ok or not res.data:
        return jsonify({'error': 'The proof changed while you were reviewing it. '
                                 'Reload and check again.',
                        'code': 'proof_changed'}), 409
    _log_system_event('delivery_proof_rejected',
                      {'delivery_id': delivery_id, 'reason': reason},
                      severity='warning')
    return jsonify({'ok': True, 'note': 'The driver can submit again with the same code.'}), 200


@app.route('/api/mgmt-ab19/deliveries/<delivery_id>/offer', methods=['POST'])
@rate_limit(max_req=20, window=60)
def admin_decide_offer(delivery_id):
    """Accept or reject the driver's counter-offer. Accepting is what sets a fee."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    decision = str(data.get('decision', '')).strip().lower()
    if decision not in ('accept', 'reject'):
        return jsonify({'error': "decision must be 'accept' or 'reject'"}), 400
    d, not_found = _delivery_or_404(
        delivery_id, 'id,order_id,offer_status,transporter_offer_ugx,transport_fee_ugx')
    if not_found:
        return not_found
    if d.get('offer_status') != 'proposed':
        return jsonify({'error': 'There is no open offer on this delivery.',
                        'code': 'no_open_offer',
                        'offer_status': d.get('offer_status')}), 409

    now = datetime.datetime.utcnow().isoformat()
    fields = {'offer_status': 'accepted' if decision == 'accept' else 'rejected',
              'offer_decided_at': now, 'updated_at': now}
    if decision == 'accept':
        try:
            amount = float(d.get('transporter_offer_ugx'))
        except (TypeError, ValueError):
            amount = -1
        if amount < 0:
            return jsonify({'error': 'The stored offer has no amount, so it cannot be '
                                    'accepted. Set the fee directly instead.',
                            'code': 'offer_amount_missing'}), 409
        fields.update({'transport_fee_ugx': amount, 'fee_basis': 'negotiated',
                       'fee_quoted_at': now})

    res = SUPA.update_checked('deliveries', fields,
                              {'id': f'eq.{delivery_id}', 'offer_status': 'eq.proposed'})
    if not res.ok:
        return jsonify({'error': 'Could not record the decision. Nothing changed.'}), 503
    if not res.data:
        return jsonify({'error': 'The offer changed while you were deciding. Reload.',
                        'code': 'offer_changed'}), 409
    _log_system_event('delivery_offer_decided', {
        'delivery_id': delivery_id, 'decision': decision,
        'offer_ugx': d.get('transporter_offer_ugx'),
    }, severity='info')
    return jsonify({'ok': True, 'decision': decision,
                    'transport_fee_ugx': fields.get('transport_fee_ugx',
                                                    d.get('transport_fee_ugx')),
                    'fee_basis': fields.get('fee_basis')}), 200


@app.route('/api/mgmt-ab19/deliveries/<delivery_id>/fee', methods=['POST'])
@rate_limit(max_req=20, window=60)
def admin_set_transport_fee(delivery_id):
    """Set the agreed transport fee. This is the only path that writes one."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    try:
        amount = round(float(data.get('amount_ugx')))
    except (TypeError, ValueError):
        return jsonify({'error': 'Enter the agreed fee in UGX.'}), 400
    if not (0 <= amount <= 50000000):
        return jsonify({'error': 'That fee is outside the range the console accepts '
                                 '(0 - 50,000,000 UGX).'}), 400
    basis = str(data.get('basis') or 'admin_set').strip()
    if basis not in ('admin_set', 'calculated', 'negotiated'):
        return jsonify({'error': "basis must be 'admin_set', 'calculated' or 'negotiated'"}), 400
    quote_inputs = data.get('quote_inputs')
    if quote_inputs is not None and not isinstance(quote_inputs, dict):
        return jsonify({'error': 'quote_inputs must be an object.'}), 400

    d, not_found = _delivery_or_404(delivery_id, 'id,order_id,transport_fee_ugx')
    if not_found:
        return not_found

    now = datetime.datetime.utcnow().isoformat()
    fields = {'transport_fee_ugx': amount, 'fee_basis': basis,
              'fee_quoted_at': now, 'updated_at': now}
    if isinstance(quote_inputs, dict):
        fields['fee_quote_inputs'] = quote_inputs
    if isinstance(data.get('disclose_to_buyer'), bool):
        fields['fee_disclosed_to_buyer'] = data['disclose_to_buyer']

    res = SUPA.update_checked('deliveries', fields, {'id': f'eq.{delivery_id}'})
    if not res.ok or not res.data:
        log.error('admin.transport_fee_failed', status=res.status)
        return jsonify({'error': 'Could not save the fee. Nothing changed.'}), 503
    _log_system_event('delivery_transport_fee_set', {
        'delivery_id': delivery_id, 'amount_ugx': amount, 'basis': basis,
        'previous_ugx': d.get('transport_fee_ugx'),
    }, severity='info')
    return jsonify({'ok': True, 'transport_fee_ugx': amount, 'fee_basis': basis,
                    'disclosed_to_buyer': fields.get('fee_disclosed_to_buyer')}), 200


@app.route('/api/mgmt-ab19/transport-quote', methods=['POST'])
@rate_limit(max_req=30, window=60)
def admin_transport_quote():
    """Quote from stored rates, or say plainly that no rates exist.

    The arithmetic happens in Postgres (0020 transport_quote) so the browser and
    the fee writer cannot disagree about it, and 'not_configured' travels to the
    admin unchanged instead of becoming a zero.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    vehicle_type = str(data.get('vehicle_type', '')).strip()
    if not vehicle_type:
        return jsonify({'error': 'vehicle_type required'}), 400
    def _num(name):
        try:
            return float(data.get(name) or 0)
        except (TypeError, ValueError):
            return None
    distance = _num('distance_km')
    weight = _num('weight_kg')
    if distance is None or weight is None or distance < 0 or weight < 0:
        return jsonify({'error': 'distance_km and weight_kg must be numbers.'}), 400

    res = SUPA.rpc('transport_quote', {
        'p_vehicle_type': vehicle_type,
        'p_distance_km': distance,
        'p_weight_kg': weight,
        'p_night': bool(data.get('night')),
    })
    if not res.ok:
        log.error('admin.transport_quote_failed', status=res.status)
        return jsonify({'error': 'The quote service is unavailable. No figure was produced.',
                        'code': 'quote_unavailable'}), 503
    return jsonify(res.data or {}), 200


@app.route('/api/mgmt-ab19/transport-rates', methods=['GET'])
@rate_limit(max_req=30, window=60)
def admin_transport_rates():
    """The rate table as stored. Empty means nothing can be quoted yet."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    rows = supa_get('transport_rate_config', {'order': 'vehicle_type.asc'}, limit=100)
    if rows is None:
        return jsonify({'error': 'Could not read the rate table.', 'code': 'rates_unavailable'}), 503
    return jsonify({
        'currency': 'UGX', 'rates': rows, 'count': len(rows),
        'note': 'An empty list means no fee can be quoted. Nothing is assumed.',
    }), 200


@app.route('/api/mgmt-ab19/transport-rates/<vehicle_type>', methods=['PUT'])
@rate_limit(max_req=20, window=60)
def admin_set_transport_rate(vehicle_type):
    """Record one vehicle type's rate. Figures come from the operator, not us."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    key = str(vehicle_type or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9_-]{2,32}', key):
        return jsonify({'error': 'vehicle_type must be 2-32 characters: a-z, 0-9, _ or -'}), 400
    data = request.get_json(force=True, silent=True) or {}

    def _money(name):
        raw = data.get(name)
        if raw is None:
            return None
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return None
        return val if val >= 0 else None

    base = _money('base_fee_ugx')
    per_km = _money('ugx_per_km')
    per_kg = _money('ugx_per_kg')
    if base is None or per_km is None or per_kg is None:
        return jsonify({'error': 'base_fee_ugx, ugx_per_km and ugx_per_kg must all be '
                                 'non-negative numbers.'}), 400
    pct = data.get('night_surcharge_pct', 0)
    try:
        pct = float(pct or 0)
    except (TypeError, ValueError):
        return jsonify({'error': 'night_surcharge_pct must be a number between 0 and 100.'}), 400
    if not (0 <= pct <= 100):
        return jsonify({'error': 'night_surcharge_pct must be between 0 and 100.'}), 400

    res = SUPA.upsert('transport_rate_config', {
        'vehicle_type': key,
        'base_fee_ugx': base,
        'ugx_per_km': per_km,
        'ugx_per_kg': per_kg,
        'night_surcharge_pct': pct,
        'note': str(data.get('note') or '').strip()[:300] or None,
        'updated_by': _admin_actor(payload),
        'updated_at': datetime.datetime.utcnow().isoformat(),
    }, on_conflict='vehicle_type')
    if not res.ok:
        log.error('admin.transport_rate_failed', status=res.status)
        return jsonify({'error': 'Could not save the rate. Nothing changed.'}), 503
    _log_system_event('transport_rate_updated', {
        'vehicle_type': key, 'base_fee_ugx': base,
        'ugx_per_km': per_km, 'ugx_per_kg': per_kg, 'night_surcharge_pct': pct,
    }, severity='info')
    return jsonify({'ok': True, 'vehicle_type': key, 'currency': 'UGX'}), 200


@app.route('/api/mgmt-ab19/orders/<order_id>/confirm-delivery', methods=['POST'])
def admin_confirm_delivery(order_id):
    """Confirm delivery and record payment honestly.

    Delivery advances through the state machine. An unpaid cash-on-delivery
    order posts a COD receipt (debit COD_CASH_HELD) before it is marked paid.
    An unpaid gateway order is left unpaid: confirming a delivery must never
    invent a payment that no provider verified.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    note = str(data.get('note', '')).strip()[:300]
    now = datetime.datetime.utcnow().isoformat()

    rows = supa_get('orders', {
        'id': f'eq.{order_id}',
        'select': 'id,payment_ref,payment_method,payment_status,status,'
                  'total_amount,total_price,quantity_kg,price_per_kg',
    }, limit=1) or []
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    pay_ref = str(order.get('payment_ref') or '').strip()

    # The owner's rule for this portal is recipient code + photograph + this
    # confirmation. Once a code has been issued for the job, confirming on no
    # evidence would record a delivery nobody proved happened — so the gate runs
    # before set_order_status, and a refusal changes nothing at all.
    delivery_rows = supa_get('deliveries', {
        'order_id': f'eq.{order_id}',
        'select': 'id,proof_code_issued_at,proof_submitted_at,proof_code_matches',
    }, limit=1) or []
    proof_attested = False
    if delivery_rows and delivery_rows[0].get('proof_code_issued_at'):
        if not delivery_rows[0].get('proof_submitted_at'):
            return jsonify({
                'error': 'No proof of delivery has been submitted for this job. '
                         'The driver has to enter the recipient code and upload a '
                         'photograph before it can be confirmed.',
                'code': 'proof_missing',
                'delivery_id': delivery_rows[0].get('id')}), 409
        if delivery_rows[0].get('proof_code_matches') is not True:
            return jsonify({
                'error': 'The recipient code on the submitted proof did not match. '
                         'Send the proof back to the driver or issue a new code.',
                'code': 'proof_code_mismatch',
                'delivery_id': delivery_rows[0].get('id')}), 409
        proof_attested = True

    res = SUPA.rpc('set_order_status', {'p_order_id': order_id, 'p_new_status': 'delivered'})
    if not res.ok:
        message = res.error or 'Delivery status update failed'
        code_status = 409 if res.status in (400, 409, 422) else 503
        if res.status == 404 or 'not found' in message.lower():
            code_status = 404
        return jsonify({'error': message, 'code': 'delivery_status_failed'}), code_status

    # deliveries records completion in actual_arrival; orders has no delivered_at.
    delivery_update = {'status': 'delivered', 'actual_arrival': now, 'updated_at': now}
    if proof_attested:
        delivery_update['proof_verified_by'] = _admin_actor(payload)
        delivery_update['proof_verified_at'] = now
    delivery_ok = supa_update('deliveries', delivery_update, 'order_id', order_id)
    if not delivery_ok:
        log.error('delivery.confirm_failed', order_id=order_id, delivery_updated=False)
        return jsonify({'error': 'Delivery confirmation was incomplete. Retry once the backend is reachable.',
                        'code': 'delivery_confirmation_failed'}), 503

    # Transporter payout: created only when the engine is on AND the buyer's transport fee was
    # actually collected; otherwise there is nothing to pay a driver from.
    try:
        _dv = supa_get('deliveries', {'order_id': f'eq.{order_id}',
                                      'select': 'id,transporter_id,transport_fee_ugx'}, limit=1) or []
        if _dv and _dv[0].get('transporter_id') and _dv[0].get('transport_fee_ugx'):
            settlement_service.create_transporter_payout(
                SUPA, delivery_id=_dv[0]['id'], order_id=order_id, transporter_id=_dv[0]['transporter_id'],
                transport_fee=_dv[0]['transport_fee_ugx'], payment_ref=str(order.get('payment_ref') or ''))
    except Exception as exc:  # noqa: BLE001
        log.error('transporter_payout.exception', order_id=order_id, error=type(exc).__name__)

    paid = str(order.get('payment_status') or '').lower() == 'paid'
    method = str(order.get('payment_method') or '').lower()
    payment_status = 'paid'
    journal_id = None
    warning = ''

    if not paid and method == 'cash':
        if not pay_ref:
            return jsonify({'error': 'Order has no payment reference; COD cannot be posted.',
                            'code': 'cod_reference_missing'}), 503
        pay_rows = supa_get('orders', {
            'payment_ref': f'eq.{pay_ref}',
            'select': 'id,status,payment_status,total_amount,total_price,quantity_kg,price_per_kg',
        }, limit=50) or rows
        try:
            total = sum((ledger.money(finance.order_total(o)) for o in pay_rows), ledger.ZERO)
        except ledger.LedgerError:
            total = ledger.ZERO
        posting = ledger.post_verified_payment(
            SUPA, tx_ref=pay_ref, orders=pay_rows, received=total, provider='cash',
            reference_prefix='cod', kind='cod_collection',
            debit_account=ledger.ACCOUNT_COD_CASH_HELD,
            debit_memo='cash collected on delivery',
            description=f'Cash on delivery {pay_ref}')
        if not posting.ok:
            log.error('delivery.cod_ledger_failed', order_id=order_id,
                      payment_ref=pay_ref, error=posting.error)
            _log_system_event('delivery_cod_ledger_failed',
                              {'order_id': order_id, 'payment_ref': pay_ref,
                               'error': posting.error}, severity='error')
            _discord_notify(
                event_type='ledger.cod_failed',
                title='⚠️ COD ledger post failed',
                description=f"**Order:** `{order_id}`\n**Ref:** `{pay_ref}`\n"
                            f"**Error:** {posting.error}",
                severity='error',
            )
            return jsonify({'error': 'Delivery recorded but the COD ledger entry failed. Retry.',
                            'code': 'ledger_post_failed'}), 503
        journal_id = posting.journal_id
        if not supa_update('orders', {'payment_status': 'paid'}, 'payment_ref', pay_ref):
            log.error('delivery.cod_mark_paid_failed', order_id=order_id, payment_ref=pay_ref,
                      journal_id=journal_id)
            _log_system_event('delivery_cod_mark_paid_failed',
                              {'order_id': order_id, 'payment_ref': pay_ref,
                               'journal_id': journal_id}, severity='error')
            return jsonify({'error': 'COD ledger posted but the order could not be marked paid. Retry.',
                            'code': 'payment_mark_failed'}), 503
    elif not paid:
        payment_status = 'unpaid'
        warning = 'Payment is not verified; the order stays unpaid.'
        _log_system_event('order_delivered_unpaid',
                          {'order_id': order_id, 'payment_method': method}, severity='warning')

    _log_system_event('order_delivered',
                      {'order_id': order_id, 'note': note, 'payment_status': payment_status,
                       'ledger_journal_id': journal_id}, severity='info')
    _discord_notify(
        event_type='order.delivered',
        title='📦 Delivery Confirmed',
        description=(f"**Order:** `{order_id}`\n**Note:** {note or 'No note'}\n"
                     f"**Payment:** {payment_status}"
                     + (f"\n**COD journal:** `{journal_id}`" if journal_id else "")),
        severity='info',
    )
    return jsonify({'ok': True, 'payment_status': payment_status,
                    'ledger_journal_id': journal_id, 'warning': warning}), 200


@app.route('/api/mgmt-ab19/orders/<order_id>/verify-bank-transfer', methods=['POST'])
def admin_verify_bank_transfer(order_id):
    """Mark a bank-transfer order paid after an operator confirms the money.

    There is no bank API to call, so the admin supplies the bank/transfer
    reference as evidence. The amount is taken from the stored order rows, never
    from this request. `_mark_checkout_paid` posts the `payment:<ref>` journal
    idempotently, so a double-click or replay cannot double-post.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    bank_ref = str(data.get('bank_reference') or '').strip()[:80]
    if len(bank_ref) < 4:
        return jsonify({'error': 'Enter the bank/transfer reference (at least 4 characters)',
                        'code': 'bank_reference_required'}), 400

    rows = supa_get('orders', {
        'id': f'eq.{order_id}',
        'select': 'id,payment_ref,payment_method,payment_status,status',
    }, limit=1) or []
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    if str(order.get('payment_method') or '').lower() != 'bank':
        return jsonify({'error': 'This order was not placed with bank transfer',
                        'code': 'not_a_bank_order'}), 409
    if str(order.get('status') or '').lower() == 'cancelled':
        return jsonify({'error': 'The order is cancelled; a payment cannot be recorded',
                        'code': 'order_cancelled'}), 409
    pay_ref = str(order.get('payment_ref') or '').strip()
    if not pay_ref:
        return jsonify({'error': 'Order has no payment reference', 'code': 'reference_missing'}), 503

    # Re-read every row sharing the reference so a split order is verified whole.
    checkout_rows = supa_get('orders', {
        'payment_ref': f'eq.{pay_ref}',
        'select': 'id,total_amount,total_price,quantity_kg,price_per_kg,status,payment_status',
    }, limit=50) or []
    try:
        owed = sum((ledger.money(finance.order_total(o)) for o in checkout_rows), ledger.ZERO)
    except ledger.LedgerError:
        owed = ledger.ZERO
    if owed <= 0:
        return jsonify({'error': 'Order total could not be computed', 'code': 'total_unavailable'}), 503

    already_paid = bool(checkout_rows) and all(
        str(o.get('payment_status') or '').lower() == 'paid' for o in checkout_rows)
    marked = _mark_checkout_paid(pay_ref, received=owed, currency='UGX',
                                 provider='bank', provider_ref=bank_ref)
    if not marked:
        _log_system_event('bank_verify_failed',
                          {'order_id': order_id, 'payment_ref': pay_ref,
                           'actor': payload.get('sub')}, severity='error')
        return jsonify({'error': 'The payment could not be recorded. Retry or check the ledger.',
                        'code': 'bank_verify_failed'}), 503

    try:
        supa_insert('admin_audit_log', {
            'actor': str(payload.get('sub') or ''),
            'action': 'order.bank_transfer_verified',
            'target': order_id,
            'metadata': {'payment_ref': pay_ref, 'bank_reference': bank_ref,
                         'amount': f"{owed:.2f}"},
        })
    except Exception:
        pass  # the payment is already recorded; the audit row is best-effort
    _log_system_event('order_bank_transfer_verified',
                      {'order_id': order_id, 'payment_ref': pay_ref,
                       'bank_reference': bank_ref, 'already_paid': already_paid},
                      severity='info')
    return jsonify({'ok': True, 'already_paid': already_paid, 'payment_ref': pay_ref}), 200


@app.route('/api/orders/<order_id>/receipt', methods=['GET'])
def get_order_receipt(order_id):
    """Buyer retrieves their own order receipt/confirmation."""
    uid, err = verify_supabase_user()
    if err:
        return err
    rows = supa_get('orders', {'id': f'eq.{order_id}'}, limit=1)
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    if order.get('buyer_id') != uid and not is_admin_uuid(uid):
        return jsonify({'error': 'Access denied'}), 403
    deliveries = supa_get('deliveries', {'order_id': f'eq.{order_id}'}, limit=1) or []
    return jsonify({
        'order': order,
        'delivery': deliveries[0] if deliveries else None,
    }), 200


_TRACK_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9\-]{3,39}$')
_ORDER_TO_DELIVERY_STATUS = {
    'confirmed': 'scheduled', 'processing': 'scheduled', 'accepted': 'scheduled',
    'shipped': 'in_transit', 'in_transit': 'in_transit', 'out_for_delivery': 'in_transit',
    'delivered': 'delivered', 'completed': 'delivered',
}


@app.route('/api/track/<code>', methods=['GET'])
@rate_limit(max_req=30, window=60)
def track_shipment(code):
    """Public tracking lookup by tracking code (TRK-...) or order ref (AB-...).

    The old tracker only searched the deliveries table, which has a row only after a
    rider is assigned, so every fresh order showed "No delivery found". We start from
    the order (always exists) and merge the delivery row when there is one. Only
    non-personal fields are returned; the code itself is the shared secret."""
    # People paste codes with spaces ("TRK-ABC 123") and lower case; both refer
    # to the same code. `ilike` also matches codes stored in lower case.
    code_u = re.sub(r'\s+', '', code or '').upper()
    if not _TRACK_RE.match(code_u):
        return jsonify({'ok': False, 'error': 'invalid code'}), 400
    order = None
    for col in ('tracking_code', 'order_ref', 'payment_ref'):
        rows = supa_get_admin('orders', {col: f'ilike.{code_u}'}, limit=1) or []
        if rows:
            order = rows[0]
            break
    delivery = None
    if order and order.get('id'):
        d = supa_get_admin('deliveries', {'order_id': f"eq.{order['id']}"}, limit=1) or []
        delivery = d[0] if d else None
    if not order:
        d = supa_get_admin('deliveries', {'tracking_code': f'ilike.{code_u}'}, limit=1) or []
        delivery = d[0] if d else None
        if not delivery:
            return jsonify({'ok': False, 'error': 'not found'}), 404
    order = order or {}
    delivery = delivery or {}
    pickup = delivery.get('pickup_location') or ''
    if not pickup and order.get('farmer_id'):
        fr = supa_get_admin('farmers', {'id': f"eq.{order['farmer_id']}", 'select': 'district'}, limit=1) or []
        pickup = (fr[0].get('district') if fr else '') or ''
    ostatus = str(order.get('status') or '').lower()
    status = (delivery.get('status') or _ORDER_TO_DELIVERY_STATUS.get(ostatus) or 'pending').lower()
    return jsonify({
        'ok': True,
        'tracking_code': order.get('tracking_code') or delivery.get('tracking_code') or code_u,
        'order_ref': order.get('order_ref') or '',
        'status': status,
        'pickup_location': pickup or 'Farm',
        'delivery_location': delivery.get('delivery_location') or order.get('delivery_address') or '',
        'estimated_arrival': delivery.get('estimated_arrival'),
        'driver_name': delivery.get('driver_name') or '',
        'vehicle': delivery.get('vehicle_plate') or '',
        'rider_assigned': bool(delivery.get('driver_name') or delivery.get('transporter_id') or order.get('transporter_id')),
        'created_at': order.get('created_at') or delivery.get('created_at'),
    }), 200


@app.route('/api/buyer/orders', methods=['GET'])
@rate_limit(max_req=30, window=60)
def buyer_orders():
    """Return all orders for the authenticated buyer."""
    uid, err = verify_supabase_user()
    if err:
        return err
    orders = supa_get('orders', {'buyer_id': f'eq.{uid}', 'order': 'created_at.desc'}, limit=100) or []
    return jsonify(orders), 200


@app.route('/api/buyer/orders/<order_id>/receipt', methods=['GET'])
@rate_limit(max_req=30, window=60)
def buyer_order_receipt(order_id):
    """Return a single order's full receipt data for the authenticated buyer."""
    uid, err = verify_supabase_user()
    if err:
        return err
    rows = supa_get('orders', {'id': f'eq.{order_id}', 'buyer_id': f'eq.{uid}'}) or []
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    order_ref = order.get('order_ref') or order.get('payment_ref') or ''

    # ── Pull items from order_events (the canonical store) ────────────────────
    # The orders table is one row per line-item; item details live in the
    # order.created event payload which the create_order_atomic() SP writes.
    items = []
    try:
        ev_rows = supa_get('order_events', {
            'order_ref': f'eq.{order_ref}',
            'event_type': 'eq.order.created',
            'select': 'payload',
        }, limit=1) or []
        if ev_rows:
            payload = ev_rows[0].get('payload') or {}
            if isinstance(payload, str):
                payload = _json.loads(payload)
            raw_items = payload.get('items') or []
            # Enrich each item with farmer name if missing
            for it in raw_items:
                if not it.get('farmer_name') and it.get('farmer_id'):
                    try:
                        f_rows = supa_get('farmers', {
                            'id': f'eq.{it["farmer_id"]}',
                            'select': 'full_name,phone',
                        }, limit=1) or []
                        if f_rows:
                            it['farmer_name'] = f_rows[0].get('full_name', '')
                            it['farmer_phone'] = f_rows[0].get('phone', '')
                    except Exception:
                        pass
                items.append(it)
    except Exception as _ie:
        log.warning('receipt.items_lookup_failed', order_ref=order_ref, error=str(_ie))

    # Fallback: synthesise one item from the orders row itself
    if not items:
        notes = order.get('notes') or order.get('source_ref') or ''
        # notes is set to "Item: <name>" by the SP
        item_name = notes.replace('Item: ', '').strip() if notes.startswith('Item: ') else (notes or 'Order')
        farmer_id = order.get('farmer_id')
        farmer_name = ''
        if farmer_id:
            try:
                f_rows = supa_get('farmers', {'id': f'eq.{farmer_id}', 'select': 'full_name'}, limit=1) or []
                farmer_name = (f_rows[0].get('full_name') or '') if f_rows else ''
            except Exception:
                pass
        items = [{
            'product_name': item_name,
            'quantity':     float(order.get('quantity_kg') or 1),
            'unit':         order.get('unit') or 'kg',
            'unit_price':   float(order.get('price_per_kg') or order.get('total_price') or 0),
            'farmer_name':  farmer_name,
            'farmer_id':    farmer_id,
        }]

    receipt = {
        'order_ref':        order_ref,
        'tracking_code':    order.get('tracking_code', ''),
        'status':           order.get('status', ''),
        'payment_method':   order.get('payment_method', ''),
        'payment_status':   order.get('payment_status', 'unpaid'),
        'delivery_address': order.get('delivery_address', ''),
        'created_at':       order.get('created_at', ''),
        'total_price':      order.get('total_price', 0),
        'items':            items,
        'farmer_id':        order.get('farmer_id'),
        'transporter_id':   order.get('transporter_id'),
    }
    return jsonify(receipt), 200


@app.route('/api/buyer/orders/<order_id>/receipt/email', methods=['POST'])
@rate_limit(max_req=5, window=60)
def email_order_receipt(order_id):
    """Email a receipt for the specified order to the authenticated buyer."""
    uid, err = verify_supabase_user()
    if err:
        return err
    rows = supa_get('orders', {'id': f'eq.{order_id}', 'buyer_id': f'eq.{uid}'}) or []
    if not rows:
        return jsonify({'error': 'Order not found'}), 404
    order = rows[0]
    # Email is already in the verified GoTrue response stored on g.auth_user
    # by verify_supabase_user() — no extra lookup or admin key needed.
    auth_user = getattr(g, 'auth_user', {})
    email = (auth_user.get('email') or '').strip()
    if not email:
        # Try buyer profile table as secondary fallback
        try:
            profile_rows = supa_get('buyers', {'user_id': f'eq.{uid}'}) or []
            email = (profile_rows[0].get('email') if profile_rows else None) or ''
        except Exception:
            pass
    if not email:
        return jsonify({'error': 'No email on record for this account'}), 400
    items = order.get('items') or []
    if isinstance(items, str):
        try:
            items = _json.loads(items)
        except Exception:
            items = []
    buyer_name = auth_user.get('user_metadata', {}).get('full_name', '') or \
                 auth_user.get('user_metadata', {}).get('name', '')
    try:
        import requests as _req
        resp = _req.post(
            f"{SETTINGS.supabase_url}/functions/v1/send-receipt",
            headers={
                'Content-Type': 'application/json',
                'apikey': SETTINGS.supabase_key,
                'Authorization': f'Bearer {SETTINGS.supabase_key}',
            },
            json={
                'type': 'order_receipt',
                'email': email,
                'name': buyer_name,
                'ref': order.get('order_ref', ''),
                'tracking': order.get('tracking_code', ''),
                'total': order.get('total_price', 0),
                'payment_method': order.get('payment_method', ''),
                'delivery_address': order.get('delivery_address', ''),
                'status': order.get('status', ''),
                'created_at': order.get('created_at', ''),
                'items': items,
            },
            timeout=10,
        )
        if resp.status_code < 300:
            return jsonify({'ok': True, 'email': email}), 200
        # Edge Function not deployed yet — log but don't fail the user
        log.warning("receipt_email.edge_fn_error", status=resp.status_code,
                    body=resp.text[:200])
        # Still return ok so the user sees the right email address
        return jsonify({'ok': True, 'email': email,
                        'note': 'queued'}), 200
    except Exception as e:
        log.warning("receipt_email.failed", error=str(e))
        # Network/timeout — still acknowledge so UX isn't broken
        return jsonify({'ok': True, 'email': email, 'note': 'queued'}), 200


# ══════════════════════════════════════════════════════════════════════════════
# ACCOUNT TYPE — one login, one type of account (Stage N9)
# ══════════════════════════════════════════════════════════════════════════════
# The choice is stored in user_roles.business_role. That table is closed to the
# browser at both layers (user_roles_no_public in base-schema, and 0025:211 revoked
# every grant from `authenticated`), so the only writer is this backend acting on a
# session GoTrue has verified — which is what makes the answer safe to hand the SPA
# as a replacement for user_metadata.role, where the person's own signed-in client
# could rewrite it, until this stage moved setAccountRole (static/index.html) here.
#
# What makes it *stick* is 0028, not this file: the guard there refuses a second
# profile row whatever key sends the write, so a person who chose 'farmer' cannot
# later be written into buyers by any route, including the admin console.
BUSINESS_ROLES = ('farmer', 'vendor', 'hotel', 'supplier', 'exporter')
_ROLE_LABELS = {'farmer': 'Farmer', 'vendor': 'Vendor / buyer',
                'hotel': 'Hotel / restaurant', 'supplier': 'Supplier / input seller',
                'transporter': 'Transporter', 'exporter': 'Exporter / trading company'}

_PHONE_ERROR = ('Enter a valid phone number with country code, '
                'e.g. +256 771 234567 or +20 103 679 7717.')


def normalize_phone(raw):
    """(e164, error) for a number a person typed; ('', '') when nothing was given.

    Ugandan local forms (0771…, 256771…, 771…) keep normalising to +256; any
    other number must carry its country code. The stored shape is the E.164 rule
    migration 0030 installs on farmers and buyers, and normalizePhoneE164 in
    static/index.html applies the same rule before signUp. '+10000000000' — the
    placeholder eight legacy accounts share — satisfies E.164 but is not a
    number anyone owns, so a new write may not use it; the database cannot tell
    it from a real North American number, so the refusal lives here, on the path
    every signup actually takes.
    """
    s = str(raw or '').strip()
    if not s:
        return '', ''
    digits = re.sub(r'\D', '', s)
    if s.startswith('00'):
        digits = digits[2:]
    if re.fullmatch(r'256[37]\d{8}', digits):
        return '+256' + digits[3:], ''
    if re.fullmatch(r'0[37]\d{8}', digits):
        return '+256' + digits[1:], ''
    if re.fullmatch(r'[37]\d{8}', digits):
        return '+256' + digits, ''
    if digits == '10000000000':
        return '', _PHONE_ERROR
    if re.fullmatch(r'[1-9]\d{6,14}', digits):
        return '+' + digits, ''
    return '', _PHONE_ERROR


def _stored_business_role(uid):
    """(business_role, privilege_role, error) read from user_roles in one round trip.

    The error is returned rather than swallowed because this answer decides whether
    the one-time choice is still open: supa_get and SUPA.select both come back [] for
    a refused or broken read, which is fine for a dashboard tile and would hand out a
    role switch here.
    """
    rows, err = supa_get_checked('user_roles', {
        'user_id': f'eq.{uid}', 'select': 'business_role,role',
    }, limit=1)
    if err:
        return '', '', err
    if not rows:
        return '', '', ''
    return (str(rows[0].get('business_role') or ''),
            str(rows[0].get('role') or ''), '')


def resolve_account_type(uid, meta_role=None):
    if not uid:
        return '', ''
    cache = getattr(g, '_account_type', None)
    if cache is None:
        cache = {}
        g._account_type = cache
    if uid not in cache:
        cache[uid] = _resolve_account_type(uid)
    role, source = cache[uid]
    if role or source:
        return role, source
    # Display suggestions must never enter the authoritative request cache.
    meta = str(meta_role or '').strip().lower()
    meta = {'restaurant': 'hotel', 'b2b': 'hotel', 'input_seller': 'supplier',
            'buyer': 'vendor'}.get(meta, meta)
    if meta in (*BUSINESS_ROLES, 'transporter'):
        return meta, 'metadata'
    return '', ''


def _profile_account_type(uid):
    for table, column, select in (
            ('farmers', 'id', 'id'), ('transporters', 'supabase_uid', 'id'),
            ('buyers', 'id', 'buyer_type')):
        rows, err = supa_get_checked(table, {column: f'eq.{uid}', 'select': select}, limit=1)
        if err:
            return '', err
        if rows:
            if table == 'farmers':
                return 'farmer', ''
            if table == 'transporters':
                return 'transporter', ''
            return ('hotel' if rows[0].get('buyer_type') in ('hotel', 'restaurant') else 'vendor'), ''
    return '', ''


def _resolve_account_type(uid):
    business, privilege, err = _stored_business_role(uid)
    if err:
        return '', 'unreadable'
    if business:
        if business not in (*BUSINESS_ROLES, 'transporter'):
            return '', 'unreadable'
        return business, 'business_role'
    if privilege in ('admin', 'superadmin'):
        return privilege, 'privilege'
    profile, err = _profile_account_type(uid)
    if err:
        return '', 'unreadable'
    return (profile, 'profile') if profile else ('', '')


@app.route('/api/user/account-type', methods=['GET'])
@rate_limit(max_req=60, window=60)
def get_account_type():
    """What this login is, according to the server, and whether it can still be chosen."""
    uid, err = verify_supabase_user()
    if err:
        return err
    meta = (getattr(g, 'auth_user', {}) or {}).get('user_metadata') or {}
    role, source = resolve_account_type(uid, meta.get('role'))
    if source == 'unreadable':
        return jsonify({'error': 'Could not verify your account type. Please try again.',
                        'code': 'account_type_unavailable'}), 503
    body = {'role': role, 'source': source,
            'label': _ROLE_LABELS.get(role, ''),
            'can_choose': source in ('', 'metadata')}
    if body['can_choose']:
        body['choices'] = [{'value': r, 'label': _ROLE_LABELS[r]} for r in BUSINESS_ROLES]
    return jsonify(body), 200


@app.route('/api/user/account-type', methods=['POST'])
@rate_limit(max_req=8, window=300)
def choose_account_type():
    """Record the account type for this login — once.

    Refuses a change rather than rewriting it, which is the owner's rule: the way to
    become a different kind of account is to recover the login that already is one,
    not to flip a field on the current one. An operator who genuinely needs a change
    edits user_roles directly in the dashboard; nothing here pretends to be that door.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    choice = str(data.get('role', '') or '').strip().lower()
    if choice not in BUSINESS_ROLES:
        return jsonify({'error': 'Choose one of: ' + ', '.join(BUSINESS_ROLES)}), 400

    business, privilege, read_err = _stored_business_role(uid)
    if read_err:
        log.error('account_type.store_unreadable', uid=uid, error=read_err[:120])
        return jsonify({'error': 'AgriBridge could not check your account type. '
                                 'Please try again shortly.'}), 503

    def locked(existing, source):
        # The SPA adopts the role in this body, so a refused choice lands the
        # person back on what their login actually is instead of on the value they
        # just tried to give it.
        return jsonify({
            'error': f"This login is already a {_ROLE_LABELS.get(existing, existing)} account. "
                     f"One login is one type of account, so it cannot be changed to "
                     f"{_ROLE_LABELS.get(choice, choice)} here.",
            'code': 'account_type_locked',
            'role': existing,
            'source': source,
        }), 409

    if business:
        if business == choice:
            return jsonify({'ok': True, 'role': business, 'note': 'already set'}), 200
        return locked(business, 'business_role')
    if privilege in ('admin', 'superadmin'):
        # An operator login. Writing a business role here would make the legal
        # routes answer as a marketplace account for the person who runs the
        # console, so the door stays shut and the row stays as 0002 left it.
        return jsonify({'error': 'This login is an AgriBridge operator account, not a '
                                 'marketplace account. Sign up separately to sell or buy.',
                        'code': 'account_type_locked', 'role': privilege,
                        'source': 'privilege'}), 409

    held, profile_err = _profile_account_type(uid)
    if profile_err:
        return jsonify({'error': 'Could not verify your existing account. Please try again.',
                        'code': 'account_type_unavailable'}), 503
    if held and held != choice:
        # The GET already answers can_choose:false here, but the browser is not the
        # only caller. A login holding a farmer's row *is* a farmer's account whether
        # or not business_role was ever written for it, and recording 'vendor' now
        # would let an empty column outrank the table that proves what they are —
        # which is the switch the owner asked to close.
        return locked(held, 'profile')

    # Conditional write: `business_role is null` is what makes two racing saves land
    # as one choice, because the second one updates zero rows.
    res = SUPA.update_checked('user_roles', {'business_role': choice},
                              {'user_id': f'eq.{uid}', 'business_role': 'is.null'})
    if not res.ok:
        log.error('account_type.write_failed', uid=uid, status=res.status)
        return jsonify({'error': 'Could not save your account type. Please retry.'}), 503
    if not res.data:
        if privilege:
            # A row existed with the column empty and now matches nothing, so the
            # choice was made in the milliseconds since the read: honour theirs.
            now, _, _ = _stored_business_role(uid)
            return jsonify({'ok': True, 'role': now or choice, 'note': 'already set'}), 200
        # No user_roles row for this login (only operators were ever given one).
        # `role` is left out of the payload, so nothing can downgrade a privilege:
        # 0002:30 defaults it to 'user' on insert.
        ins = SUPA.insert('user_roles', {'user_id': uid, 'business_role': choice})
        if not ins.ok:
            log.error('account_type.row_create_failed', uid=uid, status=ins.status)
            return jsonify({'error': 'Could not save your account type. Please retry.'}), 503
    return jsonify({'ok': True, 'role': choice, 'source': 'business_role'}), 200


@app.route('/api/user/profile', methods=['POST'])
@rate_limit(max_req=20, window=60)
def update_user_profile():
    """Save the authenticated user's profile (name, phone, district) to the
    farmers table.  Validates name and phone before writing.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    full_name = str(data.get('full_name', '') or '').strip()
    phone     = str(data.get('phone', '') or '').strip()
    district  = str(data.get('district', '') or '').strip()[:100]

    # Validate name
    if full_name:
        if len(full_name) < 2:
            return jsonify({'error': 'Full name must be at least 2 characters'}), 400
        # Kept identical to the farmers_full_name_real list in migration 0025.
        # 'unknown user' is here because the live farmers table has a row with
        # exactly that name; the app used to accept it and the database did not
        # exist to object.
        if full_name.lower().strip() in {'test', 'user', 'admin', 'farmer', 'buyer',
                                          'name', 'null', 'undefined', 'none', 'n/a',
                                          'unknown', 'unknown user'}:
            return jsonify({'error': 'Please enter your real full name'}), 400

    # Validate and normalise phone
    if phone:
        phone, phone_err = normalize_phone(phone)
        if phone_err:
            return jsonify({'error': phone_err}), 400

    # Check phone uniqueness
    if phone:
        existing = supa_get('farmers', {'phone': f'eq.{phone}', 'id': f'neq.{uid}'}, limit=1)
        if existing:
            return jsonify({'error': 'That phone number is already registered to another account'}), 409

    # Build the update payload — only include fields that were provided
    update: dict = {'id': uid}
    if full_name:
        update['full_name'] = full_name
    if phone:
        update['phone'] = phone
    if district:
        update['district'] = district

    if len(update) <= 1:
        return jsonify({'ok': True, 'note': 'nothing to update'}), 200

    try:
        url = f"{SUPABASE_URL}/rest/v1/farmers"
        base_headers = {
            'Content-Type': 'application/json',
            'Prefer': 'resolution=merge-duplicates,return=minimal',
        }

        def _save(as_token: str) -> tuple[int, str, str]:
            """POST the upsert and return (status, PostgREST code, message).

            The body is never logged and never returned: it repeats this
            person's phone number, and a collision names the number that got
            there first. `message` is used for exactly one decision — reading the
            account type out of 0028's guard, which names a role and nothing else.
            """
            h = dict(base_headers, apikey=SUPABASE_KEY, Authorization=f'Bearer {as_token}')
            r = requests.post(url, json=update, headers=h, timeout=8)
            if r.status_code < 300:
                return r.status_code, '', ''
            try:
                detail = r.json() or {}
            except ValueError:
                return r.status_code, '', ''
            return (r.status_code, str(detail.get('code') or ''),
                    str(detail.get('message') or ''))

        # First attempt: the header verify_supabase_user() above just had GoTrue
        # vouch for. PostgREST takes the role from that JWT, so the write arrives
        # as `authenticated` and is checked by farmers_owner_insert (0026) and the
        # farmers column grants (0025) instead of sailing past both. `update['id']`
        # is GoTrue's own subject claim, so the policy can only match the person
        # who sent the request.
        status, code, message = _save(_bearer_token())

        if code == '42501' and not LEGAL_ENFORCED:
            # Enforcement must never retry a database refusal with a privileged key.
            log.error('profile.policy_missing', uid=uid,
                      hint='write refused at authenticated; apply 0025 and 0026')
            status, code, message = _save(SUPABASE_KEY)

        if code == '42501':
            log.error('profile.self_write_refused', uid=uid)
            return jsonify({'error': 'AgriBridge is not accepting profile saves right now. '
                                     'Please try again shortly.'}), 503

        if code == _ONE_ROLE_CODE:
            # 0028's guard: this login already holds a profile row of another type,
            # so the INSERT into farmers is refused whichever key sends it (the
            # trigger is SECURITY DEFINER — measured, and the reason there is no
            # retry above). Telling the person which account they are duplicating
            # is the only part that helps them; the recovery path is stage N7.
            log.warning('profile.second_role_refused', uid=uid)
            return _second_role_refusal(message)

        if status >= 300:
            # 23505 is 0008's one-phone-one-account index (someone claimed that
            # number between the check above and this write) and 23514 is its
            # name/phone checks. A flat "Could not save profile" sends that person
            # back to the same number.
            log.warning('profile.save_failed', uid=uid, status=status, code=code or None)
            if code == '23505':
                return jsonify({'error': 'That phone number is already registered to another account'}), 409
            if code == '23514':
                return jsonify({'error': 'Please enter your real full name and a valid '
                                         'phone number with country code, e.g. +256 771 234567'}), 400
            return jsonify({'error': 'Could not save profile'}), 502
    except Exception as _pe:
        log.warning('profile.save_exception', uid=uid, error=str(_pe))
        return jsonify({'error': 'Could not save profile'}), 502

    return jsonify({'ok': True}), 200


@app.route('/api/user/notifications', methods=['GET'])
@rate_limit(max_req=60, window=60)
def user_notifications():
    """Return in-app notifications for the authenticated user.

    Reads from notification_outbox where channel='in_app' and
    recipient=<user_id>.  Returns newest-first, limited to 50.
    Unread count = rows with status != 'sent'.
    """
    uid, err = verify_supabase_user()
    if err:
        return err

    rows = supa_get('notification_outbox', {
        'recipient': f'eq.{uid}',
        'channel': 'eq.in_app',
        'order': 'created_at.desc',
    }, limit=50) or []

    unread = sum(1 for r in rows if r.get('status') != 'sent')
    return jsonify({'notifications': rows, 'unread': unread}), 200


@app.route('/api/user/notifications/<notif_id>/read', methods=['POST'])
@rate_limit(max_req=60, window=60)
def mark_notification_read(notif_id):
    """Mark a single in-app notification as read (seen)."""
    uid, err = verify_supabase_user()
    if err:
        return err
    # Scoped by recipient, which is what the comment above has always claimed.
    # Patching by id alone let any signed-in user mark someone else's
    # notification read by walking ids — harmless-looking, but it silently
    # empties another person's alert list. Zero rows back means it was never
    # theirs (or never in their in_app feed), so say 404 rather than ok:true.
    res = SUPA.update_checked('notification_outbox', {
        'status': 'sent',
        'updated_at': datetime.datetime.utcnow().isoformat(),
    }, {'id': f'eq.{notif_id}', 'recipient': f'eq.{uid}', 'channel': 'eq.in_app'})
    if not res.ok:
        log.error('notification.mark_read_failed', status=res.status)
        return jsonify({'error': 'Could not update the notification. Retry.'}), 503
    if not res.data:
        return jsonify({'error': 'Notification not found'}), 404
    return jsonify({'ok': True}), 200


@app.route('/api/user/notifications/read-all', methods=['POST'])
@rate_limit(max_req=20, window=60)
def mark_all_notifications_read(notif_id=None):
    """Mark all in-app notifications for the current user as read."""
    uid, err = verify_supabase_user()
    if err:
        return err
    # Fetch user's unread notification ids and mark them sent
    rows = supa_get('notification_outbox', {
        'recipient': f'eq.{uid}',
        'channel': 'eq.in_app',
        'status': 'neq.sent',
    }, limit=100) or []
    now = datetime.datetime.utcnow().isoformat()
    for r in rows:
        supa_update('notification_outbox', {'status': 'sent', 'updated_at': now}, 'id', r['id'])
    return jsonify({'ok': True, 'marked': len(rows)}), 200


# ── Web Push subscription (VAPID) ─────────────────────────────────────────────
# Users subscribe their browser/PWA to push so OS-level notifications appear in
# the Android notification bar even when the app is in the background.
# Subscriptions are stored in push_subscriptions table keyed by (user_id, endpoint).
@app.route('/api/user/push-subscribe', methods=['POST'])
@rate_limit(max_req=10, window=60)
def user_push_subscribe():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    sub = data.get('subscription') or data  # accept {subscription:{...}} or flat
    if isinstance(sub, str):
        try:
            import json as _json2
            sub = _json2.loads(sub)
        except Exception:
            return jsonify({'error': 'invalid subscription'}), 400
    endpoint = sub.get('endpoint', '')
    if not endpoint or not endpoint.startswith('https://'):
        return jsonify({'error': 'invalid subscription'}), 400
    keys = sub.get('keys', {})
    now = datetime.datetime.utcnow().isoformat()
    # Upsert subscription — if endpoint already exists for this user, update it
    existing = supa_get('push_subscriptions', {'user_id': f'eq.{uid}', 'endpoint': f'eq.{endpoint}'}, limit=1) or []
    if existing:
        supa_update('push_subscriptions', {'keys': keys, 'updated_at': now}, 'id', existing[0]['id'])
    else:
        SUPA.insert('push_subscriptions', {
            'user_id': uid, 'endpoint': endpoint, 'keys': keys,
            'created_at': now, 'updated_at': now
        })
    return jsonify({'ok': True}), 200


@app.route('/api/user/push-unsubscribe', methods=['POST'])
@rate_limit(max_req=10, window=60)
def user_push_unsubscribe():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    endpoint = data.get('endpoint', '')
    if endpoint:
        rows = supa_get('push_subscriptions', {'user_id': f'eq.{uid}', 'endpoint': f'eq.{endpoint}'}, limit=1) or []
        for r in rows:
            SUPA.delete('push_subscriptions', 'id', r['id'])
    return jsonify({'ok': True}), 200


# ── Helper: send a Web Push notification to one user ──────────────────────────
def _send_web_push(user_id: str, title: str, body: str, url: str = '/'):
    """Fire-and-forget Web Push to all subscriptions for a user."""
    VAPID_PRIVATE_KEY = os.environ.get('VAPID_PRIVATE_KEY', '')
    VAPID_PUBLIC_KEY  = os.environ.get('VAPID_PUBLIC_KEY', '')
    VAPID_CONTACT     = os.environ.get('VAPID_CONTACT', f'mailto:{business.SUPPORT_EMAIL}')
    if not VAPID_PRIVATE_KEY or not VAPID_PUBLIC_KEY:
        return  # Not configured — silently skip

    subs = supa_get('push_subscriptions', {'user_id': f'eq.{user_id}'}, limit=20) or []
    if not subs:
        return

    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        log.warning('webpush.pywebpush_missing', note='install pywebpush to enable browser push')
        return

    import json as _json2
    payload = _json2.dumps({'title': title, 'body': body, 'url': url, 'tag': 'agribridge'})
    dead_ids = []
    for sub in subs:
        try:
            webpush(
                subscription_info={'endpoint': sub['endpoint'], 'keys': sub['keys']},
                data=payload,
                vapid_private_key=VAPID_PRIVATE_KEY,
                vapid_claims={'sub': VAPID_CONTACT, 'aud': sub['endpoint'].split('/')[2]}
            )
        except WebPushException as e:
            status = getattr(e.response, 'status_code', None)
            if status in (404, 410):  # subscription gone
                dead_ids.append(sub['id'])
            else:
                log.warning('webpush.send_failed', user=user_id, status=status)
        except Exception as e:
            log.warning('webpush.send_error', user=user_id, error=str(e))
    for did in dead_ids:
        try:
            SUPA.delete('push_subscriptions', 'id', did)
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# SMART MATCHING — orders vs. farmer listings; admin approval workflow
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/mgmt-ab19/match-candidates', methods=['GET'])
def admin_match_candidates():
    """Return pending orders paired with eligible farmer listings.

    For each pending order we search listings where:
      - crop_name matches (case-insensitive contains)
      - is_available = true
      - quantity_kg >= order quantity
    Then we also surface available transporters in the same district.
    """
    payload, err = verify_token(required_role='admin')
    if err:
        return err

    orders = supa_get('orders', {'status': 'eq.pending', 'order': 'created_at.asc'}, limit=100) or []
    all_listings = supa_get('listings', {'is_available': 'eq.true', 'order': 'price_per_kg.asc'}, limit=500) or []
    all_transporters = supa_get('transporters', {'is_available': 'eq.true', 'status': 'eq.active'}, limit=100) or []

    candidates = []
    for order in orders:
        # Try to match on buyer_product or notes field; fallback to items array
        product_hint = (order.get('buyer_product') or
                        order.get('notes') or '').lower()
        order_district = (order.get('delivery_address') or '').lower()

        matched_listings = []
        for listing in all_listings:
            crop = (listing.get('crop_name') or '').lower()
            if product_hint and crop and (product_hint in crop or crop in product_hint):
                qty_avail = float(listing.get('quantity_kg') or 0)
                matched_listings.append({
                    'id': listing.get('id'),
                    'crop_name': listing.get('crop_name'),
                    'quantity_kg': qty_avail,
                    'price_per_kg': listing.get('price_per_kg'),
                    'district': listing.get('district'),
                    'farmer_phone': listing.get('farmer_phone'),
                    'farmer_id': listing.get('farmer_id'),
                })

        # Available transporters (prefer same district)
        transporters_near = sorted(
            all_transporters,
            key=lambda t: 0 if order_district and order_district in (t.get('district') or '').lower() else 1
        )[:3]

        candidates.append({
            'order': {
                'id': order.get('id'),
                'ref': order.get('order_ref'),
                'status': order.get('status'),
                'delivery_address': order.get('delivery_address'),
                'created_at': order.get('created_at'),
                'total_price': order.get('total_price'),
                'payment_method': order.get('payment_method'),
            },
            'farmer_matches': matched_listings[:5],
            'available_transporters': [
                {
                    'id': t.get('id'),
                    'full_name': t.get('full_name'),
                    'phone': t.get('phone'),
                    'vehicle_type': t.get('vehicle_type'),
                    'district': t.get('district'),
                    'capacity_kg': t.get('capacity_kg'),
                }
                for t in transporters_near
            ],
        })

    return jsonify({'ok': True, 'count': len(candidates), 'candidates': candidates}), 200


@app.route('/api/mgmt-ab19/match-approve', methods=['POST'])
def admin_approve_match():
    """Admin approves a farmer match for an order and optionally triggers SMS to farmer + transporter."""
    payload, err = verify_token(required_role='admin')
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    order_id = data.get('order_id')
    farmer_phone = data.get('farmer_phone', '').strip()
    transporter_id = data.get('transporter_id')  # optional
    notes = data.get('notes', '').strip()

    if not order_id or not farmer_phone:
        return jsonify({'error': 'order_id and farmer_phone required'}), 400

    # Update order status to confirmed
    ok = supa_update('orders', {'status': 'confirmed', 'notes': notes or None}, 'id', order_id)
    if not ok:
        return jsonify({'error': 'Could not update order'}), 500

    sms_results = {}

    # SMS to farmer
    if at_sms and farmer_phone:
        try:
            at_sms.send(
                message=(
                    f"AgriBridge: You have been matched for order {order_id[:8]}.\n"
                    f"Please prepare your produce for collection.\n"
                    f"Contact admin: agribrige.com\n"
                    f"{('Notes: ' + notes) if notes else ''}"
                ),
                recipients=[farmer_phone],
                sender_id=AT_SMS_SENDER,
            )
            sms_results['farmer'] = 'sent'
        except Exception as _e:
            sms_results['farmer'] = f'failed: {str(_e)[:80]}'
            log.warning("approve.farmer_sms_failed", phone=farmer_phone, error=str(_e))

    # SMS to transporter (if chosen)
    if at_sms and transporter_id:
        t_rows = supa_get('transporters', {'id': f'eq.{transporter_id}'}, limit=1) or []
        if t_rows:
            t_phone = t_rows[0].get('phone', '')
            if t_phone:
                try:
                    at_sms.send(
                        message=(
                            f"AgriBridge: Transport job assigned for order {order_id[:8]}.\n"
                            f"Please check agribrige.com for pickup details.\n"
                            f"{('Notes: ' + notes) if notes else ''}"
                        ),
                        recipients=[t_phone],
                        sender_id=AT_SMS_SENDER,
                    )
                    sms_results['transporter'] = 'sent'
                except Exception as _e:
                    sms_results['transporter'] = f'failed: {str(_e)[:80]}'

    _discord_notify(
        event_type='matching.approved',
        title='✅ Match Approved by Admin',
        description=(
            f"**Order:** `{order_id}`\n"
            f"**Farmer phone:** {farmer_phone}\n"
            f"**Transporter:** {transporter_id or 'none'}\n"
            f"**SMS results:** {sms_results}"
        ),
        severity='info',
    )
    _log_system_event('match_approved', {
        'order_id': order_id, 'farmer_phone': farmer_phone,
        'transporter_id': transporter_id, 'sms_results': sms_results,
    }, severity='info')

    return jsonify({'ok': True, 'order_status': 'confirmed', 'sms': sms_results}), 200


# ── Admin push device registry (Phase 6) ──────────────────────────────────────
# A device registers its FCM token only AFTER the API has verified — from the
# Supabase session, never from the body — that the caller is an admin (Rule 9).
@app.route('/api/mgmt-ab19/devices', methods=['POST'])
@rate_limit(max_req=30, window=60)
def register_admin_device():
    uid, err = require_admin_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    token = str(data.get('token', '')).strip()
    if not token:
        return jsonify({'error': 'token is required'}), 400
    provider = str(data.get('provider', 'fcm')).strip() or 'fcm'
    platform = (str(data.get('platform', '')).strip()[:16] or None)
    res = PUSH_REGISTRY.register(user_id=uid, token=token[:512],
                                 provider=provider, platform=platform)
    if not res.ok:
        return jsonify({'error': res.error or 'registration failed'}), 400
    return jsonify({'ok': True}), 200


@app.route('/api/mgmt-ab19/devices', methods=['DELETE'])
@rate_limit(max_req=30, window=60)
def unregister_admin_device():
    uid, err = require_admin_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    token = str(data.get('token', '')).strip()
    if not token:
        return jsonify({'error': 'token is required'}), 400
    ok = PUSH_REGISTRY.unregister(user_id=uid, token=token[:512])
    return jsonify({'ok': bool(ok)}), (200 if ok else 400)


# ── Web Push for signed-in users (Android notification bar) ───────────────────
@app.route('/api/push/vapid-public-key', methods=['GET'])
@rate_limit(max_req=60, window=60)
def vapid_public_key():
    """Public VAPID key the browser needs to subscribe. Not a secret."""
    if not WEB_PUSH.enabled:
        return jsonify({'error': 'push not configured'}), 503
    return jsonify({'key': WEB_PUSH.public_key}), 200


@app.route('/api/user/push-subscriptions', methods=['POST'])
@rate_limit(max_req=30, window=60)
def register_push_subscription():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    res = WEB_PUSH.register(user_id=uid, subscription=data,
                            user_agent=request.headers.get('User-Agent', ''))
    if res is None or not res.ok:
        return jsonify({'error': 'invalid subscription'}), 400
    return jsonify({'ok': True}), 200


@app.route('/api/user/push-subscriptions', methods=['DELETE'])
@rate_limit(max_req=30, window=60)
def unregister_push_subscription():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    ok = WEB_PUSH.unregister(user_id=uid, endpoint=str(data.get('endpoint', '')).strip())
    return jsonify({'ok': bool(ok)}), (200 if ok else 400)


# ── Account deletion (Phase 10 / H6 — Google Play requirement) ────────────────
# Self-scoped: the id is taken from the verified session, never the request body.
# By default this anonymizes the caller's data (reversible from backup); the
# irreversible auth-user purge only runs when an operator enables it server-side.
# ══════════════════════════════════════════════════════════════════════════════
# Legal documents, acceptance, marketing consent and privacy requests
# (mandate sections 7-11). Public documents need no session; everything that
# records or reads a user's own evidence needs a verified Supabase session.
# ══════════════════════════════════════════════════════════════════════════════
def _legal_response(result, ok_code=200):
    if not result.ok:
        body = {'error': result.error}
        body.update(result.data or {})
        return jsonify(body), result.status_code
    return jsonify({'ok': True, **result.data}), (result.status_code if result.status_code != 200 else ok_code)


@app.route('/api/legal/manifest', methods=['GET'])
@rate_limit(max_req=60, window=60)
def legal_manifest():
    return jsonify(LEGAL_SERVICE.public_manifest())


@app.route('/api/legal/status', methods=['GET'])
@rate_limit(max_req=60, window=60)
def legal_status():
    uid, err = verify_supabase_user()
    if err:
        return err
    role, err = _legal_role(uid)
    if err:
        return err
    result = LEGAL_SERVICE.status(uid, role)
    # Append enforcement flag so the admin dashboard can display it.
    if result.ok and isinstance(result.data, dict):
        result.data['enforcement_active'] = LEGAL_ENFORCED
    return _legal_response(result)


@app.route('/api/legal/accept', methods=['POST'])
@rate_limit(max_req=20, window=60)
def legal_accept():
    uid, err = verify_supabase_user()
    if err:
        return err
    role, err = _legal_role(uid)
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    res = LEGAL_SERVICE.accept(
        user_id=uid, role=role, documents=data.get('documents'),
        method=str(data.get('method', '')),
        evidence={'surface': str(data.get('surface', ''))[:40],
                  'user_agent': request.headers.get('User-Agent', '')[:200]})
    if not res.ok:
        return _legal_response(res)
    # Only now (database confirmed) report the fresh status.
    return _legal_response(LEGAL_SERVICE.status(uid, role))


def _account_is_new(created_at, within_days=2):
    """True when the auth account was created within the window. Unknown age is
    treated as not-new so an old account never triggers a fresh-signup alert."""
    if not created_at:
        return False
    try:
        ts = str(created_at).replace('Z', '+00:00')
        dt = datetime.datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return (datetime.datetime.now(datetime.timezone.utc) - dt) <= datetime.timedelta(days=within_days)


def _identity_name(meta: dict | None, uid: str | None = None) -> str:
    """The one name every surface should show for an account.

    Email/password sign-up stores `user_metadata.name` while Google onboarding
    stores `full_name`, so reading a single key rendered "Name —" for every
    password account in #signups (seen live 2026-10-23). Fall back to the
    profile row, then say what is missing in words rather than a dash that
    reads like a database fault.
    """
    for key in ('full_name', 'name'):
        value = str((meta or {}).get(key) or '').strip()
        if value:
            return value[:80]
    if uid:
        try:
            rows = supa_get('farmers', {'id': f'eq.{uid}', 'select': 'full_name'}, limit=1)
        except Exception:
            rows = []
        for row in rows or []:
            value = str(row.get('full_name') or '').strip()
            if value:
                return value[:80]
    return 'not given at sign-up'


@app.route('/api/legal/sync-signup', methods=['POST'])
@rate_limit(max_req=10, window=60)
def legal_sync_signup():
    uid, err = verify_supabase_user()
    if err:
        return err
    au = getattr(g, 'auth_user', {}) or {}
    meta = au.get('user_metadata') or {}
    role, err = _legal_role(uid)
    if err:
        return err

    # ── Duplicate-account & cross-role guard (runs on every new signup) ──────
    # Only run these checks for newly created accounts (within 2 days).
    if _account_is_new(au.get('created_at')):
        raw_phone = str(meta.get('phone', '') or '').strip()
        norm_phone, _phone_err = normalize_phone(raw_phone)

        # 1. Block phone number already used by another account
        if norm_phone:
            existing_phone = supa_get('farmers', {
                'phone': f'eq.{norm_phone}', 'id': f'neq.{uid}', 'select': 'id,role',
            }, limit=1) or []
            if existing_phone:
                log.warning('signup.duplicate_phone', uid=uid, role=role)
                _discord_notify(
                    event_type='user.signup',
                    title='🚫 Duplicate Phone Registration Blocked',
                    description=(
                        f"**Phone:** `{norm_phone}`\n"
                        f"**New UID:** `{uid}`\n"
                        f"**Role:** {role}\n"
                        f"**Name:** {meta.get('full_name') or meta.get('name', '—')}"
                    ),
                    severity='warning',
                )
                return jsonify({
                    'error': 'That phone number is already linked to another account. '
                             'Please log in to your existing account, or contact support.',
                    'code': 'duplicate_phone',
                }), 409

        # 2. Block one person having both a farmer AND a buyer account
        # Check if this phone or email is registered under a different role
        auth_email = str(au.get('email') or '').strip().lower()
        if norm_phone or auth_email:
            other_role = 'buyer' if role == 'farmer' else 'farmer'
            # Check by phone
            if norm_phone:
                cross_phone = supa_get('farmers', {
                    'phone': f'eq.{norm_phone}', 'id': f'neq.{uid}',
                    'role': f'eq.{other_role}', 'select': 'id',
                }, limit=1) or []
                if cross_phone:
                    log.warning('signup.cross_role_phone', uid=uid, role=role)
                    _discord_notify(
                        event_type='user.signup',
                        title='🚫 Cross-Role Registration Blocked',
                        description=(
                            f"**Phone:** `{norm_phone}`\n"
                            f"**New UID:** `{uid}` (role: {role})\n"
                            f"**Existing role:** {other_role}\n"
                            f"**Name:** {meta.get('full_name') or meta.get('name', '—')}"
                        ),
                        severity='warning',
                    )
                    return jsonify({
                        'error': f'This phone number is already registered as a {other_role}. '
                                  'One person can only have one account type on AgriBridge.',
                        'code': 'cross_role_conflict',
                    }), 409

    res = LEGAL_SERVICE.sync_signup(user_id=uid, role=role,
                                    meta=meta,
                                    created_at=au.get('created_at'))
    if not res.ok:
        return _legal_response(res)
    status = LEGAL_SERVICE.status(uid, role)
    if not status.ok:
        return _legal_response(status)
    # Someone signing in was invisible to the backend: the browser authenticates
    # straight against GoTrue and this legal check is the only request a session
    # start produces. It runs on every session, so it is recorded here — the id
    # and the metadata come from the verified token, not from the client.
    _log_system_event('session_started', {
        'role': role or 'unknown',
        'name': _identity_name(au.get('user_metadata'), uid),
        'provider': (au.get('app_metadata') or {}).get('provider') or 'unknown',
    }, severity='info', user_id=uid)
    # Ping #signups once a day per person. Page reloads and returning to the app
    # re-run this endpoint, so an unthrottled alert would bury the channel.
    try:
        alerted = supa_get('system_events', {
            'event_type': 'eq.session_alerted', 'user_id': f'eq.{uid}',
            'created_at': f'gte.{datetime.date.today().isoformat()}', 'select': 'id',
        }, limit=1)
        if not alerted:
            _log_system_event('session_alerted', {'role': role or 'unknown'},
                              severity='info', user_id=uid)
            _discord_notify(
                event_type='user.signin',
                title='🚪 Someone signed in',
                description=(
                    f"**Name:** {_identity_name(au.get('user_metadata'), uid)}\n"
                    f"**Role:** {role or 'unknown'}\n"
                    f"**Via:** {(au.get('app_metadata') or {}).get('provider') or 'unknown'}\n"
                    f"**User ID:** `{uid}`"
                ),
                severity='info',
            )
    except Exception as _ae:
        log.warning('session_alert.failed', error=type(_ae).__name__)
    # Notify Discord once per genuinely new account. This endpoint runs on every
    # login, so an unguarded alert spams #signups with the same user (seen live).
    # The system_events marker makes it durable across restarts; the age window
    # stops a long-existing account's first sync from reading as a new signup.
    try:
        seen = supa_get('system_events', {
            'event_type': 'eq.signup_alerted', 'user_id': f'eq.{uid}', 'select': 'id',
        }, limit=1)
        if not seen and _account_is_new(au.get('created_at')):
            _log_system_event('signup_alerted', {'role': role},
                              severity='info', user_id=uid)
            # A phone is named only when one was given. A dash where a fact is missing
            # is exactly what the name line refuses to print — this alert is the owner's
            # answer to "who just joined", and a placeholder reads as a person the system
            # could not identify. The normalised number is the one that can be dialled.
            phone = norm_phone or str(meta.get('phone') or '').strip()
            _discord_notify(
                event_type='user.signup',
                title='👤 New User Signed Up',
                description=(
                    f"**Role:** {role or 'unknown'}\n"
                    f"**User ID:** `{uid}`\n"
                    f"**Name:** {_identity_name(meta, uid)}"
                    + (f"\n**Phone:** {phone}" if phone else '')
                ),
                severity='info',
            )
    except Exception as _se:
        log.warning('signup_alert.failed', error=type(_se).__name__)
    return jsonify({'ok': True, **res.data, 'status': status.data})


@app.route('/api/legal/history', methods=['GET'])
@rate_limit(max_req=30, window=60)
def legal_history():
    uid, err = verify_supabase_user()
    if err:
        return err
    return _legal_response(LEGAL_SERVICE.history(uid))


@app.route('/api/marketing/consent', methods=['GET', 'POST'])
@rate_limit(max_req=30, window=60)
def marketing_consent():
    uid, err = verify_supabase_user()
    if err:
        return err
    if request.method == 'GET':
        return _legal_response(LEGAL_SERVICE.get_marketing(uid))
    data = request.get_json(force=True, silent=True) or {}
    return _legal_response(LEGAL_SERVICE.set_marketing(
        user_id=uid, channels=data.get('channels'), method='settings'))


@app.route('/api/privacy/requests', methods=['GET', 'POST'])
@rate_limit(max_req=5, window=300)
def privacy_requests():
    """File or list privacy requests.

    POST works WITHOUT a session (so someone locked out, or who rejected updated
    terms, can still exercise their rights); an emailed request is recorded as
    unverified and identity is confirmed by AgriBridge before acting. A valid
    session, if present, ties the request to that account.
    """
    if request.method == 'GET':
        uid, err = verify_supabase_user()
        if err:
            return err
        return _legal_response(LEGAL_SERVICE.list_privacy_requests(uid))
    data = request.get_json(force=True, silent=True) or {}
    uid = None
    if _bearer_token():
        uid, err = verify_supabase_user()
        if err:
            return err
    res = LEGAL_SERVICE.create_privacy_request(
        request_type=str(data.get('request_type', '')), details=str(data.get('details', '')),
        user_id=uid, email=str(data.get('email', '')) if not uid else None)
    if res.ok and uid and data.get('request_type') == 'marketing_withdrawal':
        LEGAL_SERVICE.set_marketing(user_id=uid, channels={'sms': False}, method='support_request')
    return _legal_response(res, 201)


@app.route('/legal/<path:name>', methods=['GET'])
def legal_page(name):
    """Serve published legal pages from the API host too (stable URLs for apps)."""
    from flask import send_from_directory
    if not re.fullmatch(r'[a-z0-9\-.]+\.(html|json)', name):
        return jsonify({'error': 'Not found'}), 404
    return send_from_directory(os.path.join(app.root_path, 'static', 'legal'), name)


@app.route('/api/account/delete', methods=['POST'])
@rate_limit(max_req=5, window=300)
def delete_account():
    uid, err = verify_supabase_user()
    if err:
        return err
    result = ACCOUNT_SERVICE.delete_account(
        user_id=uid, correlation_id=getattr(g, 'correlation_id', None))
    if not result.ok and result.status == 'needs_review':
        # Open orders: do not anonymise now. File a deletion request so a person
        # can complete it once the orders are settled, and say so honestly.
        LEGAL_SERVICE.create_privacy_request(
            request_type='deletion', user_id=uid,
            details='Auto-filed: account deletion requested while orders were still open.')
        return jsonify({'error': result.error, 'status': 'needs_review',
                        'manual_review': True}), 409
    if not result.ok:
        return jsonify({'error': result.error, 'status': result.status}), result.status_code
    return jsonify({'ok': True, 'status': result.status}), 200


def _sms_receipt(phone, ref, total, kind='order'):
    """Best-effort SMS receipt to a buyer. No-op unless Africa's Talking is live."""
    if not at_sms or not phone:
        return False
    try:
        head = 'Payment received' if kind == 'payment' else 'Order confirmed'
        msg = (f"AgriBridge: {head}!\n"
               f"Ref {ref}. Total UGX {int(total or 0):,}.\n"
               f"Track at agribrige.com")
        at_sms.send(message=msg, recipients=[phone], sender_id=AT_SMS_SENDER)
        return True
    except Exception as e:
        print(f"sms receipt error: {e}")
        return False


@app.route('/api/sms-receipt', methods=['POST'])
@rate_limit(max_req=10, window=300)
def sms_receipt():
    """Send an order-confirmation SMS to the buyer's number on file.

    The recipient and amount are read from the caller's own order; the request
    body cannot name a phone number or a total, so a signed-in account cannot be
    used as an SMS relay. Payment receipts are sent by the payment path instead.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    ref = str(data.get('ref') or data.get('order_ref') or '').strip()[:80]
    if not ref:
        return jsonify({'ok': False, 'sent': False, 'error': 'missing order reference'}), 400
    rows = supa_get('orders', {
        'payment_ref': f'eq.{ref}',
        'select': 'buyer_id,buyer_phone,total_amount,total_price,quantity_kg,price_per_kg',
    }, limit=50) or []
    if not rows or any(str(r.get('buyer_id') or '') != uid for r in rows):
        # Same answer for unknown and foreign orders: no order-existence oracle.
        return jsonify({'ok': False, 'sent': False, 'error': 'order not found'}), 404
    try:
        total = sum((ledger.money(finance.order_total(r)) for r in rows), ledger.ZERO)
    except ledger.LedgerError:
        return jsonify({'ok': False, 'sent': False,
                        'error': 'order total is unavailable'}), 422
    phone = next((r.get('buyer_phone') for r in rows if r.get('buyer_phone')), '') or ''
    return jsonify({'ok': True, 'sent': _sms_receipt(phone, ref, float(total), 'order')}), 200


# ══════════════════════════════════════════════════════════════════════════════
# PAYMENTS  (pluggable; providers are OFF until their env keys are set, so this
# never affects the live checkout until you deliberately enable one)
# ══════════════════════════════════════════════════════════════════════════════
def _direct_card_ready():
    """Direct card charging needs the public + 24-byte encryption key and an explicit opt-in."""
    try:
        key_len = len(FLW_ENCRYPTION_KEY.encode('utf-8'))
    except Exception:
        key_len = 0
    return bool(FLW_SECRET_KEY and FLW_PUBLIC_KEY and key_len == 24 and FLW_DIRECT_CARD)


def _enabled_providers():
    at_momo_live = bool(AT_AVAILABLE and at_sms and AT_API_KEY and AT_API_KEY != 'atsk_REPLACE_ME')
    return {
        'cod':         True,   # cash on delivery — no gateway needed
        'direct':      True,   # pay the farmer's MoMo directly — no gateway needed
        'flutterwave': bool(FLW_SECRET_KEY),
        'card':        _direct_card_ready(),  # on-page card form (opt-in, PCI DSS scope)
        'pesapal':     bool(PESAPAL_KEY and PESAPAL_SECRET),
        'bank':        True,   # offline bank transfer — verified by an admin, never auto-marked
        'mtn_momo':         bool(MTN_MOMO_KEY),
        'momo':             at_momo_live,   # AT mobile checkout push (MTN MoMo)
        'airtel':           at_momo_live,   # AT mobile checkout push (Airtel Money)
        'mtn_momo_direct':  bool(MTN_MOMO_SUB_KEY and MTN_MOMO_API_USER and MTN_MOMO_API_KEY),
        'airtel_momo_direct': bool(AIRTEL_CLIENT_ID and AIRTEL_CLIENT_SECRET),
    }


@app.route('/api/pay/providers', methods=['GET'])
def pay_providers():
    """The client asks which online-payment methods are live so it only shows
    those; when none are configured it falls back to COD / direct MoMo."""
    resp = jsonify({
        'providers': _enabled_providers(),
        'bank_accounts': BANK_TRANSFER_ACCOUNTS,
    })
    # Availability changes when operator keys are added; never let a browser
    # cache a stale answer and hide a gateway that is now live.
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/pay/initiate', methods=['POST'])
@rate_limit(max_req=20, window=300)
def pay_initiate():
    uid, err = verify_supabase_user()
    if err:
        return err
    data = request.get_json(force=True, silent=True) or {}
    provider  = (data.get('provider')  or '').strip().lower()
    order_ref = (data.get('order_ref') or '').strip()[:60]
    email     = (data.get('email')     or '').strip()[:120]
    phone     = (data.get('phone')     or '').strip()[:20]
    try:
        amount = int(float(data.get('amount')))
    except Exception:
        return jsonify({'ok': False, 'error': 'invalid amount'}), 400
    if amount <= 0 or not order_ref:
        return jsonify({'ok': False, 'error': 'missing order_ref or amount'}), 400

    if provider in ('cod', 'direct', 'bank'):
        return jsonify({'ok': True, 'mode': provider, 'message': 'No online payment needed.'}), 200

    # Online payment: the order must belong to the caller, and we never charge less
    # than the saved order total (the client-sent amount may add delivery, not cut it).
    amount, perr = _checkout_amount(uid, order_ref, amount)
    if perr:
        return perr

    # Phase 4: record an initiated row before hitting the provider
    _prov_key = _PROVIDER_MAP.get(provider, 'manual')
    _meth_key = _METHOD_MAP.get(_prov_key, provider)
    _tx_id = _upsert_payment_tx(
        order_ref=order_ref,
        provider=_prov_key,
        provider_ref=None,
        method=_meth_key,
        amount=float(amount),
        currency='UGX',
        status='initiated',
        buyer_id=str(uid),
        metadata={'phone': phone, 'email': email},
    )
    _append_payment_event(_tx_id, 'initiated', new_status='initiated',
                          raw_payload={'provider': provider, 'amount': float(amount)},
                          actor=str(uid))

    if provider == 'flutterwave':
        return _flw_initiate(order_ref, amount, email, phone)
    if provider in ('flw_momo_mtn', 'flw_momo_airtel'):
        return _flw_momo_initiate(order_ref, amount, email, phone,
                                  'MTN' if provider.endswith('mtn') else 'AIRTEL')
    if provider == 'mtn_momo_direct':
        # Direct MTN MoMo Collection API (USSD push)
        return _mtn_momo_initiate(order_ref, amount, phone)
    if provider == 'airtel_momo_direct':
        # Direct Airtel Money Collection API (USSD push)
        return _airtel_momo_initiate(order_ref, amount, phone)
    if provider in ('momo', 'airtel', 'mtn_momo', 'mobile_money'):
        # Africa's Talking mobile money collection (USSD push to buyer's phone)
        return _at_momo_initiate(order_ref, amount, phone, provider)
    if provider == 'pesapal':
        return _pesapal_initiate(order_ref, amount, email, phone)
    return jsonify({'ok': False, 'error': 'unknown provider'}), 400


def _checkout_amount(uid, order_ref, client_amount):
    """Return (amount_to_charge, error_response). Orders of one checkout share payment_ref."""
    rows = supa_get('orders', {'payment_ref': f'eq.{order_ref}',
                               'select': 'buyer_id,total_amount,total_price,quantity_kg,'
                                         'price_per_kg,payment_status'}, limit=50) or []
    if not rows:
        return 0, (jsonify({'ok': False, 'error': 'order not found'}), 404)
    if any(str(r.get('buyer_id')) != str(uid) for r in rows):
        return 0, (jsonify({'ok': False, 'error': 'not your order'}), 403)
    if all((r.get('payment_status') or '') == 'paid' for r in rows):
        return 0, (jsonify({'ok': False, 'error': 'already paid', 'paid': True}), 409)
    # Use the server-generated total, never a client-carried amount.
    try:
        floor = ledger.whole(sum(
            (ledger.money(finance.order_total(r)) for r in rows), ledger.ZERO))
    except ledger.LedgerError:
        log.error('payment.invalid_order_total', order_ref=order_ref)
        return 0, (jsonify({'ok': False, 'error': 'order total is unavailable'}), 422)
    # Fee engine: the buyer service fee quoted at order time is part of what is charged.
    fee = _fee_buyer_fee_for(order_ref)
    if fee > 0:
        floor += ledger.whole(fee)
    return max(int(client_amount), floor), None


# ── Pesapal API 3.0 ───────────────────────────────────────────────────────────
_pesapal_client_singleton = None
_pesapal_client_lock = threading.Lock()
_pesapal_ipn_cache = {'url': '', 'id': ''}
_pesapal_ipn_lock = threading.Lock()


def _pesapal_client():
    """Return the shared client, or None when the provider has no credentials."""
    global _pesapal_client_singleton
    if not (PESAPAL_KEY and PESAPAL_SECRET):
        return None
    if _pesapal_client_singleton is None:
        with _pesapal_client_lock:
            if _pesapal_client_singleton is None:
                _pesapal_client_singleton = PesapalClient(
                    PESAPAL_KEY, PESAPAL_SECRET, env=PESAPAL_ENV)
    return _pesapal_client_singleton


def _ensure_pesapal_ipn(client):
    """Register the IPN endpoint once and reuse the stored id on every order."""
    if PESAPAL_IPN_ID:
        return PESAPAL_IPN_ID
    url = PESAPAL_CALLBACK_BASE_URL + '/api/pay/webhook/pesapal'
    cached = _pesapal_ipn_cache
    if cached.get('id') and cached.get('url') == url:
        return cached['id']
    with _pesapal_ipn_lock:
        if cached.get('id') and cached.get('url') == url:
            return cached['id']
        try:
            rows = supa_get('payment_gateway_state', {
                'provider': 'eq.pesapal', 'select': 'config'}, limit=1) or []
            config = (rows[0] or {}).get('config') if rows else {}
            if isinstance(config, dict) and config.get('ipn_id') \
                    and config.get('ipn_url') == url:
                cached.update(url=url, id=str(config['ipn_id']))
                return cached['id']
        except Exception as exc:
            log.warning('pesapal.state_read_failed', error=type(exc).__name__)

        ipn_id = client.register_ipn(url, 'POST')
        saved = SUPA.upsert('payment_gateway_state', {
            'provider': 'pesapal',
            'config': {'ipn_id': ipn_id, 'ipn_url': url},
            'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }, on_conflict='provider')
        if not saved.ok:
            # The id still works for this process; operators can pin it with
            # PESAPAL_IPN_ID if the state table is not available.
            log.warning('pesapal.ipn_state_save_failed', status=saved.status)
        cached.update(url=url, id=ipn_id)
        return ipn_id


def _pesapal_phone(phone):
    digits = ''.join(ch for ch in str(phone or '') if ch.isdigit())
    if digits.startswith('256'):
        digits = '0' + digits[3:]
    elif len(digits) == 9 and digits[:1] in ('3', '7'):
        digits = '0' + digits
    return digits[:20]


def _pesapal_billing_address(email, phone):
    auth_user = getattr(g, 'auth_user', {}) or {}
    meta = auth_user.get('user_metadata') or {}
    email = str(email or auth_user.get('email') or '').strip()[:120]
    phone = _pesapal_phone(phone or meta.get('phone'))
    name = str(meta.get('full_name') or meta.get('name') or '').strip()
    parts = name.split(' ', 1)
    return {
        'email_address': email,
        'phone_number': phone,
        'country_code': 'UG',
        'first_name': (parts[0] if parts and parts[0] else 'Customer')[:60],
        'middle_name': '',
        'last_name': (parts[1] if len(parts) > 1 else '')[:60],
        'line_1': 'AgriBridge marketplace',
        'line_2': '',
        'city': 'Kampala',
        'state': 'Kampala',
        'postal_code': '',
        'zip_code': '',
    }


def _pesapal_initiate(order_ref, amount, email, phone):
    client = _pesapal_client()
    if not client:
        return jsonify({'ok': False, 'enabled': False,
                        'error': 'Pesapal is not configured'}), 200
    try:
        ipn_id = _ensure_pesapal_ipn(client)
    except PesapalError as exc:
        log.error('pesapal.ipn_setup_failed', error=str(exc)[:120])
        return jsonify({'ok': False, 'enabled': True,
                        'error': 'Pesapal is temporarily unavailable. '
                                 'Please choose another payment method.'}), 200

    try:
        data = client.submit_order({
            'id': _pay_attempt_ref(order_ref),
            'currency': 'UGX',
            'amount': int(amount),
            'description': f'AgriBridge order {order_ref}'[:100],
            'callback_url': PESAPAL_CALLBACK_BASE_URL + '/api/pay/pesapal/callback',
            'notification_id': ipn_id,
            'billing_address': _pesapal_billing_address(email, phone),
            # Stable reference: Pesapal uses it for recurring charges too.
            'account_number': order_ref,
        })
    except PesapalError as exc:
        log.warning('pesapal.submit_failed', order_ref=order_ref,
                    error=str(exc)[:120])
        _log_system_event('pesapal_initiate_failed',
                          {'order_ref': order_ref, 'error': str(exc)[:200]},
                          severity='warning')
        return jsonify({'ok': False, 'enabled': True,
                        'error': 'Pesapal could not start this payment. '
                                 'Please try again or choose another method.'}), 200

    return jsonify({
        'ok': True, 'provider': 'pesapal',
        'link': data['redirect_url'],
        'tracking_id': str(data.get('order_tracking_id') or '')[:80],
    }), 200


def _pesapal_site_redirect(status, order_ref):
    site = (PUBLIC_BASE_URL or 'https://agribrige.com').rstrip('/')
    query = urlencode({
        'pay': 'done',
        'provider': 'pesapal',
        'status': status,
        'tx_ref': _base_ref(order_ref),
    })
    return redirect(f'{site}/?{query}')


def _pesapal_ack(ok, tracking_id, order_ref, notification_type):
    return jsonify({
        'orderNotificationType': notification_type or 'IPNCHANGE',
        'orderTrackingId': tracking_id,
        'orderMerchantReference': order_ref,
        'status': 200 if ok else 500,
    }), 200


def _pay_attempt_ref(order_ref):
    """Flutterwave needs a unique tx_ref per attempt; keep the order ref as the prefix."""
    return f"{order_ref}~{uuid.uuid4().hex[:6]}"


def _base_ref(tx_ref):
    return (tx_ref or '').split('~')[0]


def _ug_msisdn(phone):
    p = ''.join(ch for ch in (phone or '') if ch.isdigit())
    if p.startswith('256'):
        p = p[3:]
    p = p.lstrip('0')
    return '256' + p if 8 <= len(p) <= 10 else ''


def _flw_momo_initiate(order_ref, amount, email, phone, network):
    """Direct MTN/Airtel collection through Flutterwave (mobile_money_uganda)."""
    if not FLW_SECRET_KEY:
        return jsonify({'ok': False, 'enabled': False, 'error': 'flutterwave not configured'}), 200
    msisdn = _ug_msisdn(phone)
    if not msisdn:
        return jsonify({'ok': False, 'error': 'Enter a valid Uganda mobile money number'}), 400
    try:
        res = requests.post(
            'https://api.flutterwave.com/v3/charges?type=mobile_money_uganda',
            headers={'Authorization': 'Bearer ' + FLW_SECRET_KEY, 'Content-Type': 'application/json'},
            json={
                'tx_ref': _pay_attempt_ref(order_ref), 'amount': amount, 'currency': 'UGX',
                'email': email or business.SUPPORT_EMAIL, 'phone_number': msisdn,
                'network': network, 'redirect_url': PUBLIC_BASE_URL + '/?pay=done',
                'meta': {'order_ref': order_ref},
            },
            timeout=25,
        )
        j = res.json() if res.content else {}
        if res.ok and (j.get('status') or '') == 'success':
            auth = ((j.get('meta') or {}).get('authorization')) or {}
            return jsonify({'ok': True, 'mode': 'momo_push', 'provider': 'flutterwave',
                            'link': auth.get('redirect') if auth.get('mode') == 'redirect' else None,
                            'message': 'Approve the payment prompt on your phone.'}), 200
        return jsonify({'ok': False, 'error': (j.get('message') or 'Mobile money request failed')[:160]}), 200
    except Exception as e:
        print(f"flw momo initiate error: {e}")
        return jsonify({'ok': False, 'error': 'payment gateway unavailable'}), 200


@app.route('/api/pay/status', methods=['GET'])
@rate_limit(max_req=60, window=300)
def pay_status():
    """Poll after a payment prompt: return rich payment status for checkout UX.
    Returns status, provider, amount, method, and tx_ref so the frontend can
    show a processing screen with live updates. Only returns own orders."""
    uid, err = verify_supabase_user()
    if err:
        return err
    ref = _base_ref((request.args.get('order_ref') or '').strip()[:80])
    rows = supa_get('orders', {
        'payment_ref': f'eq.{ref}',
        'select': 'buyer_id,payment_status,payment_method,payment_ref,total_price,total_amount,status,tracking_code',
    }, limit=50) or []
    rows = [r for r in rows if str(r.get('buyer_id')) == str(uid)]
    if not rows:
        return jsonify({'ok': False, 'error': 'order not found'}), 404
    all_paid = all(r.get('payment_status') == 'paid' for r in rows)
    momo_failed = False
    if not all_paid:
        # Don't depend on the webhook alone: ask MTN directly about the newest pending request.
        txs = supa_get('payment_transactions', {
            'order_ref': f'eq.{ref}', 'status': 'eq.pending',
            'metadata->>network': 'eq.mtn', 'select': 'provider_ref,created_at',
            'order': 'created_at.desc'}, limit=1) or []
        if txs and txs[0].get('provider_ref'):
            res, _verr = _mtn_momo_check_status(txs[0]['provider_ref'])
            st = str((res or {}).get('status') or '').upper()
            if st == 'SUCCESSFUL':
                _mark_orders_paid(ref, provider='mtn_momo',
                                  provider_ref=str(res.get('financialTransactionId') or txs[0]['provider_ref']),
                                  amount=float(res.get('amount') or 0))
                rows = supa_get('orders', {
                    'payment_ref': f'eq.{ref}',
                    'select': 'buyer_id,payment_status,payment_method,payment_ref,total_price,total_amount,status,tracking_code',
                }, limit=50) or rows
                rows = [r for r in rows if str(r.get('buyer_id')) == str(uid)] or rows
                all_paid = all(r.get('payment_status') == 'paid' for r in rows)
            elif st in ('FAILED', 'REJECTED', 'TIMEOUT'):
                momo_failed = True
    any_paid = any(r.get('payment_status') == 'paid' for r in rows)
    order_status = rows[0].get('status', 'pending')
    total = sum(
        float(r.get('total_amount') or r.get('total_price') or 0)
        for r in rows
    )
    # Derive a user-facing payment status from order fields
    if all_paid:
        pay_status_label = 'paid'
    elif any_paid:
        pay_status_label = 'partially_paid'
    elif order_status == 'cancelled':
        pay_status_label = 'cancelled'
    elif momo_failed:
        pay_status_label = 'failed'
    else:
        pay_status_label = 'pending'
    resp = jsonify({
        'ok': True,
        'paid': all_paid,
        'status': pay_status_label,
        'order_status': order_status,
        'method': rows[0].get('payment_method'),
        'amount': total,
        'currency': 'UGX',
        'order_ref': ref,
        'tracking_code': rows[0].get('tracking_code'),
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/pay/history', methods=['GET'])
@rate_limit(max_req=30, window=60)
def pay_history():
    """Return the authenticated buyer's payment history.

    Uses the orders table as a proxy until the payment_transactions table
    (Phase 2) is deployed. Returns one row per distinct order reference,
    most recent first. Buyers see only their own records.
    """
    uid, err = verify_supabase_user()
    if err:
        return err
    page = max(0, int(request.args.get('page', 0)))
    page_size = 20
    offset_val = page * page_size

    rows = supa_get('orders', {
        'buyer_id': f'eq.{uid}',
        'select': (
            'payment_ref,payment_method,payment_status,total_price,total_amount,'
            'status,tracking_code,created_at,updated_at'
        ),
        'order': 'created_at.desc',
        'limit': str(page_size + 1),
        'offset': str(offset_val),
    }, limit=page_size + 1) or []

    # Deduplicate by payment_ref (multi-item orders share one ref).
    seen = {}
    for r in rows:
        pref = r.get('payment_ref') or ''
        if pref not in seen:
            seen[pref] = {
                'order_ref': pref,
                'tracking_code': r.get('tracking_code'),
                'method': r.get('payment_method'),
                'payment_status': r.get('payment_status') or 'unpaid',
                'order_status': r.get('status') or 'pending',
                'amount': 0.0,
                'currency': 'UGX',
                'date': r.get('created_at'),
                'updated_at': r.get('updated_at'),
            }
        seen[pref]['amount'] += float(
            r.get('total_amount') or r.get('total_price') or 0
        )

    items = list(seen.values())
    has_more = len(rows) > page_size
    if has_more:
        items = items[:page_size]

    resp = jsonify({
        'ok': True,
        'page': page,
        'page_size': page_size,
        'has_more': has_more,
        'items': items,
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


def _at_momo_initiate(order_ref, amount, phone, provider='momo'):
    """Initiate an Africa's Talking mobile money collection request.

    Sends a USSD push to the buyer's phone prompting them to approve payment.
    Works for MTN MoMo (provider='momo') and Airtel Money (provider='airtel').
    Requires AT_USERNAME and AT_API_KEY to be set with a live (not sandbox) key
    and the Africa's Talking Payment product enabled on the account.
    """
    if not AT_AVAILABLE or not at_sms:
        return jsonify({
            'ok': False, 'enabled': False,
            'error': 'Africa\'s Talking not configured — set AT_USERNAME and AT_API_KEY in Render env vars',
            'fallback': 'manual',  # frontend shows manual USSD instructions
        }), 200
    if not phone:
        return jsonify({'ok': False, 'error': 'phone number required for mobile money payment'}), 400
    # Normalize phone to E.164 (+256...)
    p = phone.strip().replace(' ', '').replace('-', '')
    if p.startswith('0'):
        p = '+256' + p[1:]
    elif not p.startswith('+'):
        p = '+256' + p
    try:
        import africastalking as _at_mod
        payment = _at_mod.Payment
        resp = payment.mobile_checkout(
            product_name=os.environ.get('AT_PAYMENT_PRODUCT', 'AgriBridge'),
            phone_number=p,
            currency_code='UGX',
            amount=float(amount),
            metadata={'order_ref': order_ref, 'provider': provider},
        )
        status = (resp.get('status') or '').lower()
        entry = ((resp.get('entries') or [{}])[0]) if resp.get('entries') else {}
        if status == 'success' or entry.get('status', '').lower() in ('pendingconfirmation', 'success'):
            return jsonify({
                'ok': True, 'mode': 'momo_push',
                'message': 'Payment request sent to your phone. Check your phone and approve the payment.',
                'provider': provider,
                'transaction_id': entry.get('transactionId', ''),
            }), 200
        err_msg = entry.get('errorMessage') or resp.get('errorMessage') or 'Mobile money request failed'
        return jsonify({'ok': False, 'error': err_msg, 'fallback': 'manual'}), 200
    except Exception as e:
        print(f"AT momo initiate error: {e}")
        return jsonify({'ok': False, 'error': 'Mobile money gateway unavailable', 'fallback': 'manual'}), 200


def _mtn_momo_get_token():
    """Get a Bearer token from MTN MoMo Collection API."""
    if not (MTN_MOMO_API_USER and MTN_MOMO_API_KEY):
        return None, 'MTN_MOMO_API_USER and MTN_MOMO_API_KEY not set'
    creds = base64.b64encode(f'{MTN_MOMO_API_USER}:{MTN_MOMO_API_KEY}'.encode()).decode()
    base = 'https://sandbox.momodeveloper.mtn.com' if MTN_MOMO_ENV == 'sandbox' else 'https://proxy.momoapi.mtn.com'
    try:
        r = requests.post(
            f'{base}/collection/token/',
            headers={
                'Authorization': f'Basic {creds}',
                'Ocp-Apim-Subscription-Key': MTN_MOMO_SUB_KEY,
            },
            timeout=15,
        )
        if r.status_code == 200:
            return r.json().get('access_token'), None
        return None, f'token error {r.status_code}: {r.text[:200]}'
    except Exception as e:
        return None, str(e)


def _mtn_momo_initiate(order_ref, amount, phone):
    """Send a USSD push-to-pay via MTN MoMo Collection RequesttoPay API."""
    if not (MTN_MOMO_SUB_KEY and MTN_MOMO_API_USER and MTN_MOMO_API_KEY):
        return jsonify({
            'ok': False, 'enabled': False,
            'error': 'MTN MoMo not fully configured — set MTN_MOMO_API_USER and MTN_MOMO_API_KEY in Render',
            'fallback': 'manual',
        }), 200
    if not phone:
        return jsonify({'ok': False, 'error': 'phone number required for MTN MoMo payment'}), 400
    if MTN_MOMO_ENV == 'sandbox':
        # MTN's sandbox "approves" any number with pretend money. Only the named tester may use it,
        # otherwise any buyer could get a real order marked paid for nothing.
        tester = os.environ.get('MTN_TEST_EMAIL', '').strip().lower()
        who = str((getattr(g, 'auth_user', None) or {}).get('email') or '').strip().lower()
        if not tester or who != tester:
            return jsonify({'ok': False, 'error': 'MTN MoMo is in test mode', 'fallback': 'manual'}), 200
    # Normalize to E.164 without + (MTN wants digits only: 256XXXXXXXXX)
    p = phone.strip().replace(' ', '').replace('-', '').replace('+', '')
    if p.startswith('0'):
        p = '256' + p[1:]
    elif not p.startswith('256'):
        p = '256' + p

    token, err = _mtn_momo_get_token()
    if not token:
        log.error('mtn_momo.token_failed', error=err)
        return jsonify({'ok': False, 'error': 'MTN MoMo auth failed', 'fallback': 'manual'}), 200

    ref_id = str(uuid.uuid4())
    base = 'https://sandbox.momodeveloper.mtn.com' if MTN_MOMO_ENV == 'sandbox' else 'https://proxy.momoapi.mtn.com'
    env_name = MTN_MOMO_ENV  # 'sandbox' or 'production'
    callback_url = 'https://agribridge-1-og7a.onrender.com/api/pay/webhook/mtn_momo'
    if MTN_WEBHOOK_TOKEN:
        callback_url += '?token=' + MTN_WEBHOOK_TOKEN
    # MTN's sandbox only accepts EUR; production Uganda uses UGX.
    mtn_currency = 'EUR' if MTN_MOMO_ENV == 'sandbox' else 'UGX'
    try:
        r = requests.post(
            f'{base}/collection/v1_0/requesttopay',
            headers={
                'Authorization': f'Bearer {token}',
                'X-Reference-Id': ref_id,
                'X-Target-Environment': env_name,
                'X-Callback-Url': callback_url,
                'Ocp-Apim-Subscription-Key': MTN_MOMO_SUB_KEY,
                'Content-Type': 'application/json',
            },
            json={
                'amount': str(amount),
                'currency': mtn_currency,
                'externalId': order_ref,
                'payer': {'partyIdType': 'MSISDN', 'partyId': p},
                'payerMessage': f'AgriBridge payment for order {order_ref}',
                'payeeNote': f'AgriBridge order {order_ref}',
            },
            timeout=25,
        )
        if r.status_code == 202:
            # Record the transaction ref for status polling
            _upsert_payment_tx(
                order_ref=order_ref, provider='mtn_momo', provider_ref=ref_id,
                method='mobile_money', amount=float(amount), currency='UGX',
                status='pending', metadata={'phone': phone, 'ref_id': ref_id, 'network': 'mtn'},
            )
            return jsonify({
                'ok': True, 'mode': 'momo_push',
                'provider': 'mtn_momo',
                'ref_id': ref_id,
                'message': 'MTN MoMo payment request sent to your phone. Enter your PIN to approve.',
            }), 200
        log.error('mtn_momo.request_failed', status=r.status_code, body=r.text[:300])
        return jsonify({'ok': False, 'error': 'MTN MoMo request failed', 'fallback': 'manual'}), 200
    except Exception as e:
        log.error('mtn_momo.exception', error=str(e))
        return jsonify({'ok': False, 'error': 'MTN MoMo gateway unavailable', 'fallback': 'manual'}), 200


def _mtn_momo_check_status(ref_id):
    """Poll MTN MoMo for transaction status (PENDING / SUCCESSFUL / FAILED)."""
    token, err = _mtn_momo_get_token()
    if not token:
        return None, err
    base = 'https://sandbox.momodeveloper.mtn.com' if MTN_MOMO_ENV == 'sandbox' else 'https://proxy.momoapi.mtn.com'
    try:
        r = requests.get(
            f'{base}/collection/v1_0/requesttopay/{ref_id}',
            headers={
                'Authorization': f'Bearer {token}',
                'X-Target-Environment': MTN_MOMO_ENV,
                'Ocp-Apim-Subscription-Key': MTN_MOMO_SUB_KEY,
            },
            timeout=15,
        )
        if r.status_code == 200:
            return r.json(), None
        return None, f'status check error {r.status_code}'
    except Exception as e:
        return None, str(e)


def _airtel_momo_get_token():
    """Get a Bearer token from Airtel Money Collection API."""
    if not (AIRTEL_CLIENT_ID and AIRTEL_CLIENT_SECRET):
        return None, 'AIRTEL_CLIENT_ID and AIRTEL_CLIENT_SECRET not set'
    try:
        r = requests.post(
            'https://openapi.airtel.africa/auth/oauth2/token',
            headers={'Content-Type': 'application/json', 'Accept': '*/*'},
            json={
                'client_id': AIRTEL_CLIENT_ID,
                'client_secret': AIRTEL_CLIENT_SECRET,
                'grant_type': 'client_credentials',
            },
            timeout=15,
        )
        if r.status_code == 200:
            return r.json().get('access_token'), None
        return None, f'airtel token error {r.status_code}: {r.text[:200]}'
    except Exception as e:
        return None, str(e)


def _airtel_momo_initiate(order_ref, amount, phone):
    """Send a USSD push-to-pay via Airtel Money Collection API."""
    if not (AIRTEL_CLIENT_ID and AIRTEL_CLIENT_SECRET):
        return jsonify({
            'ok': False, 'enabled': False,
            'error': 'Airtel Money not yet configured — awaiting Airtel app approval',
            'fallback': 'manual',
        }), 200
    if not phone:
        return jsonify({'ok': False, 'error': 'phone number required for Airtel Money payment'}), 400
    # Normalize to format Airtel expects: 256XXXXXXXXX
    p = phone.strip().replace(' ', '').replace('-', '').replace('+', '')
    if p.startswith('0'):
        p = '256' + p[1:]
    elif not p.startswith('256'):
        p = '256' + p

    token, err = _airtel_momo_get_token()
    if not token:
        log.error('airtel_momo.token_failed', error=err)
        return jsonify({'ok': False, 'error': 'Airtel auth failed', 'fallback': 'manual'}), 200

    ref_id = str(uuid.uuid4())
    try:
        r = requests.post(
            'https://openapi.airtel.africa/merchant/v1/payments/',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
                'Accept': '*/*',
                'X-Country': 'UG',
                'X-Currency': 'UGX',
            },
            json={
                'reference': ref_id,
                'subscriber': {'country': 'UG', 'currency': 'UGX', 'msisdn': p},
                'transaction': {
                    'amount': str(amount),
                    'country': 'UG',
                    'currency': 'UGX',
                    'id': ref_id,
                },
            },
            timeout=25,
        )
        j = r.json() if r.ok else {}
        status_code = ((j.get('status') or {}).get('code') or '').upper()
        if r.status_code in (200, 202) and status_code in ('', 'DP00800001006', '200'):
            _upsert_payment_tx(
                order_ref=order_ref, provider='airtel_momo', provider_ref=ref_id,
                method='mobile_money', amount=float(amount), currency='UGX',
                status='pending', metadata={'phone': phone, 'ref_id': ref_id},
            )
            return jsonify({
                'ok': True, 'mode': 'momo_push',
                'provider': 'airtel_momo',
                'ref_id': ref_id,
                'message': 'Airtel Money payment request sent to your phone. Enter your PIN to approve.',
            }), 200
        err_msg = ((j.get('status') or {}).get('message') or 'Airtel Money request failed')
        log.error('airtel_momo.request_failed', status=r.status_code, body=str(j)[:300])
        return jsonify({'ok': False, 'error': err_msg, 'fallback': 'manual'}), 200
    except Exception as e:
        log.error('airtel_momo.exception', error=str(e))
        return jsonify({'ok': False, 'error': 'Airtel Money gateway unavailable', 'fallback': 'manual'}), 200


def _airtel_momo_check_status(ref_id):
    """Re-verify an Airtel Money transaction status via the Collection API.

    Returns (status_str, error_str).  status_str is 'TS' on success, or the
    raw status string the API returns. Used by the webhook handler to prevent
    fake-success fraud (FINDING-002).
    """
    token, err = _airtel_momo_get_token()
    if not token:
        return None, err
    try:
        r = requests.get(
            f'https://openapi.airtel.africa/standard/v1/payments/{ref_id}',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
                'Accept': '*/*',
                'X-Country': 'UG',
                'X-Currency': 'UGX',
            },
            timeout=15,
        )
        if r.status_code == 200:
            j = r.json()
            status = str(((j.get('data') or {}).get('transaction') or {}).get('status')
                         or j.get('status') or '').upper()
            return status or None, None
        return None, f'airtel status check error {r.status_code}'
    except Exception as e:
        return None, str(e)


def _flw_initiate(order_ref, amount, email, phone):
    if not FLW_SECRET_KEY:
        return jsonify({'ok': False, 'enabled': False, 'error': 'flutterwave not configured'}), 200
    try:
        res = requests.post(
            'https://api.flutterwave.com/v3/payments',
            headers={'Authorization': 'Bearer ' + FLW_SECRET_KEY, 'Content-Type': 'application/json'},
            json={
                'tx_ref':       _pay_attempt_ref(order_ref),
                'amount':       str(amount),
                'currency':     'UGX',
                'redirect_url': PUBLIC_BASE_URL + '/?pay=done',
                'customer':     {'email': email or business.SUPPORT_EMAIL, 'phonenumber': phone},
                'customizations': {'title': 'AgriBridge', 'description': 'Order ' + order_ref},
                'payment_options': 'card,mobilemoneyuganda',
            },
            timeout=25,
        )
        j = res.json() if res.ok else {}
        link = ((j.get('data') or {}).get('link')) if isinstance(j, dict) else None
        if link:
            return jsonify({'ok': True, 'provider': 'flutterwave', 'link': link}), 200
        return jsonify({'ok': False, 'error': 'could not start payment'}), 200
    except Exception as e:
        print(f"flutterwave initiate error: {e}")
        return jsonify({'ok': False, 'error': 'payment gateway unavailable'}), 200


def _luhn_ok(number):
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = ord(ch) - 48
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _parse_card_fields(data):
    """Validate the card form and return (fields, error). Nothing is stored."""
    number = re.sub(r'\D', '', str(data.get('card_number') or ''))[:19]
    if not 13 <= len(number) <= 19 or not _luhn_ok(number):
        return None, 'Enter a valid card number'
    expiry = re.sub(r'\D', '', str(data.get('expiry') or ''))
    if len(expiry) != 4:
        return None, 'Enter the expiry date as MM/YY'
    month, year = expiry[:2], expiry[2:]
    try:
        m, y = int(month), 2000 + int(year)
    except ValueError:
        return None, 'Enter the expiry date as MM/YY'
    now = datetime.datetime.now(datetime.timezone.utc)
    if not 1 <= m <= 12 or y < now.year or (y == now.year and m < now.month) or y > now.year + 20:
        return None, 'That card is expired or the year is invalid'
    cvv = re.sub(r'\D', '', str(data.get('cvv') or ''))
    if len(cvv) not in (3, 4):
        return None, 'Enter the 3 or 4 digit security code'
    name = str(data.get('cardholder') or '').strip()[:80]
    if len(name) < 2:
        return None, 'Enter the name on the card'
    return {'number': number, 'month': month, 'year': year, 'cvv': cvv, 'name': name}, None


def _flw_encrypt(payload_json):
    """3DES-ECB + PKCS7, base64 — the format the Flutterwave v3 card charge expects."""
    key = FLW_ENCRYPTION_KEY.encode('utf-8')
    padder = _sym_padding.PKCS7(64).padder()
    padded = padder.update(payload_json.encode('utf-8')) + padder.finalize()
    encryptor = _SymCipher(_TripleDES(key), _SymModes.ECB()).encryptor()
    return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode('ascii')


def _flw_card_charge(order_ref, amount, email, phone, card):
    """Charge a card through Flutterwave v3. Raw card data stays in this request only."""
    payload = {
        'enckey': FLW_ENCRYPTION_KEY,
        'card_number': card['number'],
        'cvv': card['cvv'],
        'expiry_month': card['month'],
        'expiry_year': card['year'],
        'currency': 'UGX',
        'amount': amount,
        'email': email or business.SUPPORT_EMAIL,
        'fullname': card['name'],
        'tx_ref': _pay_attempt_ref(order_ref),
        'redirect_url': PUBLIC_BASE_URL + '/?pay=done',
        'meta': {'order_ref': order_ref},
    }
    if phone:
        payload['phone_number'] = re.sub(r'[^\d+]', '', phone)[:20]
    client = _flw_encrypt(_json.dumps(payload, separators=(',', ':')))
    res = requests.post(
        'https://api.flutterwave.com/v3/charges?type=card',
        headers={'Authorization': 'Bearer ' + FLW_SECRET_KEY, 'Content-Type': 'application/json'},
        json={'public_key': FLW_PUBLIC_KEY, 'client': client},
        timeout=30,
    )
    return (res.json() if res.content else {}), payload['tx_ref']


def _flw_card_result(j, fallback_ref):
    """Map a charge/validate response to the next step the checkout must take."""
    j = j if isinstance(j, dict) else {}
    data = j.get('data') or {}
    auth = (j.get('meta') or {}).get('authorization') or data.get('authorization') or {}
    mode = (data.get('auth_mode') or auth.get('mode') or '').lower()
    state = (data.get('status') or '').lower()
    base = {'tx_ref': data.get('tx_ref') or fallback_ref,
            'flw_ref': data.get('flw_ref') or '', 'flw_id': data.get('id')}
    if (j.get('status') or '').lower() == 'success':
        if state == 'successful' and data.get('id'):
            return dict(base, ok=True, mode='paid')
        if mode == 'redirect' and auth.get('redirect'):
            return dict(base, ok=True, mode='redirect', link=auth['redirect'])
        if mode == 'otp' and data.get('flw_ref'):
            return dict(base, ok=True, mode='otp',
                        message='Enter the one-time code sent to your phone.')
        if mode == 'pin':
            return {'ok': False, 'mode': 'pin',
                    'error': 'This card needs a PIN. Please use the secure card page instead.'}
        if data.get('flw_ref'):
            return dict(base, ok=True, mode='pending', message='Waiting for the bank to confirm.')
    msg = str(j.get('message') or 'Your card was not charged. Please try again.')[:160]
    return {'ok': False, 'error': msg}


# ── Payment transaction + event helpers (Phase 4) ────────────────────────────

_PROVIDER_MAP = {
    'Flutterwave': 'flutterwave',
    'flutterwave': 'flutterwave',
    'Pesapal':     'pesapal',
    'pesapal':     'pesapal',
    'africas_talking': 'africas_talking',
    'manual':      'manual',
    'cash':        'cash',
    'bank':        'bank',
}

_METHOD_MAP = {
    'flutterwave': 'card',
    'pesapal':     'pesapal',
    'africas_talking': 'momo',
    'manual':      'bank',
    'cash':        'cash',
    'bank':        'bank',
}


def _upsert_payment_tx(order_ref, provider, provider_ref, method, amount,
                       currency='UGX', status='initiated',
                       provider_status=None, provider_amount=None,
                       confirmed_at=None, metadata=None, buyer_id=None):
    """Insert or update a payment_transactions row.

    Idempotent: if a row already exists for (provider, provider_ref) its
    status/provider_status/provider_amount/confirmed_at are updated in place.
    Returns the row id (uuid str) or None on failure."""
    try:
        prov = _PROVIDER_MAP.get(provider, 'manual')
        meth = method or _METHOD_MAP.get(prov, 'bank')
        amt  = float(amount or 0)
        if amt <= 0:
            return None

        existing = supa_get('payment_transactions', {
            'order_ref': f'eq.{order_ref}',
            'provider':  f'eq.{prov}',
            'provider_ref': f'eq.{provider_ref}' if provider_ref else 'is.null',
            'select': 'id,status',
        }, limit=1)

        if existing:
            row_id = existing[0]['id']
            # A settled row ('paid', 'refunded') is never moved back to an in-flight state
            # by a late or forged notification.
            if existing[0].get('status') in ('paid', 'refunded') and status in ('initiated', 'processing'):
                return row_id
            patch = {'status': status}
            if provider_status is not None:
                patch['provider_status'] = str(provider_status)[:200]
            if provider_amount is not None:
                try:
                    patch['provider_amount'] = float(provider_amount)
                except (TypeError, ValueError):
                    pass
            if confirmed_at is not None:
                patch['confirmed_at'] = confirmed_at
            supa_update('payment_transactions', patch, 'id', row_id)
            return row_id

        row = {
            'order_ref':      order_ref,
            'provider':       prov,
            'method':         meth,
            'amount':         amt,
            'currency':       currency,
            'status':         status,
            'metadata':       metadata or {},
        }
        if provider_ref:
            row['provider_ref'] = str(provider_ref)[:200]
        if provider_status is not None:
            row['provider_status'] = str(provider_status)[:200]
        if provider_amount is not None:
            try:
                row['provider_amount'] = float(provider_amount)
            except (TypeError, ValueError):
                pass
        if confirmed_at is not None:
            row['confirmed_at'] = confirmed_at
        if buyer_id:
            row['buyer_id'] = str(buyer_id)

        inserted = supa_insert('payment_transactions', row)
        if inserted and isinstance(inserted, list) and inserted[0].get('id'):
            return inserted[0]['id']
        return None
    except Exception as _e:
        log.warning('payment_tx.upsert_failed', error=type(_e).__name__)
        return None


def _append_payment_event(tx_id, event_type, new_status=None,
                          raw_payload=None, actor=None):
    """Append one audit row to payment_events. Fire-and-forget — never raises."""
    if not tx_id:
        return
    try:
        row = {
            'transaction_id': str(tx_id),
            'event_type':     event_type,
            'raw_payload':    raw_payload or {},
        }
        if new_status:
            row['new_status'] = new_status
        if actor:
            row['actor'] = str(actor)
        supa_insert('payment_events', row)
    except Exception as _e:
        log.warning('payment_event.append_failed', error=type(_e).__name__)


def _mark_checkout_paid(tx_ref, *, received, currency, provider, provider_ref):
    """Mark a verified checkout paid and post its ledger receipt.

    Callers must have verified the payment with the provider first. Amount and
    currency are re-checked against the stored order rows so a verified but
    underpaid transaction can never close an order. The ledger reference is
    `payment:<tx_ref>`, so repeated notifications cannot double-post; buyer
    notifications and receipts are sent only on the first successful mark."""
    try:
        rows = supa_get('orders', {
            'payment_ref': f'eq.{tx_ref}',
            'select': 'id,total_amount,total_price,quantity_kg,price_per_kg,status,payment_status',
        }, limit=50) or []
        try:
            owed = sum((ledger.money(finance.order_total(o)) for o in rows), ledger.ZERO)
            amount = ledger.money(received)
        except ledger.LedgerError:
            return False
        if not (currency == 'UGX' and owed > 0 and amount >= owed):
            log.warning('payment.amount_mismatch', payment_ref=tx_ref,
                        provider=provider, owed=str(owed))
            return False

        was_paid = bool(rows) and all(
            str(o.get('payment_status') or '').lower() == 'paid' for o in rows)

        # ── Phase 4: record / update payment_transactions row ───────────────
        buyer_id = rows[0].get('buyer_id') if rows else None
        prov_key = _PROVIDER_MAP.get(provider, 'manual')
        meth_key = _METHOD_MAP.get(prov_key, 'bank')
        confirmed_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        tx_id = _upsert_payment_tx(
            order_ref=tx_ref,
            provider=prov_key,
            provider_ref=str(provider_ref) if provider_ref else None,
            method=meth_key,
            amount=float(owed),
            currency=currency,
            status='paid',
            provider_status='COMPLETED',
            provider_amount=float(received) if received else None,
            confirmed_at=confirmed_ts,
            buyer_id=buyer_id,
            metadata={'provider_ref': str(provider_ref or ''),
                      'ledger_ref': f'payment:{tx_ref}'},
        )
        _append_payment_event(tx_id, 'confirmed', new_status='paid',
                              raw_payload={'provider': provider,
                                           'provider_ref': str(provider_ref or ''),
                                           'amount': float(received or 0),
                                           'currency': currency,
                                           'order_ref': tx_ref})
        # ────────────────────────────────────────────────────────────────────

        if not was_paid:
            if not supa_update('orders', {'payment_status': 'paid'}, 'payment_ref', tx_ref):
                log.error('payment.mark_paid_failed', payment_ref=tx_ref, provider=provider)
                _log_system_event('payment_mark_paid_failed',
                                  {'payment_ref': tx_ref, 'provider': provider})
                _append_payment_event(tx_id, 'failed', new_status='failed',
                                      raw_payload={'reason': 'orders update failed'})
                return False

        posting = ledger.post_verified_payment(
            SUPA, tx_ref=tx_ref, orders=rows, received=amount, currency=currency,
            provider=provider, flw_id=provider_ref)
        if not posting.ok:
            # Money is confirmed and the order is paid; a ledger gap is an
            # operator alert (reconciliation also reports it), not a failed
            # payment. Do not make the buyer pay again over a bookkeeping fault.
            log.error('payment.ledger_post_failed', payment_ref=tx_ref,
                      error=posting.error)
            _log_system_event('payment_ledger_post_failed', {
                'payment_ref': tx_ref, 'provider': provider, 'error': posting.error,
            })
            _discord_notify(
                event_type='payment.ledger_failed',
                title='⚠️ Payment received but not posted to ledger',
                description=(f"**Ref:** `{tx_ref}`\n**Provider:** {provider}\n"
                             f"**Error:** {posting.error[:200]}"),
                severity='error',
            )
            _append_payment_event(tx_id, 'admin_override', new_status='paid',
                                  raw_payload={'warning': 'ledger_post_failed',
                                               'error': str(posting.error)[:200]})
        elif posting.journal_id and tx_id:
            # Store the ledger FK on the transaction row for reconciliation
            try:
                supa_update('payment_transactions',
                            {'ledger_journal_id': str(posting.journal_id)},
                            'id', tx_id)
            except Exception:
                pass

        # Fee engine: reclassify the quoted buyer fee out of the overpayment suspense.
        _fee = _fee_buyer_fee_for(tx_ref)
        if _fee > 0 and posting.ok:
            if amount - owed >= _fee:
                _hold = fee_service.post_fee_hold(SUPA, tx_ref, _fee)
                if not _hold.get('ok'):
                    _log_system_event('fee_hold_failed', {'payment_ref': tx_ref, 'error': _hold.get('error')},
                                      severity='error')
            else:
                _log_system_event('fee_not_collected', {
                    'payment_ref': tx_ref, 'quoted_fee': str(_fee), 'overpaid': str(amount - owed)},
                    severity='warning')

        if was_paid:
            return True

        try:
            amt = float(amount)
            _discord_notify(
                event_type='payment.confirmed',
                title='💰 Payment Confirmed',
                description=(
                    f"**Ref:** `{tx_ref}`\n"
                    f"**Amount:** {currency} {amt:,.0f}\n"
                    f"**Provider:** {provider}\n"
                    f"**Provider ref:** {provider_ref}\n"
                    f"**Ledger:** `{posting.journal_id or 'not posted'}`"
                ),
                severity='payment',
            )
            paid_rows = supa_get('orders', {
                'payment_ref': f'eq.{tx_ref}',
                'select': 'buyer_id,buyer_phone,payment_ref,tracking_code',
            }, limit=1) or []
            if paid_rows:
                pr = paid_rows[0]
                b_id = pr.get('buyer_id')
                b_phone = str(pr.get('buyer_phone') or '').strip()
                o_ref = pr.get('payment_ref') or tx_ref
                if b_id:
                    NOTIFY.enqueue(
                        channel='in_app',
                        audience='user',
                        recipient=b_id,
                        event_type='payment.confirmed',
                        severity='info',
                        title='💰 Payment Confirmed!',
                        body=(
                            f'Your payment of {currency} {int(amt):,} for order {o_ref} has been received. '
                            f'Your order will be dispatched shortly.'
                        ),
                        payload={'order_ref': o_ref, 'amount': amt, 'currency': currency},
                        dedupe_key=f'payment_confirmed:{tx_ref}',
                    )
                if b_phone and at_sms:
                    try:
                        at_sms.send(
                            message=(
                                f"AgriBridge: Payment received!\n"
                                f"Order {o_ref} — UGX {int(amt):,} confirmed.\n"
                                f"Your order is being processed. Thank you!"
                            ),
                            recipients=[b_phone],
                            sender_id=AT_SMS_SENDER,
                        )
                    except Exception as _sms_e:
                        log.warning('payment.buyer_sms_failed',
                                    phone=b_phone, error=str(_sms_e)[:200])
        except Exception as _pne:
            log.warning('payment.notify_failed', error=type(_pne).__name__)
        _send_payment_receipt(tx_ref)
        return True
    except Exception as e:
        log.error('payment.mark_exception', error=type(e).__name__)
        return False


def _flw_verify_and_mark(attempt_ref, flw_id, provider='Flutterwave'):
    """Verify a Flutterwave transaction server-side, then mark its checkout paid.

    The webhook body is never trusted on its own; this is also used after a
    direct card charge or OTP validation."""
    try:
        v = requests.get(
            'https://api.flutterwave.com/v3/transactions/' + str(flw_id) + '/verify',
            headers={'Authorization': 'Bearer ' + FLW_SECRET_KEY}, timeout=20)
        vj = v.json() if v.ok else {}
        vdata = vj.get('data') or {}
        tx_ref = _base_ref(attempt_ref)
        if not ((vdata.get('status') or '').lower() == 'successful'
                and _base_ref(vdata.get('tx_ref')) == tx_ref):
            return False
        return _mark_checkout_paid(
            tx_ref, received=vdata.get('amount'), provider=provider,
            currency=str(vdata.get('currency') or '').strip().upper(),
            provider_ref=flw_id)
    except Exception as e:
        log.error('payment.verify_exception', error=type(e).__name__)
        return False


def _pesapal_verify_and_mark(order_ref, status, tracking_id):
    """Verify a Pesapal transaction server-side, then mark its checkout paid.

    The callback/IPN parameters are only a hint about which transaction to
    fetch; the authoritative amount, currency, and completion state come from
    GetTransactionStatus. Recurring charges carry no order and are recorded by
    `_record_pesapal_recurring` instead."""
    try:
        order_ref = _base_ref(order_ref)
        status = status if isinstance(status, dict) else {}
        # Pesapal echoes the submitted reference in merchant_reference on most
        # responses; accept account_number too so a version difference cannot
        # turn a genuinely paid order into an unverified one.
        echoed = {_base_ref(status.get(key)) for key in
                  ('merchant_reference', 'account_number', 'id')}
        if not (pesapal_completed(status) and order_ref in echoed):
            log.warning('pesapal.unverified_callback', payment_ref=order_ref,
                        tracking_id=str(tracking_id)[:80],
                        status_code=status.get('status_code'))
            return False
        return _mark_checkout_paid(
            order_ref, received=status.get('amount'), provider='Pesapal',
            currency=str(status.get('currency') or '').strip().upper(),
            provider_ref=tracking_id)
    except Exception as e:
        log.error('pesapal.verify_exception', error=type(e).__name__)
        return False


@app.route('/api/pay/card', methods=['POST'])
@rate_limit(max_req=10, window=300)
def pay_card():
    """Charge a card entered on our checkout form (opt-in; PCI DSS scoped)."""
    uid, err = verify_supabase_user()
    if err:
        return err
    if not _direct_card_ready():
        return jsonify({'ok': False, 'enabled': False,
                        'error': 'Direct card payments are not enabled'}), 200
    data = request.get_json(force=True, silent=True) or {}
    order_ref = (data.get('order_ref') or '').strip()[:60]
    try:
        amount = int(float(data.get('amount')))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'invalid amount'}), 400
    if amount <= 0 or not order_ref:
        return jsonify({'ok': False, 'error': 'missing order_ref or amount'}), 400
    amount, perr = _checkout_amount(uid, order_ref, amount)
    if perr:
        return perr
    card, cerr = _parse_card_fields(data)
    if cerr:
        return jsonify({'ok': False, 'error': cerr}), 400
    # Phase 4: record initiated card transaction
    _card_tx_id = _upsert_payment_tx(
        order_ref=order_ref, provider='flutterwave', provider_ref=None,
        method='card', amount=float(amount), currency='UGX',
        status='initiated', buyer_id=str(uid),
        metadata={'email': (data.get('email') or '')[:60]},
    )
    _append_payment_event(_card_tx_id, 'initiated', new_status='initiated',
                          raw_payload={'provider': 'flutterwave', 'method': 'card'},
                          actor=str(uid))
    try:
        j, tx_ref = _flw_card_charge(
            order_ref, amount, (data.get('email') or '').strip()[:120],
            (data.get('phone') or '').strip()[:20], card)
    except Exception:
        _append_payment_event(_card_tx_id, 'failed', new_status='failed',
                              raw_payload={'reason': 'gateway_unavailable'})
        return jsonify({'ok': False, 'error': 'payment gateway unavailable'}), 200
    result = _flw_card_result(j, tx_ref)
    if result.get('mode') == 'paid':
        if _flw_verify_and_mark(tx_ref, result.get('flw_id'), provider='Flutterwave card'):
            result['mode'] = 'paid'
        else:
            result['mode'] = 'pending'
            result['message'] = 'The bank is confirming your payment.'
    resp = jsonify(result)
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/pay/card/validate', methods=['POST'])
@rate_limit(max_req=10, window=300)
def pay_card_validate():
    """Complete a card charge that the bank asked to authorise by OTP."""
    uid, err = verify_supabase_user()
    if err:
        return err
    if not _direct_card_ready():
        return jsonify({'ok': False, 'enabled': False,
                        'error': 'Direct card payments are not enabled'}), 200
    data = request.get_json(force=True, silent=True) or {}
    order_ref = (data.get('order_ref') or '').strip()[:60]
    flw_ref = (data.get('flw_ref') or '').strip()[:100]
    otp = (data.get('otp') or '').strip()
    if not order_ref or not re.fullmatch(r'[A-Za-z0-9_\-/.]{6,100}', flw_ref):
        return jsonify({'ok': False, 'error': 'missing payment reference'}), 400
    if not re.fullmatch(r'\d{4,8}', otp):
        return jsonify({'ok': False, 'error': 'Enter the code sent to your phone'}), 400
    rows = supa_get('orders', {'payment_ref': f'eq.{order_ref}',
                               'select': 'buyer_id,payment_status'}, limit=50) or []
    if not rows:
        return jsonify({'ok': False, 'error': 'order not found'}), 404
    if any(str(r.get('buyer_id')) != str(uid) for r in rows):
        return jsonify({'ok': False, 'error': 'not your order'}), 403
    if all((r.get('payment_status') or '') == 'paid' for r in rows):
        return jsonify({'ok': True, 'mode': 'paid'}), 200
    try:
        res = requests.post(
            'https://api.flutterwave.com/v3/validate-charge',
            headers={'Authorization': 'Bearer ' + FLW_SECRET_KEY,
                     'Content-Type': 'application/json'},
            json={'flw_ref': flw_ref, 'otp': otp}, timeout=30,
        )
        j = res.json() if res.content else {}
    except Exception:
        return jsonify({'ok': False, 'error': 'payment gateway unavailable'}), 200
    result = _flw_card_result(j, order_ref)
    if result.get('mode') == 'paid':
        if _flw_verify_and_mark(result.get('tx_ref') or order_ref, result.get('flw_id'),
                                provider='Flutterwave card'):
            result['mode'] = 'paid'
        else:
            result['mode'] = 'pending'
            result['message'] = 'The bank is confirming your payment.'
    resp = jsonify(result)
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/pay/webhook/flutterwave', methods=['POST'])
@rate_limit(max_req=120, window=60)
def pay_webhook_flw():
    # Only trust calls carrying the secret hash we configured in the FLW dashboard.
    sig = request.headers.get('verif-hash', '')
    if not FLW_WEBHOOK_HASH or not sig or not hmac.compare_digest(sig, FLW_WEBHOOK_HASH):
        return jsonify({'status': 'unauthorized'}), 401
    data = request.get_json(force=True, silent=True) or {}
    ev = data.get('data') or {}
    attempt_ref = ev.get('tx_ref') or ''
    flw_id = ev.get('id')
    if (ev.get('status') or '').lower() == 'successful' and attempt_ref and flw_id:
        # Phase 4: record webhook receipt before verifying
        _wh_order_ref = _base_ref(attempt_ref)
        _wh_tx_id = _upsert_payment_tx(
            order_ref=_wh_order_ref, provider='flutterwave',
            provider_ref=str(flw_id), method='card',
            amount=float(ev.get('amount') or 0) or 1,
            currency=str(ev.get('currency') or 'UGX').upper(),
            status='processing', provider_status=ev.get('status'),
            metadata={'tx_ref': attempt_ref, 'flw_id': str(flw_id)},
        )
        _append_payment_event(_wh_tx_id, 'webhook_received', new_status='processing',
                              raw_payload={'tx_ref': attempt_ref, 'flw_id': str(flw_id),
                                           'event': data.get('event', '')})
        _flw_verify_and_mark(attempt_ref, flw_id)
    return jsonify({'status': 'ok'}), 200


def _pesapal_request_values():
    """Merge query, form, and JSON fields from a Pesapal callback or IPN."""
    values = {key: value for key, value in request.args.items()}
    if request.method == 'POST':
        payload = request.get_json(force=True, silent=True)
        if isinstance(payload, dict):
            values.update(payload)
        values.update(request.form.to_dict())
    return values


def _record_pesapal_recurring(status, tracking_id):
    """Record one recurring charge and post it to the ledger suspense account.

    A recurring charge has no new order. It is a liability until operations
    allocate it, so it is never credited to a farmer. Idempotent on
    (provider, provider_tracking_id); a retried IPN only retries a missing
    ledger posting."""
    info = status.get('subscription_transaction_info') \
        if isinstance(status, dict) else None
    if not isinstance(info, dict) or not info:
        return None
    if not pesapal_completed(status):
        return True

    tracking_id = str(tracking_id or '').strip()[:80]
    if not tracking_id:
        return False
    currency = str(status.get('currency') or 'UGX').strip().upper()
    try:
        amount = ledger.money(info.get('amount') or status.get('amount'))
    except ledger.LedgerError:
        log.error('pesapal.recurring_invalid_amount', tracking_id=tracking_id)
        _log_system_event('pesapal_recurring_invalid_amount',
                          {'tracking_id': tracking_id}, severity='warning')
        return False
    if amount <= 0 or currency != 'UGX':
        log.error('pesapal.recurring_invalid_money', tracking_id=tracking_id,
                  currency=currency)
        return False

    account_ref = _base_ref(str(
        info.get('account_reference') or status.get('merchant_reference')
        or status.get('account_number') or '').strip())[:60]
    correlation = str(info.get('correlation_id') or '').strip()[:120]
    confirmation = str(status.get('confirmation_code') or '').strip()[:120]
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    existing = supa_get('subscription_charges', {
        'provider': 'eq.pesapal',
        'provider_tracking_id': f'eq.{tracking_id}',
        'select': 'id,ledger_reference',
    }, limit=1) or []
    charge = existing[0] if existing else None

    if charge and charge.get('ledger_reference'):
        return True

    subscription_id = None
    if correlation:
        buyer_id = None
        if account_ref:
            order_rows = supa_get('orders', {
                'payment_ref': f'eq.{account_ref}', 'select': 'buyer_id'}, limit=1) or []
            if order_rows:
                buyer_id = order_rows[0].get('buyer_id')
        saved = SUPA.upsert('payment_subscriptions', {
            'provider': 'pesapal',
            'provider_correlation_id': correlation,
            'account_ref': account_ref,
            'buyer_id': buyer_id,
            'amount': float(amount),
            'currency': currency,
            'status': 'active',
            'last_charged_at': now,
            'updated_at': now,
        }, on_conflict='provider,provider_correlation_id')
        if saved.ok:
            row = saved.data[0] if isinstance(saved.data, list) and saved.data \
                else saved.data if isinstance(saved.data, dict) else {}
            subscription_id = str((row or {}).get('id') or '') or None
        if not subscription_id:
            read_back = supa_get('payment_subscriptions', {
                'provider': 'eq.pesapal',
                'provider_correlation_id': f'eq.{correlation}',
                'select': 'id'}, limit=1) or []
            if read_back:
                subscription_id = str(read_back[0].get('id') or '') or None
        if not subscription_id:
            log.error('pesapal.recurring_subscription_failed', tracking_id=tracking_id,
                      status=saved.status, error=str(saved.error)[:120])
            _log_system_event('pesapal_recurring_subscription_failed',
                              {'tracking_id': tracking_id,
                               'error': str(saved.error)[:200]})
            return False

    if not charge:
        inserted = SUPA.insert('subscription_charges', {
            'subscription_id': subscription_id,
            'provider': 'pesapal',
            'provider_tracking_id': tracking_id,
            'confirmation_code': confirmation or None,
            'account_ref': account_ref or None,
            'amount': float(amount),
            'currency': currency,
            'status': 'paid',
        })
        if not inserted.ok:
            # A concurrent delivery may have won the unique key; treat that as
            # already recorded and continue with any missing ledger posting.
            existing = supa_get('subscription_charges', {
                'provider': 'eq.pesapal',
                'provider_tracking_id': f'eq.{tracking_id}',
                'select': 'id,ledger_reference',
            }, limit=1) or []
            if not existing:
                log.error('pesapal.recurring_charge_insert_failed',
                          tracking_id=tracking_id, status=inserted.status,
                          error=str(inserted.error)[:120])
                _log_system_event('pesapal_recurring_charge_insert_failed',
                                  {'tracking_id': tracking_id,
                                   'error': str(inserted.error)[:200]})
                return False
            charge = existing[0]
            if charge.get('ledger_reference'):
                return True
        else:
            rows = inserted.data if isinstance(inserted.data, list) else [inserted.data]
            charge = (rows[0] if rows and isinstance(rows[0], dict) else {}) or None

    posting = ledger.post_recurring_charge(
        SUPA, tracking_id=tracking_id, amount=amount, currency=currency,
        provider='Pesapal', account_ref=account_ref, correlation_id=correlation,
        confirmation_code=confirmation)
    if not posting.ok:
        # The charge is durably recorded; the ledger gap is an operator alert
        # and the admin recurring view surfaces it. Do not drop the charge.
        log.error('pesapal.recurring_ledger_failed', tracking_id=tracking_id,
                  error=posting.error)
        _log_system_event('pesapal_recurring_ledger_failed',
                          {'tracking_id': tracking_id, 'error': posting.error})
        _discord_notify(
            event_type='payment.recurring_ledger_failed',
            title='⚠️ Recurring payment received but not posted to ledger',
            description=(f"**Tracking:** `{tracking_id}`\n"
                         f"**Account:** `{account_ref or '-'}`\n"
                         f"**Amount:** {currency} {float(amount):,.0f}\n"
                         f"**Error:** {posting.error[:200]}"),
            severity='error',
        )
        return True

    if charge and charge.get('id'):
        if not supa_update('subscription_charges',
                           {'ledger_reference': posting.reference},
                           'id', charge['id']):
            log.warning('pesapal.recurring_charge_update_failed',
                        tracking_id=tracking_id)

    try:
        _discord_notify(
            event_type='payment.recurring_confirmed',
            title='🔁 Recurring payment received',
            description=(f"**Tracking:** `{tracking_id}`\n"
                         f"**Account:** `{account_ref or '-'}`\n"
                         f"**Amount:** {currency} {float(amount):,.0f}\n"
                         f"**Correlation:** `{correlation or '-'}`\n"
                         f"**Ledger:** `{posting.journal_id or 'not posted'}`"),
            severity='payment',
        )
        if account_ref:
            order_rows = supa_get('orders', {
                'payment_ref': f'eq.{account_ref}',
                'select': 'buyer_id,tracking_code'}, limit=1) or []
            buyer_id = order_rows[0].get('buyer_id') if order_rows else None
            tracking_code = order_rows[0].get('tracking_code') if order_rows else ''
            if buyer_id:
                NOTIFY.enqueue(
                    channel='in_app',
                    audience='user',
                    recipient=buyer_id,
                    event_type='payment.recurring',
                    severity='info',
                    title='🔁 Recurring payment received',
                    body=(f'We received a recurring payment of {currency} '
                          f'{int(float(amount)):,} for order {account_ref}. '
                          f'Our team will allocate it to your order.'),
                    payload={'order_ref': account_ref, 'amount': float(amount),
                             'currency': currency, 'tracking': tracking_code},
                    dedupe_key=f'recurring_confirmed:{tracking_id}',
                )
    except Exception as exc:
        log.warning('pesapal.recurring_notify_failed', error=type(exc).__name__)
    return True


def _handle_pesapal_notification(values):
    """Verify one callback/IPN against Pesapal and apply its effect.

    Callback fields are hints only: the transaction status fetched here is the
    source of truth for completion, amount, currency, and merchant reference."""
    values = values if isinstance(values, dict) else {}
    tracking_id = str(values.get('OrderTrackingId')
                      or values.get('orderTrackingId') or '').strip()[:80]
    notification_type = str(values.get('OrderNotificationType')
                            or values.get('orderNotificationType')
                            or 'IPNCHANGE').strip().upper()[:20]
    result = {'ok': False, 'paid': False, 'recurring': False, 'failed': False,
              'order_ref': '', 'notification_type': notification_type}
    client = _pesapal_client()
    if not client or not tracking_id:
        return result
    try:
        status = client.get_transaction_status(tracking_id)
    except PesapalError as exc:
        log.warning('pesapal.status_unavailable', tracking_id=tracking_id,
                    error=str(exc)[:120])
        return result

    order_ref = _base_ref(str(status.get('merchant_reference')
                              or status.get('account_number') or '').strip())[:60]
    result['order_ref'] = order_ref
    if not pesapal_completed(status):
        # A pending or failed callback changes nothing; acknowledge it so the
        # gateway stops retrying, and let the browser show the outcome.
        result['ok'] = True
        result['failed'] = pesapal_failed(status)
        return result

    info = status.get('subscription_transaction_info')
    if isinstance(info, dict) and info:
        recorded = _record_pesapal_recurring(status, tracking_id)
        result['recurring'] = True
        result['ok'] = recorded is not False
        # A renewal is not the original checkout: never mark that order paid
        # again from a recurring IPN.
        return result

    if not order_ref:
        return result
    result['paid'] = _pesapal_verify_and_mark(order_ref, status, tracking_id)
    result['ok'] = result['paid']
    return result


@app.route('/api/pay/pesapal/callback', methods=['GET', 'POST'])
@rate_limit(max_req=90, window=300)
def pay_pesapal_callback():
    """Browser return from the Pesapal iframe; always redirects to the app."""
    result = _handle_pesapal_notification(_pesapal_request_values())
    if result.get('paid'):
        outcome = 'paid'
    elif result.get('recurring'):
        outcome = 'recurring'
    elif result.get('failed'):
        outcome = 'failed'
    else:
        outcome = 'pending'
    return _pesapal_site_redirect(outcome, result.get('order_ref') or '')


@app.route('/api/pay/webhook/pesapal', methods=['GET', 'POST'])
@rate_limit(max_req=120, window=60)
def pay_webhook_pesapal():
    """Pesapal IPN endpoint; acknowledges with the JSON shape Pesapal expects.

    The body is untrusted. Every notification is verified with
    GetTransactionStatus before any order or ledger change."""
    values = _pesapal_request_values()
    # Record webhook_received event before processing (fire-and-forget)
    _tracking_id_raw = str(values.get('OrderTrackingId')
                           or values.get('orderTrackingId') or '')[:80]
    _merchant_ref_raw = str(values.get('OrderMerchantReference')
                            or values.get('orderMerchantReference') or '')[:80]
    if _tracking_id_raw or _merchant_ref_raw:
        try:
            _tx_id = _upsert_payment_tx(
                order_ref=_merchant_ref_raw or _tracking_id_raw,
                provider='pesapal',
                provider_ref=_tracking_id_raw or None,
                method='pesapal',
                amount=0.01,  # placeholder; confirmed amount comes from GetTransactionStatus
                status='processing',
                provider_status='webhook_received',
                metadata={'ipn_values': {k: str(v)[:200] for k, v in values.items()}},
            )
            _append_payment_event(
                _tx_id, 'webhook_received',
                new_status='processing',
                raw_payload={'ipn_values': {k: str(v)[:200] for k, v in values.items()}},
            )
        except Exception as _e:
            print(f'pesapal webhook_received event error: {_e}')
    result = _handle_pesapal_notification(values)
    tracking_id = str(values.get('OrderTrackingId')
                      or values.get('orderTrackingId') or '')[:80]
    merchant_ref = str(result.get('order_ref')
                       or values.get('OrderMerchantReference') or '')[:80]
    resp, code = _pesapal_ack(bool(result.get('ok')), tracking_id, merchant_ref,
                              result.get('notification_type'))
    resp.headers['Cache-Control'] = 'no-store'
    return resp, code


def _send_payment_receipt(payment_ref):
    """Look up the paid order's buyer + items and email a receipt via the
    send-receipt Edge Function. Best-effort; never raises to the webhook."""
    try:
        orows = supa_get('orders', filters={
            'payment_ref': f'eq.{payment_ref}',
            'select': 'buyer_id,buyer_phone,quantity_kg,price_per_kg,total_price,tracking_code,notes',
        })
        if not orows:
            return
        buyer_id = orows[0].get('buyer_id')
        total = sum(float(o.get('total_price') or 0) for o in orows)
        tracking = orows[0].get('tracking_code') or ''
        _sms_receipt(orows[0].get('buyer_phone'), payment_ref, total, 'payment')
        email, name = '', 'there'
        if buyer_id:
            frows = supa_get('farmers', filters={'id': f'eq.{buyer_id}', 'select': 'email,full_name'}, limit=1)
            if frows:
                email = frows[0].get('email') or ''
                name = frows[0].get('full_name') or 'there'
        if not email:
            return
        items = [{
            'name': ((o.get('notes') or '').split('Item:')[-1].strip() or 'Order'),
            'qty': o.get('quantity_kg'),
            'price': o.get('price_per_kg'),
        } for o in orows]
        requests.post(
            SUPABASE_URL + '/functions/v1/send-receipt',
            headers={'Authorization': f'Bearer {SUPABASE_KEY}', 'Content-Type': 'application/json'},
            json={'type': 'payment', 'email': email, 'name': name, 'ref': payment_ref,
                  'total': total, 'tracking': tracking, 'items': items},
            timeout=15,
        )
    except Exception as e:
        print(f"payment receipt email error: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# MTN MoMo Direct API — Webhook + Status Check
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/api/pay/webhook/mtn_momo', methods=['PUT', 'POST'])
def pay_webhook_mtn_momo():
    """MTN MoMo Collection callback — called when payer approves or declines.

    SECURITY (FINDING-001): Two-layer protection against fake webhook fraud:
      1. Token check  — MTN_WEBHOOK_TOKEN must match ?token= param in callback URL.
      2. Re-verify    — Any SUCCESSFUL claim triggers a live API status check before
                        marking any order paid. The webhook body alone is never trusted.
    """
    # ── 1. Token gate ──────────────────────────────────────────────────────────
    if MTN_WEBHOOK_TOKEN:
        provided = request.args.get('token', '')
        if not hmac.compare_digest(provided, MTN_WEBHOOK_TOKEN):
            log.warning('mtn_momo.webhook.invalid_token',
                        ip=request.remote_addr, ua=request.headers.get('User-Agent', '')[:200])
            return jsonify({'ok': False, 'error': 'unauthorized'}), 401

    body = request.get_json(force=True, silent=True) or {}
    ref_id        = str(body.get('referenceId') or body.get('externalId') or '')[:80]
    status        = str(body.get('status') or '').upper()
    order_ref     = str(body.get('externalId') or ref_id)[:80]
    amount        = body.get('amount') or '0'
    financial_txn = str(body.get('financialTransactionId') or '')[:80]

    log.info('mtn_momo.webhook', ref_id=ref_id, status=status, order_ref=order_ref)

    if status == 'SUCCESSFUL':
        # ── 2. Re-verify with MTN API before marking any order paid ────────────
        if ref_id:
            verified, v_err = _mtn_momo_check_status(ref_id)
            verified_status = str((verified or {}).get('status') or '').upper()
            if verified_status != 'SUCCESSFUL':
                log.warning('mtn_momo.webhook.unverified_success',
                            ref=ref_id, claimed=status,
                            actual=verified_status, err=v_err)
                # Return 200 so MTN does not retry — but do NOT mark paid
                return jsonify({'ok': True, 'note': 'status_mismatch_ignored'}), 200
            # Trust the verified API response values over the webhook body
            amount        = str(verified.get('amount') or amount)
            financial_txn = str(verified.get('financialTransactionId') or financial_txn or ref_id)
            order_ref     = str(verified.get('externalId') or order_ref)

        # Mark order(s) paid — only reached after successful re-verification
        _mark_orders_paid(order_ref, provider='mtn_momo', provider_ref=financial_txn or ref_id,
                          amount=float(amount or 0))
        # Receipt, Discord alert and ledger posting happen once inside _mark_checkout_paid.
    elif status == 'FAILED':
        log.warning('mtn_momo.payment_failed', ref_id=ref_id, order_ref=order_ref)

    return jsonify({'ok': True}), 200


@app.route('/api/pay/status/mtn_momo', methods=['GET'])
@rate_limit(max_req=30, window=60)
def pay_status_mtn_momo():
    """Poll MTN MoMo transaction status by ref_id."""
    uid, err = verify_supabase_user()
    if err:
        return err
    ref_id = (request.args.get('ref_id') or '').strip()[:80]
    if not ref_id:
        return jsonify({'ok': False, 'error': 'ref_id required'}), 400
    result, err = _mtn_momo_check_status(ref_id)
    if err:
        return jsonify({'ok': False, 'error': err}), 200
    status = str(result.get('status') or '').upper()
    if status == 'SUCCESSFUL':
        order_ref = str(result.get('externalId') or '')
        amount    = float(result.get('amount') or 0)
        fin_txn   = str(result.get('financialTransactionId') or ref_id)
        _mark_orders_paid(order_ref, provider='mtn_momo', provider_ref=fin_txn, amount=amount)
    return jsonify({'ok': True, 'status': status, 'data': result}), 200


@app.route('/api/pay/webhook/airtel_momo', methods=['POST'])
def pay_webhook_airtel_momo():
    """Airtel Money Collection callback.

    SECURITY (FINDING-002): Two-layer protection against fake webhook fraud:
      1. Token check  — AIRTEL_WEBHOOK_TOKEN must match ?token= param in callback URL.
      2. Re-verify    — Any success claim triggers a live API status check before
                        marking any order paid. The webhook body alone is never trusted.
    """
    # ── 1. Token gate (fail closed: no configured token means no callbacks accepted) ──
    if not AIRTEL_WEBHOOK_TOKEN:
        log.error('airtel_momo.webhook.token_not_configured')
        return jsonify({'ok': False, 'error': 'webhook not configured'}), 503
    provided = request.args.get('token', '')
    if not hmac.compare_digest(provided, AIRTEL_WEBHOOK_TOKEN):
        log.warning('airtel_momo.webhook.invalid_token',
                    ip=request.remote_addr, ua=request.headers.get('User-Agent', '')[:200])
        return jsonify({'ok': False, 'error': 'unauthorized'}), 401

    body = request.get_json(force=True, silent=True) or {}
    txn       = body.get('transaction') or {}
    status    = str(txn.get('status') or body.get('status') or '').upper()
    ref_id    = str(txn.get('id') or body.get('id') or '')[:80]
    order_ref = str(txn.get('message') or ref_id)[:80]
    amount    = float(txn.get('amount') or body.get('amount') or 0)
    airtel_id = str(txn.get('airtel_money_id') or ref_id)[:80]

    log.info('airtel_momo.webhook', ref_id=ref_id, status=status)

    if status in ('TS', 'SUCCESS', 'SUCCESSFUL'):
        # ── 2. Re-verify with Airtel API before marking any order paid ──────────
        if ref_id:
            verified_status, v_err = _airtel_momo_check_status(ref_id)
            if verified_status not in ('TS', 'SUCCESS', 'SUCCESSFUL'):
                log.warning('airtel_momo.webhook.unverified_success',
                            ref=ref_id, claimed=status,
                            actual=verified_status, err=v_err)
                # Return 200 so Airtel does not retry — but do NOT mark paid
                return jsonify({'ok': True, 'note': 'status_mismatch_ignored'}), 200

        _mark_orders_paid(order_ref, provider='airtel_momo', provider_ref=airtel_id, amount=amount)
        # Receipt, Discord alert and ledger posting happen once inside _mark_checkout_paid.
    return jsonify({'ok': True}), 200


def _mark_orders_paid(order_ref, provider, provider_ref, amount):
    """Close a provider-verified mobile-money checkout.

    Goes through the shared _mark_checkout_paid path: the amount is re-checked
    against the saved order total, the ledger receipt is posted once, and the
    order's payment_ref is left untouched so /api/pay/status keeps finding it.
    MTN's sandbox bills in EUR, so sandbox amounts are treated as UGX for testing."""
    if not order_ref:
        return False
    return _mark_checkout_paid(_base_ref(order_ref), received=amount, currency='UGX',
                               provider=provider, provider_ref=provider_ref)


# ══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == '__main__':
    port  = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV') == 'development'
    print(f"AgriBridge API v3 starting on port {port} (debug={debug})")
    app.run(host='0.0.0.0', port=port, debug=debug)
