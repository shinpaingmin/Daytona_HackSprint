"""Regression coverage for authentication security controls."""
from io import BytesIO

from app.db import get_db
from tests.conftest import seed_account


EMAIL = 'security@mymail.nyp.edu.sg'
PASSWORD = 'password1'


def _seed(app):
    with app.app_context():
        seed_account(get_db(), user_id=1, email=EMAIL, password=PASSWORD)


def test_suspended_user_session_is_invalidated(app, client):
    _seed(app)
    assert client.post('/api/login', json={'email': EMAIL, 'password': PASSWORD}).status_code == 200
    with app.app_context():
        get_db().execute("UPDATE users SET account_status = 'suspended' WHERE id = 1")
        get_db().commit()
    assert client.get('/profile').status_code == 401
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_suspended_user_jwt_is_rejected(app, client):
    _seed(app)
    token = client.post('/api/auth/login', json={
        'email': EMAIL, 'password': PASSWORD,
    }).get_json()['access_token']
    with app.app_context():
        get_db().execute("UPDATE users SET account_status = 'suspended' WHERE id = 1")
        get_db().commit()
    response = client.put(
        '/api/users/profile',
        json={'display_name': 'New', 'contact_number': '91234567'},
        headers={'Authorization': f'Bearer {token}'},
    )
    assert response.status_code == 401


def test_listing_upload_rejects_disallowed_file_extension(app, client):
    _seed(app)
    with client.session_transaction() as browser_session:
        browser_session['user_id'] = 1

    response = client.post(
        '/api/listings',
        data={
            'title': 'Calculator',
            'description': 'Working calculator',
            'price': '10',
            'category': 'Electronics',
            'condition': 'Good',
            'image': (BytesIO(b'not an image'), 'payload.exe'),
        },
        content_type='multipart/form-data',
    )

    assert response.status_code == 400
