"""US-04: Profile page API tests.

AC1 — logged-in user GET /profile → 200 with all fields (no password)
AC2 — display_name and contact_number match what was registered (from DB)
AC3 — JSON response contains no password or password_hash key
AC4 — unauthenticated request → 401, no profile data returned
AC5 — logged-in user requests /profile/<other_user_id> → 403
"""
import pytest

from app.db import get_db
from tests.conftest import seed_user

VALID = {
    'student_id': 'S1234567A',
    'first_name': 'Alex',
    'last_name': 'Tan',
    'display_name': 'AlexNYP',
    'email': 'alex@mymail.nyp.edu.sg',
    'contact_number': '91234567',
    'password': 'SecurePass1',
}


def _register_and_login(client, overrides=None):
    data = {**VALID, **(overrides or {})}
    client.post('/api/register', json=data)
    client.post('/api/login', json={'email': data['email'], 'password': data['password']})
    return data


# ---------------------------------------------------------------------------
# AC1 — logged-in user → 200 with all required fields
# ---------------------------------------------------------------------------

def test_profile_logged_in_returns_200(client):
    _register_and_login(client)
    assert client.get('/profile').status_code == 200


def test_profile_contains_all_required_fields(client):
    _register_and_login(client)
    body = client.get('/profile').get_json()
    for field in ('student_id', 'first_name', 'last_name', 'display_name', 'email', 'contact_number'):
        assert field in body, f'Missing field: {field}'


def test_profile_by_own_user_id_returns_200(app, client):
    _register_and_login(client)
    with app.app_context():
        user_id = get_db().execute(
            'SELECT id FROM users WHERE email = ?', (VALID['email'],)
        ).fetchone()['id']
    assert client.get(f'/profile/{user_id}').status_code == 200


# ---------------------------------------------------------------------------
# AC2 — data is read from DB (display_name + contact_number match registration)
# ---------------------------------------------------------------------------

def test_profile_returns_correct_display_name(client):
    _register_and_login(client)
    assert client.get('/profile').get_json()['display_name'] == 'AlexNYP'


def test_profile_returns_correct_contact_number(client):
    _register_and_login(client)
    assert client.get('/profile').get_json()['contact_number'] == '91234567'


# ---------------------------------------------------------------------------
# AC3 — no password field under any key
# ---------------------------------------------------------------------------

def test_profile_response_has_no_password_field(client):
    _register_and_login(client)
    body = client.get('/profile').get_json()
    for key in body:
        assert 'password' not in key.lower(), f'Unexpected key: {key}'


# ---------------------------------------------------------------------------
# AC4 — unauthenticated → 401, no profile data
# ---------------------------------------------------------------------------

def test_profile_unauthenticated_returns_401(client):
    assert client.get('/profile').status_code == 401


def test_profile_unauthenticated_returns_no_profile_data(client):
    body = client.get('/profile').get_json()
    for field in ('student_id', 'first_name', 'last_name', 'display_name', 'email', 'contact_number'):
        assert field not in body


# ---------------------------------------------------------------------------
# AC5 — accessing another user's profile → 403, no data leaked
# ---------------------------------------------------------------------------

def test_profile_other_user_returns_403(app, client):
    _register_and_login(client)
    with app.app_context():
        seed_user(get_db(), user_id=99, student_id='S9999999Z',
                  email='other@mymail.nyp.edu.sg', display_name='Other')
    assert client.get('/profile/99').status_code == 403


def test_profile_other_user_leaks_no_data(app, client):
    _register_and_login(client)
    with app.app_context():
        seed_user(get_db(), user_id=99, student_id='S9999999Z',
                  email='other@mymail.nyp.edu.sg', display_name='Other')
    body = client.get('/profile/99').get_json()
    for field in ('student_id', 'email', 'contact_number', 'display_name'):
        assert field not in body
