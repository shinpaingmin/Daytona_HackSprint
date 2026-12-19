"""API tests — GET /api/listings — US-16 Search Listings, US-17 Filter Listings.

Test function names map to AC1–AC5 of the two stories.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _get(client, **params):
    return client.get('/api/listings', query_string=params)


# ---------------------------------------------------------------------------
# US-16 AC1 — search matches title/description only
# ---------------------------------------------------------------------------

def test_tc_list_search_001_search_returns_matching_listings(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', description='Intro to Python')
        seed_listing(db, 2, seller_id=1, title='Calculus Notes', description='Great for exams')
        seed_listing(db, 3, seller_id=1, title='Java Guide', description='Learn python quickly')

    resp = _get(auth_client, search='python')
    assert resp.status_code == 200

    body = resp.get_json()
    assert len(body) == 2
    assert all('python' in (row['title'] + ' ' + row['description']).lower() for row in body)
    assert {row['id'] for row in body} == {1, 3}


# ---------------------------------------------------------------------------
# US-16 AC2 — newest matching listing first
# ---------------------------------------------------------------------------

def test_tc_list_search_002_results_sorted_newest_first(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(
            db,
            1,
            seller_id=1,
            title='Older Python Book',
            description='python basics',
            timestamp='2024-01-01 10:00:00',
        )
        seed_listing(
            db,
            2,
            seller_id=1,
            title='Newer Python Book',
            description='advanced python',
            timestamp='2024-01-02 10:00:00',
        )

    resp = _get(auth_client, search='python')
    assert resp.status_code == 200

    body = resp.get_json()
    assert [row['id'] for row in body] == [2, 1]


# ---------------------------------------------------------------------------
# US-16 AC3 — no match returns empty array
# ---------------------------------------------------------------------------

def test_tc_list_search_003_no_match_returns_empty_array(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Calculus Notes', description='Exam prep')

    resp = _get(auth_client, search='python')
    assert resp.status_code == 200
    assert resp.get_json() == []


# ---------------------------------------------------------------------------
# US-16 AC4 — soft-deleted listings do not appear
# ---------------------------------------------------------------------------

def test_tc_list_search_004_soft_deleted_listings_excluded(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(
            db,
            1,
            seller_id=1,
            title='Python Book',
            description='python for beginners',
            status='inactive',
        )
        seed_listing(
            db,
            2,
            seller_id=1,
            title='Active Python Book',
            description='python for everyone',
            status='active',
        )

    resp = _get(auth_client, search='python')
    assert resp.status_code == 200
    body = resp.get_json()
    assert [row['id'] for row in body] == [2]


# ---------------------------------------------------------------------------
# 2.1.b.viii — browsing/searching requires login like every other page
# ---------------------------------------------------------------------------

def test_tc_list_search_005_requires_login(client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', description='Intro to Python')

    resp = _get(client, search='python')
    assert resp.status_code == 401


def test_tc_list_search_005b_logged_in_search_returns_200(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', description='Intro to Python')

    resp = _get(auth_client, search='python')
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1


# ---------------------------------------------------------------------------
# US-17 AC1/AC5 — category filter and combined search
# ---------------------------------------------------------------------------

def test_tc_list_filter_001_category_filter_matches_only_selected_category(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', category='Textbooks')
        seed_listing(db, 2, seller_id=1, title='Python Cable', category='Electronics')
        seed_listing(db, 3, seller_id=1, title='Notebook', category='Stationery')

    resp = _get(auth_client, category='Textbooks')
    assert resp.status_code == 200
    body = resp.get_json()
    assert [row['id'] for row in body] == [1]
    assert all(row['category'] == 'Textbooks' for row in body)


# ---------------------------------------------------------------------------
# US-17 AC2 — empty array when nothing matches category
# ---------------------------------------------------------------------------

def test_tc_list_filter_002_empty_when_category_has_no_matches(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', category='Textbooks')

    resp = _get(auth_client, category='Electronics')
    assert resp.status_code == 200
    assert resp.get_json() == []


# ---------------------------------------------------------------------------
# US-17 AC3 — invalid category returns validation error
# ---------------------------------------------------------------------------

def test_tc_list_filter_003_invalid_category_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')

    resp = _get(auth_client, category='Invalid')
    assert resp.status_code == 400
    assert 'Textbooks' in resp.get_json()['error']


# ---------------------------------------------------------------------------
# US-17 AC4 — inactive listings are excluded from category filters too
# ---------------------------------------------------------------------------

def test_tc_list_filter_004_inactive_listings_excluded(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Old Textbook', category='Textbooks', status='inactive')
        seed_listing(db, 2, seller_id=1, title='New Textbook', category='Textbooks', status='active')

    resp = _get(auth_client, category='Textbooks')
    assert resp.status_code == 200
    assert [row['id'] for row in resp.get_json()] == [2]


# ---------------------------------------------------------------------------
# US-17 AC5 — category + search must both match
# ---------------------------------------------------------------------------

def test_tc_list_filter_005_category_and_search_combined(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Python Textbook', category='Textbooks')
        seed_listing(db, 2, seller_id=1, title='Python Laptop', category='Electronics')
        seed_listing(db, 3, seller_id=1, title='Java Textbook', category='Textbooks')

    resp = _get(auth_client, category='Textbooks', search='python')
    assert resp.status_code == 200
    body = resp.get_json()
    assert [row['id'] for row in body] == [1]
