"""API tests — POST /api/listings — US-06 Create Listing.

Test function names map 1:1 to AC1–AC5 of US-06.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user


def _valid_payload(**overrides):
    payload = {
        'title': 'Calculus Textbook',
        'description': 'Stewart 8th edition, barely used',
        'price': 25.50,
        'category': 'Textbooks',
        'condition': 'Good',
        'image': 'calc.jpg',
    }
    payload.update(overrides)
    return payload


def _post(client, payload):
    return client.post('/api/listings', json=payload)


# ---------------------------------------------------------------------------
# TC-LIST-001 — AC1: valid listing → 201 + new id, row persisted
# ---------------------------------------------------------------------------

def test_tc_list_001_create_valid_listing_returns_201(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _post(auth_client, _valid_payload())
    assert resp.status_code == 201

    body = resp.get_json()
    assert 'id' in body and isinstance(body['id'], int)

    with app.app_context():
        row = get_db().execute(
            'SELECT title, seller_id, price FROM listings WHERE id = ?',
            (body['id'],),
        ).fetchone()
    assert row is not None
    assert row['title'] == 'Calculus Textbook'
    assert row['seller_id'] == 1
    assert row['price'] == 25.50


# ---------------------------------------------------------------------------
# TC-LIST-002 — AC2: any blank required field → 400, nothing created
# ---------------------------------------------------------------------------

def test_tc_list_002_missing_title_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _post(auth_client, _valid_payload(title=''))
    assert resp.status_code == 400
    assert 'error' in resp.get_json()

    with app.app_context():
        count = get_db().execute('SELECT COUNT(*) AS n FROM listings').fetchone()['n']
    assert count == 0


def test_tc_list_002_missing_image_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    payload = _valid_payload()
    del payload['image']
    resp = _post(auth_client, payload)
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# TC-LIST-003 — AC3: category not in accepted list → 400 stating valid values
# ---------------------------------------------------------------------------

def test_tc_list_003_invalid_category_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _post(auth_client, _valid_payload(category='Weapons'))
    assert resp.status_code == 400
    assert 'Textbooks' in resp.get_json()['error']  # lists valid categories


# ---------------------------------------------------------------------------
# TC-LIST-004 — AC4: condition not in accepted list → 400
# ---------------------------------------------------------------------------

def test_tc_list_004_invalid_condition_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _post(auth_client, _valid_payload(condition='Mint'))
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# TC-LIST-005 — AC5: unauthenticated → 401, nothing created
# ---------------------------------------------------------------------------

def test_tc_list_005_unauthenticated_returns_401(client, app):
    resp = _post(client, _valid_payload())
    assert resp.status_code == 401
    assert resp.data == b''

    with app.app_context():
        count = get_db().execute('SELECT COUNT(*) AS n FROM listings').fetchone()['n']
    assert count == 0


# ---------------------------------------------------------------------------
# Extra: bad price is rejected (supports AC2 field validation)
# ---------------------------------------------------------------------------

def test_tc_list_006_non_positive_price_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _post(auth_client, _valid_payload(price=0))
    assert resp.status_code == 400
