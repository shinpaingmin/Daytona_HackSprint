"""API tests — US-37 condition filter behind the "clear filters individually" UI.

Clearing a filter one at a time is browser behaviour (covered by the UI test),
but it relies on the API treating `category` and `condition` as independent,
optional filters. These tests verify that backend contract:

  * condition filters on its own                       (AC2 — clear category)
  * category + condition combine                       (AC1 — both active)
  * clearing a filter == omitting its query param       (AC1/AC2)
  * no filters returns all active listings             (AC2/AC3)
  * an invalid condition is rejected                   (input validation)

Each test uses its own isolated in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _get(client, **params):
    return client.get('/api/listings', query_string=params)


def _seed_mixed(app):
    """Two Textbooks (Good, Fair) + one Electronics (Good)."""
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_listing(db, 1, seller_id=1, title='Good Textbook',
                     category='Textbooks', condition='Good')
        seed_listing(db, 2, seller_id=1, title='Fair Textbook',
                     category='Textbooks', condition='Fair')
        seed_listing(db, 3, seller_id=1, title='Good Laptop',
                     category='Electronics', condition='Good')


# ---------------------------------------------------------------------------
# Condition filter on its own
# ---------------------------------------------------------------------------

def test_condition_filter_matches_only_selected_condition(auth_client, app):
    _seed_mixed(app)
    resp = _get(auth_client, condition='Good')
    assert resp.status_code == 200
    assert {row['id'] for row in resp.get_json()} == {1, 3}


# ---------------------------------------------------------------------------
# AC1 — category + condition both active: only rows matching both
# ---------------------------------------------------------------------------

def test_category_and_condition_combine(auth_client, app):
    _seed_mixed(app)
    resp = _get(auth_client, category='Textbooks', condition='Good')
    assert resp.status_code == 200
    assert [row['id'] for row in resp.get_json()] == [1]


# ---------------------------------------------------------------------------
# AC1 — clearing the condition filter (omitting the param) keeps the category
#       filter and broadens results to all Textbooks
# ---------------------------------------------------------------------------

def test_clearing_condition_keeps_category(auth_client, app):
    _seed_mixed(app)
    # Condition cleared → only category=Textbooks remains → both textbooks.
    resp = _get(auth_client, category='Textbooks')
    assert resp.status_code == 200
    assert {row['id'] for row in resp.get_json()} == {1, 2}


# ---------------------------------------------------------------------------
# AC2 — clearing the only active filter returns every active listing
# ---------------------------------------------------------------------------

def test_no_filters_returns_all_active(auth_client, app):
    _seed_mixed(app)
    resp = _get(auth_client)
    assert resp.status_code == 200
    assert {row['id'] for row in resp.get_json()} == {1, 2, 3}


# ---------------------------------------------------------------------------
# AC3 — an empty condition param is treated as "no condition filter" (no error)
# ---------------------------------------------------------------------------

def test_blank_condition_is_ignored(auth_client, app):
    _seed_mixed(app)
    resp = _get(auth_client, condition='')
    assert resp.status_code == 200
    assert {row['id'] for row in resp.get_json()} == {1, 2, 3}


# ---------------------------------------------------------------------------
# Input validation — an unknown condition is rejected with a helpful message
# ---------------------------------------------------------------------------

def test_invalid_condition_returns_400(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Seller')
    resp = _get(auth_client, condition='Broken')
    assert resp.status_code == 400
    assert 'Good' in resp.get_json()['error']
