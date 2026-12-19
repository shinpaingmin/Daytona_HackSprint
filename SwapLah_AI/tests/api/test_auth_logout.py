"""US-41: session logout API tests."""
from app.db import get_db


VALID_USER = {
    'student_id': 'S1234567A',
    'first_name': 'Alex',
    'last_name': 'Tan',
    'display_name': 'AlexNYP',
    'email': 'alex@mymail.nyp.edu.sg',
    'contact_number': '91234567',
    'password': 'SecurePass1',
}


def _register_and_login(client):
    client.post('/api/register', json=VALID_USER)
    response = client.post('/api/login', json={
        'email': VALID_USER['email'],
        'password': VALID_USER['password'],
    })
    assert response.status_code == 200


def test_logout_authenticated_user_clears_entire_session(client):
    _register_and_login(client)
    with client.session_transaction() as browser_session:
        browser_session['temporary_value'] = 'remove-me'

    response = client.post('/api/logout')

    assert response.status_code == 200
    assert response.get_json()['message'] == 'Logged out successfully.'
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_logout_blocks_protected_api_and_page_afterwards(client):
    _register_and_login(client)

    assert client.post('/api/logout').status_code == 200
    assert client.get('/profile').status_code == 401
    page_response = client.get('/dashboard', follow_redirects=False)
    assert page_response.status_code == 302
    assert page_response.headers['Location'].endswith('/login')


def test_logout_without_authentication_returns_401(client):
    response = client.post('/api/logout')

    assert response.status_code == 401
    assert response.get_json()['error'] == 'Authentication required.'


def test_logout_preserves_user_record(app, client):
    _register_and_login(client)

    assert client.post('/api/logout').status_code == 200
    with app.app_context():
        user = get_db().execute(
            'SELECT email, display_name FROM users WHERE email = ?',
            (VALID_USER['email'],),
        ).fetchone()
    assert dict(user) == {
        'email': VALID_USER['email'],
        'display_name': VALID_USER['display_name'],
    }


def test_logout_is_post_only(client):
    assert client.get('/api/logout').status_code == 405
