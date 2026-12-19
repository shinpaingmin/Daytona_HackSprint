"""US-44: authenticated browser-session profile update tests."""
from app.db import get_db


USER = {
    'student_id': 'S7654321A',
    'first_name': 'Alex',
    'last_name': 'Tan',
    'display_name': 'AlexNYP',
    'email': 'alex44@mymail.nyp.edu.sg',
    'contact_number': '91234567',
    'password': 'SecurePass1',
}

UPDATE = {
    'first_name': 'Alexa',
    'last_name': 'Lim',
    'display_name': 'AlexaNYP',
    'contact_number': '98765432',
}


def _register_and_login(client):
    assert client.post('/api/register', json=USER).status_code == 201
    assert client.post('/api/login', json={
        'email': USER['email'], 'password': USER['password'],
    }).status_code == 200


def test_profile_update_succeeds_and_returns_updated_profile(client):
    _register_and_login(client)
    response = client.put('/api/profile', json=UPDATE)
    assert response.status_code == 200
    body = response.get_json()
    assert body['message'] == 'Profile updated successfully.'
    assert body['user'] == {**UPDATE, 'id': 1, 'student_id': USER['student_id'], 'email': USER['email']}


def test_profile_update_persists_editable_fields(app, client):
    _register_and_login(client)
    assert client.put('/api/profile', json=UPDATE).status_code == 200
    with app.app_context():
        user = get_db().execute(
            'SELECT first_name, last_name, display_name, contact_number FROM users WHERE id = 1'
        ).fetchone()
    assert dict(user) == UPDATE


def test_profile_update_rejects_missing_required_fields(client):
    _register_and_login(client)
    response = client.put('/api/profile', json={'display_name': 'New name'})
    assert response.status_code == 400
    assert response.get_json()['errors'] == {
        'first_name': 'First Name is required.',
        'last_name': 'Last Name is required.',
        'contact_number': 'Contact Number is required.',
    }


def test_profile_update_rejects_invalid_contact_number(client):
    _register_and_login(client)
    response = client.put('/api/profile', json={**UPDATE, 'contact_number': '123'})
    assert response.status_code == 400
    assert response.get_json()['errors']['contact_number'] == 'Invalid contact number.'


def test_profile_update_rejects_identity_field_changes(client):
    _register_and_login(client)
    response = client.put('/api/profile', json={**UPDATE, 'email': 'other@mymail.nyp.edu.sg'})
    assert response.status_code == 403
    assert response.get_json()['error'] == 'Email and Student ID cannot be modified.'


def test_profile_update_requires_authentication(client):
    assert client.put('/api/profile', json=UPDATE).status_code == 401


def test_profile_update_rejects_another_users_profile(app, client):
    _register_and_login(client)
    with app.app_context():
        get_db().execute(
            'INSERT INTO users '
            '(student_id, first_name, last_name, display_name, email, contact_number, password_hash) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            ('S9999999A', 'Other', 'User', 'Other', 'other44@mymail.nyp.edu.sg', '91234567', 'hash'),
        )
        get_db().commit()
    assert client.put('/api/profile/2', json=UPDATE).status_code == 403
