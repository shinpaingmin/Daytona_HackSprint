"""US-21: Update Student Profile Details API tests.

AC1 — valid update succeeds and changes are reflected immediately
AC2 — Email and Student ID cannot be modified (HTTP 403)
AC3 — blank Display Name returns HTTP 400
AC4 — invalid Contact Number returns HTTP 400
AC5 — cross-user update attempts return HTTP 403
AC6 — unauthenticated requests return HTTP 401
"""
from app.db import get_db
from tests.conftest import seed_account

EMAIL = 'profileuser@mymail.nyp.edu.sg'
PASSWORD = 'password1'

VALID_UPDATE = {
    'display_name': 'Johnny',
    'first_name': 'John',
    'last_name': 'Tan',
    'contact_number': '91234567',
}


def _seed(app, user_id=1, **overrides):
    overrides.setdefault('email', EMAIL)
    overrides.setdefault('display_name', 'Original')
    with app.app_context():
        seed_account(get_db(), user_id=user_id, password=PASSWORD, **overrides)


def _token(client, email=EMAIL, password=PASSWORD):
    resp = client.post('/api/auth/login', json={'email': email, 'password': password})
    return resp.get_json()['access_token']


def _auth_headers(token):
    return {'Authorization': f'Bearer {token}'}


def _update(client, token, payload, user_id=None):
    url = f'/api/users/{user_id}' if user_id is not None else '/api/users/profile'
    return client.put(url, json=payload, headers=_auth_headers(token))


# ---------------------------------------------------------------------------
# AC1 — successful update
# ---------------------------------------------------------------------------

def test_update_profile_returns_200(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, VALID_UPDATE)
    assert resp.status_code == 200


def test_update_profile_response_reflects_changes(app, client):
    _seed(app)
    token = _token(client)
    body = _update(client, token, VALID_UPDATE).get_json()
    assert body['message'] == 'Profile updated successfully.'
    assert body['user'] == VALID_UPDATE


def test_update_profile_persists_to_db(app, client):
    _seed(app)
    token = _token(client)
    _update(client, token, VALID_UPDATE)
    with app.app_context():
        row = get_db().execute(
            'SELECT display_name, first_name, last_name, contact_number FROM users WHERE id = 1'
        ).fetchone()
    assert dict(row) == VALID_UPDATE


def test_update_profile_via_explicit_own_id_returns_200(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, VALID_UPDATE, user_id=1)
    assert resp.status_code == 200


def test_update_profile_partial_keeps_unspecified_names(app, client):
    _seed(app, first_name='Alex', last_name='Lee')
    token = _token(client)
    resp = _update(client, token, {
        'display_name': 'NewDisplay', 'contact_number': '81234567',
    })
    body = resp.get_json()
    assert body['user']['first_name'] == 'Alex'
    assert body['user']['last_name'] == 'Lee'
    assert body['user']['display_name'] == 'NewDisplay'


def test_update_profile_response_never_contains_password(app, client):
    _seed(app)
    token = _token(client)
    body = _update(client, token, VALID_UPDATE).get_json()
    for key in body['user']:
        assert 'password' not in key.lower()


# ---------------------------------------------------------------------------
# AC2 — immutable fields
# ---------------------------------------------------------------------------

def test_update_profile_with_email_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'email': 'new@mymail.nyp.edu.sg'})
    assert resp.status_code == 403
    assert resp.get_json()['message'] == 'Email and Student ID cannot be modified.'


def test_update_profile_with_student_id_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'student_id': 'S1234567A'})
    assert resp.status_code == 403
    assert resp.get_json()['message'] == 'Email and Student ID cannot be modified.'


def test_update_profile_email_not_changed_in_db(app, client):
    _seed(app)
    token = _token(client)
    _update(client, token, {**VALID_UPDATE, 'email': 'new@mymail.nyp.edu.sg'})
    with app.app_context():
        row = get_db().execute('SELECT email FROM users WHERE id = 1').fetchone()
    assert row['email'] == EMAIL


def test_update_profile_with_role_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'role': 'admin'})
    assert resp.status_code == 403


def test_update_profile_with_user_id_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'user_id': 999})
    assert resp.status_code == 403


def test_update_profile_with_created_at_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'created_at': '2020-01-01'})
    assert resp.status_code == 403


def test_update_profile_with_password_returns_403(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'password': 'NewPassword1'})
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# AC3 — Display Name validation
# ---------------------------------------------------------------------------

def test_update_profile_blank_display_name_returns_400(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'display_name': '   '})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Display Name is required.'


def test_update_profile_missing_display_name_returns_400(app, client):
    _seed(app)
    token = _token(client)
    payload = {k: v for k, v in VALID_UPDATE.items() if k != 'display_name'}
    resp = _update(client, token, payload)
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Display Name is required.'


def test_update_profile_display_name_too_long_returns_400(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'display_name': 'x' * 51})
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# AC4 — Contact Number validation
# ---------------------------------------------------------------------------

def test_update_profile_contact_number_too_short_returns_400(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'contact_number': '9123456'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == 'Invalid contact number.'


def test_update_profile_contact_number_wrong_prefix_returns_400(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'contact_number': '71234567'})
    assert resp.status_code == 400


def test_update_profile_contact_number_non_digits_returns_400(app, client):
    _seed(app)
    token = _token(client)
    resp = _update(client, token, {**VALID_UPDATE, 'contact_number': '9123-456'})
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# AC5 — cross-user protection
# ---------------------------------------------------------------------------

def test_update_other_users_profile_returns_403(app, client):
    _seed(app, user_id=1)
    with app.app_context():
        seed_account(get_db(), user_id=2, email='other@mymail.nyp.edu.sg', display_name='Other')
    token = _token(client)
    resp = _update(client, token, VALID_UPDATE, user_id=2)
    assert resp.status_code == 403
    assert resp.get_json()['message'] == 'You are not authorised to update this profile.'


def test_update_other_users_profile_not_persisted(app, client):
    _seed(app, user_id=1)
    with app.app_context():
        seed_account(get_db(), user_id=2, email='other@mymail.nyp.edu.sg', display_name='Other')
    token = _token(client)
    _update(client, token, VALID_UPDATE, user_id=2)
    with app.app_context():
        row = get_db().execute('SELECT display_name FROM users WHERE id = 2').fetchone()
    assert row['display_name'] == 'Other'


# ---------------------------------------------------------------------------
# AC6 — authentication required
# ---------------------------------------------------------------------------

def test_update_profile_without_token_returns_401(client):
    resp = client.put('/api/users/profile', json=VALID_UPDATE)
    assert resp.status_code == 401


def test_update_profile_with_invalid_token_returns_401(client):
    resp = client.put(
        '/api/users/profile', json=VALID_UPDATE,
        headers={'Authorization': 'Bearer garbage'},
    )
    assert resp.status_code == 401
