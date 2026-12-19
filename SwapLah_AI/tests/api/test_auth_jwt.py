"""US-31: JWT login and US-34: JWT logout API tests.

US-31 AC1 — valid credentials authenticate successfully (200 + access_token)
US-31 AC2 — unknown email -> 401
US-31 AC3 — incorrect password -> 401
US-31 AC4 — missing email -> 400
US-31 AC5 — missing password -> 400
US-31 AC6 — invalid NYP email format -> 400
US-31 AC7 — JWT token is returned after successful login
US-31 AC8 — password hash is never returned

US-34 AC1 — authenticated users can log out successfully
US-34 AC2 — missing authentication token -> 401
US-34 AC3 — invalid JWT -> 401
US-34 AC4 — expired JWT -> 401
US-34 AC5 — blacklisted tokens cannot be reused
US-34 AC6 — logout endpoint returns a success message
US-34 AC7 — protected endpoints reject invalidated tokens
"""
import jwt
import pytest

from app.db import get_db
from tests.conftest import seed_account

EMAIL = 'jwtuser@mymail.nyp.edu.sg'
PASSWORD = 'password1'


def _seed(app, **overrides):
    with app.app_context():
        seed_account(get_db(), user_id=1, email=EMAIL, display_name='JWT User',
                     password=PASSWORD, **overrides)


def _login(client, email=EMAIL, password=PASSWORD):
    return client.post('/api/auth/login', json={'email': email, 'password': password})


# ---------------------------------------------------------------------------
# US-31 AC1 / AC7 / AC8 — successful login
# ---------------------------------------------------------------------------

def test_login_valid_credentials_returns_200(app, client):
    _seed(app)
    assert _login(client).status_code == 200


def test_login_returns_access_token_and_user(app, client):
    _seed(app)
    body = _login(client).get_json()
    assert body['message'] == 'Login successful'
    assert 'access_token' in body and body['access_token']
    assert body['user'] == {'user_id': 1, 'name': 'JWT User', 'email': EMAIL}


def test_login_token_decodes_with_expected_claims(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    with app.app_context():
        payload = jwt.decode(token, app.config['JWT_SECRET_KEY'], algorithms=['HS256'])
    assert payload['user_id'] == 1
    assert payload['email'] == EMAIL
    assert payload['role'] == 'student'
    assert 'exp' in payload


def test_login_response_never_contains_password_hash(app, client):
    _seed(app)
    body = _login(client).get_json()
    assert 'password_hash' not in body
    assert 'password_hash' not in body['user']
    assert 'password' not in body['user']


def test_login_admin_role_claim(app, client):
    _seed(app, is_admin=1)
    token = _login(client).get_json()['access_token']
    with app.app_context():
        payload = jwt.decode(token, app.config['JWT_SECRET_KEY'], algorithms=['HS256'])
    assert payload['role'] == 'admin'


def test_login_trims_whitespace_from_email(app, client):
    _seed(app)
    resp = _login(client, email=f'  {EMAIL}  ')
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# US-31 AC2 / AC3 — unknown email / wrong password
# ---------------------------------------------------------------------------

def test_login_unknown_email_returns_401(client):
    resp = _login(client, email='nobody@mymail.nyp.edu.sg')
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Invalid email or password.'


def test_login_wrong_password_returns_401(app, client):
    _seed(app)
    resp = _login(client, password='WrongPassword1')
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Invalid email or password.'


def test_login_unknown_email_and_wrong_password_have_identical_message(app, client):
    _seed(app)
    unknown = _login(client, email='nobody@mymail.nyp.edu.sg').get_json()['message']
    wrong_pw = _login(client, password='WrongPassword1').get_json()['message']
    assert unknown == wrong_pw


def test_login_suspended_account_returns_403(app, client):
    _seed(app, account_status='suspended')
    resp = _login(client)
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# US-31 AC4 / AC5 / AC6 — validation
# ---------------------------------------------------------------------------

def test_login_missing_email_returns_400(client):
    resp = client.post('/api/auth/login', json={'password': PASSWORD})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Email is required.'


def test_login_missing_password_returns_400(client):
    resp = client.post('/api/auth/login', json={'email': EMAIL})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Password is required.'


def test_login_invalid_nyp_email_format_returns_400(client):
    resp = _login(client, email='example@gmail.com')
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Only NYP email addresses are allowed.'


# ---------------------------------------------------------------------------
# US-34: logout
# ---------------------------------------------------------------------------

def test_logout_with_valid_token_returns_200(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    assert resp.status_code == 200
    assert resp.get_json()['message'] == 'Logout successful.'


def test_logout_missing_token_returns_401(client):
    resp = client.post('/api/auth/logout')
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Authorization token is required.'


def test_logout_invalid_token_returns_401(client):
    resp = client.post('/api/auth/logout', headers={'Authorization': 'Bearer not-a-real-token'})
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Invalid or expired token.'


def test_logout_expired_token_returns_401(app, client):
    _seed(app)
    with app.app_context():
        expired_payload = {
            'user_id': 1, 'email': EMAIL, 'role': 'student', 'jti': 'expired-jti',
            'iat': 0, 'exp': 1,  # 1970-01-01, long expired
        }
        token = jwt.encode(expired_payload, app.config['JWT_SECRET_KEY'], algorithm='HS256')
    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Token has expired.'


def test_logout_blacklisted_token_cannot_be_reused(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    headers = {'Authorization': f'Bearer {token}'}

    first = client.post('/api/auth/logout', headers=headers)
    assert first.status_code == 200

    second = client.post('/api/auth/logout', headers=headers)
    assert second.status_code == 401
    assert second.get_json()['message'] == 'Invalid or expired token.'


def test_logout_records_blacklist_row(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    with app.app_context():
        row = get_db().execute(
            'SELECT user_id FROM token_blacklist'
        ).fetchone()
    assert row['user_id'] == 1


# ---------------------------------------------------------------------------
# US-24: 30-minute inactivity timeout, no-cache headers
# ---------------------------------------------------------------------------

def _decoded_jti(app, token):
    with app.app_context():
        return jwt.decode(token, app.config['JWT_SECRET_KEY'], algorithms=['HS256'])['jti']


def test_login_creates_active_session_row(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    jti = _decoded_jti(app, token)
    with app.app_context():
        row = get_db().execute(
            'SELECT user_id FROM active_sessions WHERE jti = ?', (jti,)
        ).fetchone()
    assert row['user_id'] == 1


def test_logout_removes_active_session_row(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    jti = _decoded_jti(app, token)
    client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    with app.app_context():
        row = get_db().execute(
            'SELECT 1 FROM active_sessions WHERE jti = ?', (jti,)
        ).fetchone()
    assert row is None


def test_logout_after_30min_inactivity_returns_401(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    jti = _decoded_jti(app, token)
    with app.app_context():
        db = get_db()
        db.execute(
            "UPDATE active_sessions SET last_activity_at = datetime('now', '-31 minutes') "
            'WHERE jti = ?', (jti,),
        )
        db.commit()

    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    assert resp.status_code == 401
    assert resp.get_json()['message'] == 'Token has expired.'


def test_idle_token_is_blacklisted_and_session_dropped(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    jti = _decoded_jti(app, token)
    with app.app_context():
        db = get_db()
        db.execute(
            "UPDATE active_sessions SET last_activity_at = datetime('now', '-31 minutes') "
            'WHERE jti = ?', (jti,),
        )
        db.commit()

    client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})

    with app.app_context():
        db = get_db()
        blacklisted = db.execute(
            'SELECT 1 FROM token_blacklist WHERE jti = ?', (jti,)
        ).fetchone()
        session_row = db.execute(
            'SELECT 1 FROM active_sessions WHERE jti = ?', (jti,)
        ).fetchone()
    assert blacklisted is not None
    assert session_row is None


def test_activity_within_timeout_keeps_session_alive(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    jti = _decoded_jti(app, token)
    with app.app_context():
        db = get_db()
        db.execute(
            "UPDATE active_sessions SET last_activity_at = datetime('now', '-10 minutes') "
            'WHERE jti = ?', (jti,),
        )
        db.commit()

    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    assert resp.status_code == 200


def test_token_without_tracked_session_returns_401(app, client):
    """A structurally valid JWT whose jti was never registered (e.g. crafted
    outside the login flow) must be rejected — no active_sessions row means
    there is nothing to prove the session is still alive."""
    _seed(app)
    with app.app_context():
        payload = {
            'user_id': 1, 'email': EMAIL, 'role': 'student', 'jti': 'never-issued',
            'iat': 0, 'exp': 9999999999,
        }
        token = jwt.encode(payload, app.config['JWT_SECRET_KEY'], algorithm='HS256')
    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    assert resp.status_code == 401


def test_protected_response_has_no_cache_headers(app, client):
    _seed(app)
    token = _login(client).get_json()['access_token']
    resp = client.post('/api/auth/logout', headers={'Authorization': f'Bearer {token}'})
    cache_control = resp.headers.get('Cache-Control', '')
    assert 'no-store' in cache_control
    assert 'no-cache' in cache_control
    assert resp.headers.get('Pragma') == 'no-cache'
