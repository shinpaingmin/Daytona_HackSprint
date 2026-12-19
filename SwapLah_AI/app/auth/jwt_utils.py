"""JWT helpers for US-31 (login), US-34/US-24 (logout + inactivity timeout).

This is a parallel authentication mechanism alongside the existing
session-based auth in routes.py (require_auth / get_current_user_id).
Nothing here touches the session-protected routes.
"""
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, make_response, request

from app.db import get_db


def generate_access_token(user):
    """Build a signed JWT for *user* (a sqlite3.Row from the users table).

    Returns (token, jti, expires_at) so the caller can also blacklist it
    later without re-decoding.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=current_app.config['JWT_EXP_SECONDS'])
    jti = uuid.uuid4().hex
    role = 'admin' if user['is_admin'] else 'student'

    payload = {
        'user_id': user['id'],
        'email': user['email'],
        'role': role,
        'jti': jti,
        'iat': now,
        'exp': expires_at,
    }
    token = jwt.encode(payload, current_app.config['JWT_SECRET_KEY'], algorithm='HS256')
    return token, jti, expires_at


def parse_bearer_token(header_value):
    """Return the raw token from an Authorization header value, or None.

    Pure function — takes the header's string value directly rather than
    reading `request.headers` itself, so the "Bearer <token>" parsing rule
    is unit-testable without a Flask request context.

    Args:
        header_value: the raw 'Authorization' header value, or '' if absent

    Returns:
        str or None
    """
    header = header_value or ''
    if not header.startswith('Bearer '):
        return None
    return header[len('Bearer '):].strip() or None


def _extract_bearer_token():
    """Return the raw token from the current request's Authorization header."""
    return parse_bearer_token(request.headers.get('Authorization', ''))


def is_blacklisted(jti):
    """Return True if *jti* has been revoked (see blacklist_token below)."""
    db = get_db()
    row = db.execute(
        'SELECT 1 FROM token_blacklist WHERE jti = ?', (jti,)
    ).fetchone()
    return row is not None


def blacklist_token(jti, user_id, exp_timestamp):
    """Record *jti* as revoked. *exp_timestamp* is the JWT's numeric `exp` claim."""
    expires_at = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
    db = get_db()
    db.execute(
        'INSERT OR IGNORE INTO token_blacklist (jti, user_id, expires_at) VALUES (?, ?, ?)',
        (jti, user_id, expires_at.strftime('%Y-%m-%d %H:%M:%S')),
    )
    db.commit()


def start_session(jti, user_id):
    """Record a freshly-issued token as an active session (US-24)."""
    db = get_db()
    db.execute('INSERT INTO active_sessions (jti, user_id) VALUES (?, ?)', (jti, user_id))
    db.commit()


def end_session(jti):
    """Drop the active-session row for *jti* (called on logout)."""
    db = get_db()
    db.execute('DELETE FROM active_sessions WHERE jti = ?', (jti,))
    db.commit()


def _session_alive(jti, user_id, exp_timestamp):
    """Check the US-24 inactivity timeout, refreshing last_activity_at if alive.

    Returns False (and blacklists + drops the session) once the token has
    been idle longer than INACTIVITY_TIMEOUT_SECONDS, even if its signature
    and `exp` claim are still valid.
    """
    db = get_db()
    row = db.execute(
        'SELECT (strftime("%s", "now") - strftime("%s", last_activity_at)) AS idle_seconds '
        'FROM active_sessions WHERE jti = ? AND user_id = ?',
        (jti, user_id),
    ).fetchone()

    if row is None:
        return False

    if row['idle_seconds'] > current_app.config['INACTIVITY_TIMEOUT_SECONDS']:
        blacklist_token(jti, user_id, exp_timestamp)
        end_session(jti)
        return False

    db.execute(
        'UPDATE active_sessions SET last_activity_at = CURRENT_TIMESTAMP WHERE jti = ?', (jti,)
    )
    db.commit()
    return True


def _token_user_is_active(user_id):
    """Return whether the token owner still has an active account."""
    row = get_db().execute(
        'SELECT 1 FROM users WHERE id = ? AND account_status = ?',
        (user_id, 'active'),
    ).fetchone()
    return row is not None


def _no_cache_response(rv):
    """Wrap a view's return value and mark it as never cacheable (US-24).

    Prevents the browser Back button (or any cache) from redisplaying a
    protected response after logout / once a token is no longer valid.
    """
    response = make_response(rv)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    return response


def require_jwt(func):
    """Decorator enforcing a valid, non-blacklisted, non-idle Bearer JWT.

    On success, the decoded payload is available via `g.jwt_payload`. The
    response is always marked no-store/no-cache (US-24).
    """
    @wraps(func)
    def wrapper(*args, **kwargs):
        token = _extract_bearer_token()
        if not token:
            return jsonify({'message': 'Authorization token is required.'}), 401

        try:
            payload = jwt.decode(
                token, current_app.config['JWT_SECRET_KEY'], algorithms=['HS256']
            )
        except jwt.ExpiredSignatureError:
            return jsonify({'message': 'Token has expired.'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'message': 'Invalid or expired token.'}), 401

        if is_blacklisted(payload.get('jti')):
            return jsonify({'message': 'Invalid or expired token.'}), 401

        if not _token_user_is_active(payload['user_id']):
            return jsonify({'message': 'Invalid or expired token.'}), 401

        if not _session_alive(payload['jti'], payload['user_id'], payload['exp']):
            return jsonify({'message': 'Token has expired.'}), 401

        g.jwt_payload = payload
        return _no_cache_response(func(*args, **kwargs))

    return wrapper
