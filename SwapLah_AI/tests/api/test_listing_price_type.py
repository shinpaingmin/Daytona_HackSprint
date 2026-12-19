"""API tests — Price can be a number, "Free" or "Swap Only" (requirement i).

Exercises the full create/edit/read path for the price_type field.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _base(**over):
    payload = {
        'title': 'Item', 'description': 'A thing', 'category': 'Textbooks',
        'condition': 'Good', 'image': 'x.jpg',
    }
    payload.update(over)
    return payload


def _row(app, listing_id):
    with app.app_context():
        return get_db().execute(
            'SELECT price, price_type FROM listings WHERE id = ?', (listing_id,)
        ).fetchone()


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

def test_create_fixed_price_defaults_when_type_omitted(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base(price='12.50'))
    assert resp.status_code == 201
    row = _row(app, resp.get_json()['id'])
    assert row['price_type'] == 'fixed'
    assert row['price'] == 12.50


def test_create_free_listing(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base(price_type='free'))
    assert resp.status_code == 201
    row = _row(app, resp.get_json()['id'])
    assert row['price_type'] == 'free'
    assert row['price'] == 0


def test_create_swap_only_listing(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base(price_type='swap'))
    assert resp.status_code == 201
    row = _row(app, resp.get_json()['id'])
    assert row['price_type'] == 'swap'
    assert row['price'] == 0


def test_create_free_ignores_any_supplied_price(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base(price_type='free', price='99'))
    assert resp.status_code == 201
    assert _row(app, resp.get_json()['id'])['price'] == 0


def test_create_invalid_price_type_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base(price_type='barter'))
    assert resp.status_code == 400
    assert 'price_type' in resp.get_json()['error']


def test_create_fixed_without_price_still_rejected(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1)
    resp = auth_client.post('/api/listings', json=_base())  # fixed, no price
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Read (list + detail expose price_type)
# ---------------------------------------------------------------------------

def test_list_and_detail_include_price_type(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1)
        seed_listing(db, 1, seller_id=1)  # defaults to price_type 'fixed'

    listing = auth_client.get('/api/listings').get_json()[0]
    assert listing['price_type'] == 'fixed'

    detail = auth_client.get('/api/listings/1').get_json()
    assert detail['price_type'] == 'fixed'


# ---------------------------------------------------------------------------
# Edit (switch an existing listing to Free / Swap Only)
# ---------------------------------------------------------------------------

def test_edit_switch_to_free(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1)
        seed_listing(db, 1, seller_id=1, price=20.0)

    resp = auth_client.put('/api/listings/1', json={'price_type': 'free'})
    assert resp.status_code == 200
    row = _row(app, 1)
    assert row['price_type'] == 'free'
    assert row['price'] == 0


def test_edit_switch_back_to_fixed_requires_price(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1)
        seed_listing(db, 1, seller_id=1, price=0.0, is_deleted=0)

    ok = auth_client.put('/api/listings/1', json={'price_type': 'fixed', 'price': '15'})
    assert ok.status_code == 200
    assert _row(app, 1)['price'] == 15.0
