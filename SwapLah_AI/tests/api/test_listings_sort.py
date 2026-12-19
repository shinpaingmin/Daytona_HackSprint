"""API tests — GET /api/listings?sort=... — US-27 Sort Listings.

Test function names map to AC1–AC5 of US-27.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _get(client, **params):
    return client.get('/api/listings', query_string=params)


def _seed_priced_listings(app):
    """Three active listings with distinct prices and creation times."""
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Cheap', price=5.0,
                     timestamp='2024-01-01 10:00:00')
        seed_listing(db, 2, seller_id=1, title='Mid', price=25.0,
                     timestamp='2024-01-02 10:00:00')
        seed_listing(db, 3, seller_id=1, title='Pricey', price=50.0,
                     timestamp='2024-01-03 10:00:00')


# ---------------------------------------------------------------------------
# TC-SORT-001 — AC1: sort=price_asc → ascending price
# ---------------------------------------------------------------------------

def test_tc_sort_001_price_asc(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client, sort='price_asc')
    assert resp.status_code == 200
    prices = [row['price'] for row in resp.get_json()]
    assert prices == [5.0, 25.0, 50.0]


# ---------------------------------------------------------------------------
# TC-SORT-002 — AC2: sort=price_desc → descending price
# ---------------------------------------------------------------------------

def test_tc_sort_002_price_desc(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client, sort='price_desc')
    assert resp.status_code == 200
    prices = [row['price'] for row in resp.get_json()]
    assert prices == [50.0, 25.0, 5.0]


# ---------------------------------------------------------------------------
# TC-SORT-003 — AC3: sort=date_desc → newest listing first
# ---------------------------------------------------------------------------

def test_tc_sort_003_date_desc_newest_first(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client, sort='date_desc')
    assert resp.status_code == 200
    assert [row['id'] for row in resp.get_json()] == [3, 2, 1]


# ---------------------------------------------------------------------------
# TC-SORT-003b — date_asc → oldest listing first
# ---------------------------------------------------------------------------

def test_tc_sort_003b_date_asc_oldest_first(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client, sort='date_asc')
    assert resp.status_code == 200
    assert [row['id'] for row in resp.get_json()] == [1, 2, 3]


# ---------------------------------------------------------------------------
# TC-SORT-003c — no sort param → default newest-first (unchanged behaviour)
# ---------------------------------------------------------------------------

def test_tc_sort_003c_default_is_newest_first(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client)
    assert resp.status_code == 200
    assert [row['id'] for row in resp.get_json()] == [3, 2, 1]


# ---------------------------------------------------------------------------
# TC-SORT-004 — AC4: invalid sort value → 400 listing valid options
# ---------------------------------------------------------------------------

def test_tc_sort_004_invalid_sort_returns_400(auth_client, app):
    _seed_priced_listings(app)

    resp = _get(auth_client, sort='cheapest')
    assert resp.status_code == 400
    error = resp.get_json()['error']
    assert 'price_asc' in error and 'date_desc' in error


# ---------------------------------------------------------------------------
# TC-SORT-005 — AC5: category + search + sort combine correctly
# ---------------------------------------------------------------------------

def test_tc_sort_005_category_search_sort_combined(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        # Two Textbooks matching 'python', one non-match, one wrong category.
        seed_listing(db, 1, seller_id=1, title='Python Basics',
                     category='Textbooks', price=40.0)
        seed_listing(db, 2, seller_id=1, title='Python Advanced',
                     category='Textbooks', price=15.0)
        seed_listing(db, 3, seller_id=1, title='Java Guide',
                     category='Textbooks', price=5.0)
        seed_listing(db, 4, seller_id=1, title='Python Cable',
                     category='Electronics', price=1.0)

    resp = _get(auth_client, category='Textbooks', search='python',
                sort='price_asc')
    assert resp.status_code == 200
    body = resp.get_json()
    # Only the two matching Textbooks, ascending price.
    assert [row['id'] for row in body] == [2, 1]
    assert all(row['category'] == 'Textbooks' for row in body)
