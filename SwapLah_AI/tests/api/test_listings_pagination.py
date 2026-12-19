"""API tests — GET /api/listings?page=&limit= — US-47 Browse Active Listings.

Test function names map to AC1–AC5 of US-47. Pagination is opt-in: only a
request carrying ?page= or ?limit= receives the {listings,total,page,pages}
envelope, so the earlier US-16/17/27 array contract stays intact.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _seed_n(app, n, status='active'):
    """Seed *n* listings with strictly increasing timestamps (id 1..n)."""
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        for i in range(1, n + 1):
            seed_listing(db, i, seller_id=1, title=f'Item {i}',
                         status=status,
                         timestamp=f'2024-01-{i:02d} 10:00:00')


# ---------------------------------------------------------------------------
# US-47 AC1 — paginated envelope, newest first
# ---------------------------------------------------------------------------

def test_tc_page_001_first_page_newest_first(auth_client, app):
    _seed_n(app, 12)

    resp = auth_client.get('/api/listings', query_string={'page': 1, 'limit': 10})
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['total'] == 12
    assert body['page'] == 1
    assert body['pages'] == 2
    assert len(body['listings']) == 10
    # date DESC → newest (id 12) first
    assert body['listings'][0]['id'] == 12


# ---------------------------------------------------------------------------
# US-47 AC2 — second page holds the remainder
# ---------------------------------------------------------------------------

def test_tc_page_002_second_page_has_remainder(auth_client, app):
    _seed_n(app, 12)

    resp = auth_client.get('/api/listings', query_string={'page': 2, 'limit': 10})
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['page'] == 2
    assert body['pages'] == 2
    assert [row['id'] for row in body['listings']] == [2, 1]


def test_tc_page_002b_out_of_range_page_clamps_to_last(auth_client, app):
    _seed_n(app, 12)

    resp = auth_client.get('/api/listings', query_string={'page': 99, 'limit': 10})
    assert resp.status_code == 200
    assert resp.get_json()['page'] == 2


# ---------------------------------------------------------------------------
# US-47 AC3 — 10 or fewer listings fit on a single page
# ---------------------------------------------------------------------------

def test_tc_page_003_ten_or_fewer_single_page(auth_client, app):
    _seed_n(app, 10)

    resp = auth_client.get('/api/listings', query_string={'page': 1, 'limit': 10})
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['total'] == 10
    assert body['pages'] == 1
    assert len(body['listings']) == 10


# ---------------------------------------------------------------------------
# US-47 AC4 — empty state
# ---------------------------------------------------------------------------

def test_tc_page_004_empty_state(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = auth_client.get('/api/listings', query_string={'page': 1, 'limit': 10})
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['total'] == 0
    assert body['listings'] == []
    assert body['pages'] == 1


# ---------------------------------------------------------------------------
# US-47 AC5 — soft-deleted listings never counted or shown
# ---------------------------------------------------------------------------

def test_tc_page_005_excludes_soft_deleted(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Active', status='active')
        seed_listing(db, 2, seller_id=1, title='Deleted', status='deleted')

    resp = auth_client.get('/api/listings', query_string={'page': 1, 'limit': 10})
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['total'] == 1
    assert [row['id'] for row in body['listings']] == [1]


# ---------------------------------------------------------------------------
# Backward compatibility — no page/limit param → bare array (unchanged contract)
# ---------------------------------------------------------------------------

def test_tc_page_006_no_pagination_param_returns_array(auth_client, app):
    _seed_n(app, 3)

    resp = auth_client.get('/api/listings')
    assert resp.status_code == 200
    assert isinstance(resp.get_json(), list)
    assert len(resp.get_json()) == 3
