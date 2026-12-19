"""US-01: Student registration API tests.

AC1 — valid form → 201, password stored as bcrypt hash, redirects to login
AC2 — duplicate email → 409 with exact error message
AC3 — duplicate student ID → 409 with exact error message
AC4 — non-NYP email → 400
AC5 — any required field missing → 400 naming the field
AC6 — password < 8 chars → 400
AC7 — password column in DB is bcrypt hash, never plaintext
AC8 — already logged-in user hits /api/register → 302
"""
import bcrypt
import pytest

from app.db import get_db

VALID = {
    'student_id': 'S1234567A',
    'first_name': 'Alex',
    'last_name': 'Tan',
    'display_name': 'AlexNYP',
    'email': 'alex@mymail.nyp.edu.sg',
    'contact_number': '91234567',
    'password': 'SecurePass1',
}


def _reg(client, overrides=None):
    return client.post('/api/register', json={**VALID, **(overrides or {})})


# ---------------------------------------------------------------------------
# AC1 — valid registration returns 201, no password in response
# ---------------------------------------------------------------------------

def test_register_valid_returns_201(client):
    assert _reg(client).status_code == 201


def test_register_response_has_no_password_field(client):
    body = _reg(client).get_json()
    assert 'password' not in body
    assert 'password_hash' not in body


# ---------------------------------------------------------------------------
# AC2 — duplicate email → 409
# ---------------------------------------------------------------------------

def test_register_duplicate_email_returns_409(client):
    _reg(client)
    resp = _reg(client, {'student_id': 'S9999999B'})
    assert resp.status_code == 409
    assert 'email already exists' in resp.get_json()['error']


# ---------------------------------------------------------------------------
# AC3 — duplicate student ID → 409
# ---------------------------------------------------------------------------

def test_register_duplicate_student_id_returns_409(client):
    _reg(client)
    resp = _reg(client, {'email': 'other@mymail.nyp.edu.sg'})
    assert resp.status_code == 409
    assert 'Student ID is already registered' in resp.get_json()['error']


# ---------------------------------------------------------------------------
# AC4 — non-NYP email → 400
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('bad_email', [
    'alex@gmail.com',
    'alex@nyp.edu.sg',
    'alex@mymail.nyp.edu',
    'alex@student.nyp.edu.sg',
])
def test_register_non_nyp_email_returns_400(client, bad_email):
    resp = _reg(client, {'email': bad_email})
    assert resp.status_code == 400
    assert 'mymail.nyp.edu.sg' in resp.get_json()['error']


# ---------------------------------------------------------------------------
# AC5 — missing required field → 400
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('field', [
    'student_id', 'first_name', 'last_name',
    'display_name', 'email', 'contact_number', 'password',
])
def test_register_missing_field_returns_400(client, field):
    payload = {k: v for k, v in VALID.items() if k != field}
    resp = client.post('/api/register', json=payload)
    assert resp.status_code == 400
    assert field in resp.get_json()['error']


# ---------------------------------------------------------------------------
# AC6 — password shorter than 8 characters → 400
# ---------------------------------------------------------------------------

def test_register_short_password_returns_400(client):
    resp = _reg(client, {'password': 'abc123'})
    assert resp.status_code == 400
    assert '8 characters' in resp.get_json()['error']


# ---------------------------------------------------------------------------
# AC7 — password stored as bcrypt hash, never plaintext
# ---------------------------------------------------------------------------

def test_register_password_is_bcrypt_hash(app, client):
    _reg(client)
    with app.app_context():
        row = get_db().execute(
            'SELECT password_hash FROM users WHERE email = ?',
            ('alex@mymail.nyp.edu.sg',),
        ).fetchone()
    stored = row['password_hash']
    assert stored.startswith('$2'), 'Expected a bcrypt hash starting with $2'
    assert stored != VALID['password']
    assert bcrypt.checkpw(VALID['password'].encode(), stored.encode())


# ---------------------------------------------------------------------------
# AC8 — already logged in → 302
# ---------------------------------------------------------------------------

def test_register_already_logged_in_returns_302(client):
    _reg(client)
    client.post('/api/login', json={
        'email': VALID['email'], 'password': VALID['password'],
    })
    resp = _reg(client, {'student_id': 'S0000001B', 'email': 'new@mymail.nyp.edu.sg'})
    assert resp.status_code == 302
